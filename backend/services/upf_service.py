import os
import io
import logging
import time
import uuid as uuid_module
import redis
import requests
from PIL import Image
import pytesseract
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage
from langchain_core.tools import tool
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_redis import RedisVectorStore
from langchain_openai import ChatOpenAI
import json
import redis.asyncio as aioredis
from urllib.parse import urlparse
from typing import Literal, Optional
from backend.models.upf_models import UPFGenerationState
from backend.config.llm_config import upf_config  # Import UPFConfig
from sqlalchemy.orm import sessionmaker
from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession
from backend.models.base import engine
from backend.models.conversation_metadata import ConversationMetadata
from backend.models.conversation_history import ConversationHistory
from typing import Dict

log_dir = os.path.expanduser(os.getenv("LOG_DIR", "~/.co-pilot_logs"))
log_file = os.path.join(log_dir, "upf_rag_agent.log")
os.makedirs(log_dir, exist_ok=True)

# Configure logging
logging.basicConfig(
    level=getattr(logging, os.getenv("LOG_LEVEL", "INFO")),
    format=os.getenv("LOG_FORMAT", "%(asctime)s - %(name)s - %(levelname)s - %(message)s"),
    handlers=[
        logging.StreamHandler(),  # Always include console logging
        logging.FileHandler(log_file) if os.path.isdir(log_dir) else None  # Add file handler only if directory exists
    ]
)
logger = logging.getLogger(__name__)

# Initialize embeddings using UPFConfig
logger.info("Initializing HuggingFace embeddings for UPF context")
embeddings = HuggingFaceEmbeddings(
    model_name=upf_config.EMBEDDING_MODEL,
    model_kwargs={"device": upf_config.EMBEDDING_DEVICE},
    encode_kwargs={"normalize_embeddings": upf_config.EMBEDDING_NORMALIZE}
)

# DB session maker
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# ---------------- LLM Wrapper (UPF-tuned) ----------------
class UPFChatGPTLLM:
    def __init__(self, model=upf_config.DEFAULT_MODEL_NAME):
        self.model = model
        if model == "gpt-4o" and not upf_config.OPENAI_API_KEY:
            logger.warning("Using 'gpt-4o' requires a funded OpenAI account. Consider 'gpt-4.1-mini' to reduce costs.")
        self.llm = ChatOpenAI(
            model=model,
            **upf_config.LLM_OPTIONS,
            api_key=upf_config.OPENAI_API_KEY,
        )

    async def invoke(self, messages, stream=True, conversation_id=None, thread_id=None):
        logger.info(f"Invoking ChatGPT model `{self.model}` for UPF task with stream={stream}")
        await broadcast_progress({
            "message": f"LLM {self.model} streaming UPF response",
            "conversation_id": conversation_id,
            "thread_id": thread_id,
            "message_type": "upf_agent",
            "stage": "extract_and_plan",
            "is_streaming": True
        })
        try:
            if stream:
                full_content = ""
                for chunk in self.llm.stream(messages):
                    if hasattr(chunk, 'content') and chunk.content:
                        full_content += chunk.content
                        await broadcast_progress({
                            "message": f"UPF LLM chunk received: {chunk.content[:50]}...",
                            "conversation_id": conversation_id,
                            "thread_id": thread_id,
                            "message_type": "upf_agent",
                            "stage": "extract_and_plan",
                            "is_streaming": True
                        })
                await broadcast_progress({
                    "message": "UPF LLM response complete",
                    "conversation_id": conversation_id,
                    "thread_id": thread_id,
                    "message_type": "upf_agent",
                    "stage": "extract_and_plan",
                    "is_streaming": True
                })
                return AIMessage(content=full_content.strip())
            else:
                response = self.llm.invoke(messages)
                await broadcast_progress({
                    "message": "UPF LLM non-streaming response received",
                    "conversation_id": conversation_id,
                    "thread_id": thread_id,
                    "message_type": "upf_agent",
                    "stage": "extract_and_plan",
                    "is_streaming": True
                })
                return AIMessage(content=response.content.strip())
        except Exception as e:
            error_msg = str(e)
            if "429" in error_msg or "rate_limit" in error_msg.lower():
                logger.error(f"Rate limit exceeded (429). Advice: Check OpenAI Dashboard: https://platform.openai.com/account/usage")
                await broadcast_progress({
                    "message": f"UPF LLM error: Rate limit exceeded (429)",
                    "conversation_id": conversation_id,
                    "thread_id": thread_id,
                    "message_type": "upf_error",
                    "stage": "extract_and_plan",
                    "is_streaming": True
                })
            else:
                logger.error(f"Error invoking ChatGPT for UPF: {e}")
                await broadcast_progress({
                    "message": f"UPF LLM error: {str(e)}",
                    "conversation_id": conversation_id,
                    "thread_id": thread_id,
                    "message_type": "upf_error",
                    "stage": "extract_and_plan",
                    "is_streaming": True
                })
            return AIMessage(content=f"ERROR: {str(e)}")

# ---------------- SSE Broadcasting (UPF-specific) ----------------
async def broadcast_progress(data):
    """Only broadcast progress updates to the Redis channel, no DB save for chunks."""
    if isinstance(data, dict) and "conversation_id" not in data:
        logger.error("No conversation_id provided for broadcast")
        return
    redis_client = aioredis.from_url(upf_config.REDIS_URL)
    try:
        if isinstance(data, dict):
            message = json.dumps(data, default=str)
        else:
            message = str(data)
        channel = f"chat_progress_{data['conversation_id']}" if isinstance(data, dict) and "conversation_id" in data else upf_config.PROGRESS_CHANNEL
        await redis_client.publish(channel, message)
    finally:
        await redis_client.close()

async def save_stage_result(conversation_id, thread_id, stage, data):
    """Save consolidated stage results to database with only the values of summary, generated_upf, and issues in message_text"""
    with SessionLocal() as db:
        # Get metadata for user_id and session_id
        metadata = db.query(ConversationMetadata).filter(
            ConversationMetadata.metadata_id == conversation_id
        ).first()
        
        # Calculate next message order
        max_order = db.query(func.max(ConversationHistory.message_order)).filter(
            ConversationHistory.conversation_id == conversation_id
        ).scalar() or 0
        
        # Construct message_text from the values of summary, generated_upf, and issues (without keys)
        message_parts = []
        if data.get('summary'):
            message_parts.append(data['summary'])
        if data.get('generated_upf'):
            message_parts.append(data['generated_upf'])
        if data.get('issues'):
            message_parts.append(data['issues'])
        
        # Join parts with newlines, or use a fallback if all parts are empty
        message_text = "\n\n".join(part for part in message_parts if part) or f"{stage} completed"
        
        # Truncate message_text to avoid exceeding TEXT field limits (e.g., 65,535 bytes in PostgreSQL)
        max_length = 60000  # Conservative limit to account for encoding
        if len(message_text) > max_length:
            message_text = message_text[:max_length] + "... [truncated]"
            logger.warning(f"message_text truncated to {max_length} characters for stage {stage}")
        
        history_entry = ConversationHistory(
            conversation_id=conversation_id,
            user_id=metadata.user_id,
            session_id=metadata.session_id,
            message_text=message_text,
            message_role="assistant",
            message_order=max_order + 1,
            message_type="upf_agent",  # Use valid existing type
            upf_stage=stage,
            upf_data={
                "thread_id": thread_id,
                "stage": stage,
                "is_stage_result": True,  # Flag to distinguish from streaming chunks
                "extracted_text": data.get('extracted_text'),
                "summary": data.get('summary'),
                "generated_upf": data.get('generated_upf'),
                "issues": data.get('issues'),
                "run_status": data.get('run_status')
            },
            is_streaming=False
        )
        db.add(history_entry)
        db.commit()

# ---------------- Enhanced Tools (UPF-tuned) ----------------
@tool
async def upf_ocr_extract_text(image_source: str, conversation_id: str = None, thread_id: str = None) -> str:
    """Extract text from an image using OCR, optimized for UPF diagrams."""
    logger.info(f"Extracting text from image: {image_source}")
    await broadcast_progress({
        "message": f"OCR: Starting text extraction from {image_source}",
        "conversation_id": conversation_id,
        "thread_id": thread_id,
        "message_type": "upf_agent",
        "stage": "extract_and_plan",
        "is_streaming": True
    })
    try:
        if image_source.startswith(('http://', 'https://')):
            await broadcast_progress({
                "message": "OCR: Fetching image from URL",
                "conversation_id": conversation_id,
                "thread_id": thread_id,
                "message_type": "upf_agent",
                "stage": "extract_and_plan",
                "is_streaming": True
            })
            response = requests.get(image_source, timeout=10)
            response.raise_for_status()
            image_data = response.content
        else:
            await broadcast_progress({
                "message": "OCR: Reading local image file",
                "conversation_id": conversation_id,
                "thread_id": thread_id,
                "message_type": "upf_agent",
                "stage": "extract_and_plan",
                "is_streaming": True
            })
            with open(image_source, 'rb') as f:
                image_data = f.read()
       
        image = Image.open(io.BytesIO(image_data))
        await broadcast_progress({
            "message": "OCR: Performing text extraction",
            "conversation_id": conversation_id,
            "thread_id": thread_id,
            "message_type": "upf_agent",
            "stage": "extract_and_plan",
            "is_streaming": True
        })
        data = pytesseract.image_to_data(image, output_type=pytesseract.Output.DICT)
        n_boxes = len(data['text'])
       
        extracted_text = []
        for i in range(n_boxes):
            if int(data['conf'][i]) > 50 and data['text'][i].strip():
                extracted_text.append(data['text'][i])
       
        text = " ".join(extracted_text).strip()
        if len(text) > 1000:  # Token limit
            text = text[:1000] + "... [truncated]"
            await broadcast_progress({
                "message": "OCR: Text truncated to 1000 chars for token efficiency",
                "conversation_id": conversation_id,
                "thread_id": thread_id,
                "message_type": "upf_agent",
                "stage": "extract_and_plan",
                "is_streaming": True
            })
        logger.info(f"Extracted text length: {len(text)}")
        await broadcast_progress({
            "message": f"OCR: Extracted {len(text)} characters",
            "conversation_id": conversation_id,
            "thread_id": thread_id,
            "message_type": "upf_agent",
            "stage": "extract_and_plan",
            "is_streaming": True
        })
        return text
    except Exception as e:
        logger.error(f"OCR error: {e}")
        await broadcast_progress({
            "message": f"OCR error: {str(e)}",
            "conversation_id": conversation_id,
            "thread_id": thread_id,
            "message_type": "upf_error",
            "stage": "extract_and_plan",
            "is_streaming": True
        })
        return f"ERROR: {str(e)}"

@tool
async def upf_rag_search(query: str, k: int = upf_config.RAG_K, conversation_id: str = None, thread_id: str = None) -> str:
    """Search the UPF vector store for relevant context with enhanced retrieval for UPF standards."""
    logger.info(f"Searching UPF collection for query: '{query}' with k={k}")
    await broadcast_progress({
        "message": f"RAG: Searching with query '{query[:50]}...' (k={k})",
        "conversation_id": conversation_id,
        "thread_id": thread_id,
        "message_type": "upf_agent",
        "stage": "rag_search",
        "is_streaming": True
    })
    try:
        if not check_redis_connection():
            await broadcast_progress({
                "message": "RAG: Redis connection failed",
                "conversation_id": conversation_id,
                "thread_id": thread_id,
                "message_type": "upf_error",
                "stage": "rag_search",
                "is_streaming": True
            })
            return "ERROR: Redis connection failed"
       
        vector_store = RedisVectorStore(
            embeddings=embeddings,
            redis_url=upf_config.REDIS_URL,
            index_name=upf_config.REDIS_INDEX_NAME
        )
       
        await broadcast_progress({
            "message": "RAG: Performing similarity search",
            "conversation_id": conversation_id,
            "thread_id": thread_id,
            "message_type": "upf_agent",
            "stage": "rag_search",
            "is_streaming": True
        })
        docs_with_scores = vector_store.similarity_search_with_score(query, k=k)
        all_docs = [(doc, score) for doc, score in docs_with_scores]
       
        unique_docs = []
        seen_content = set()
        for doc, score in all_docs:
            content_hash = hash(doc.page_content[:200])
            if content_hash not in seen_content:
                seen_content.add(content_hash)
                unique_docs.append((doc, score))
       
        unique_docs = sorted(unique_docs, key=lambda x: x[1], reverse=True)[:k]
        logger.info(f"Total unique documents retrieved: {len(unique_docs)}")
        await broadcast_progress({
            "message": f"RAG: Retrieved {len(unique_docs)} unique documents",
            "conversation_id": conversation_id,
            "thread_id": thread_id,
            "message_type": "upf_agent",
            "stage": "rag_search",
            "is_streaming": True
        })
       
        scores = [score for _, score in unique_docs]
        context = ""
        for i, (doc, score) in enumerate(unique_docs):
            content = doc.page_content.strip()
            logger.info(f"Document {i+1}: Score = {score:.4f}")
            logger.info(f"Content preview: {content[:200]}...")
            if content:
                context += f"Document {i+1} (Score: {score:.4f}):\n{content}\n\n"
       
        avg_score = sum(scores) / len(scores) if scores else 0
        logger.info(f"RAG Accuracy Metrics for query '{query}': Average similarity score: {avg_score:.4f}")
        await broadcast_progress({
            "message": f"RAG: Average similarity score: {avg_score:.4f}",
            "conversation_id": conversation_id,
            "thread_id": thread_id,
            "message_type": "upf_agent",
            "stage": "rag_search",
            "is_streaming": True
        })
       
        rag_details_log = f"rag_retrieval_details_{int(time.time())}.log"
        with open(rag_details_log, 'w') as f:
            f.write(f"Query: {query}\n")
            f.write(f"Metrics: Avg={avg_score:.4f}, Num={len(unique_docs)}\n\n")
            for i, (doc, score) in enumerate(unique_docs):
                f.write(f"Document {i+1} (Score: {score:.4f}):\n{doc.page_content}\n\n")
        logger.info(f"Detailed retrieval log saved to: {rag_details_log}")
        await broadcast_progress({
            "message": f"RAG: Log saved to {rag_details_log}",
            "conversation_id": conversation_id,
            "thread_id": thread_id,
            "message_type": "upf_agent",
            "stage": "rag_search",
            "is_streaming": True
        })
       
        if len(context) > 3000:
            context = context[:3000] + "... [truncated]"
            await broadcast_progress({
                "message": "RAG: Context truncated to 3000 chars for token efficiency",
                "conversation_id": conversation_id,
                "thread_id": thread_id,
                "message_type": "upf_agent",
                "stage": "rag_search",
                "is_streaming": True
            })
       
        return context.strip() if context else "No relevant documents found"
    except Exception as e:
        logger.error(f"RAG search error: {e}")
        await broadcast_progress({
            "message": f"RAG error: {str(e)}",
            "conversation_id": conversation_id,
            "thread_id": thread_id,
            "message_type": "upf_error",
            "stage": "rag_search",
            "is_streaming": True
        })
        return f"ERROR: {str(e)}"

@tool
async def write_upf_file(content: str, filename: str = "generated_upf.tcl", conversation_id: str = None, thread_id: str = None) -> str:
    """Write the generated UPF file to a file in the upf_generation folder."""
    await broadcast_progress({
        "message": f"Writing UPF file: {filename}",
        "conversation_id": conversation_id,
        "thread_id": thread_id,
        "message_type": "upf_agent",
        "stage": "write_upf",
        "is_streaming": True
    })
    try:
        os.makedirs("upf_generation", exist_ok=True)
        path = os.path.join("upf_generation", filename)
        with open(path, 'w') as f:
            f.write(content)
        logger.info(f"File written to {path}")
        await broadcast_progress({
            "message": f"UPF file written to {path}",
            "conversation_id": conversation_id,
            "thread_id": thread_id,
            "message_type": "upf_agent",
            "stage": "write_upf",
            "is_streaming": True
        })
        return f"Success: File written to {path}"
    except Exception as e:
        logger.error(f"File write error: {e}")
        await broadcast_progress({
            "message": f"File write error: {str(e)}",
            "conversation_id": conversation_id,
            "thread_id": thread_id,
            "message_type": "upf_error",
            "stage": "write_upf",
            "is_streaming": True
        })
        return f"ERROR: {str(e)}"

@tool
async def validate_upf(code: str, conversation_id: str = None, thread_id: str = None) -> str:
    """Validate UPF code syntax per IEEE 1801 standards (simulated lint)."""
    await broadcast_progress({
        "message": "Validating UPF code",
        "conversation_id": conversation_id,
        "thread_id": thread_id,
        "message_type": "upf_agent",
        "stage": "validate_upf",
        "is_streaming": True
    })
    try:
        if "en-dash" in code or "–" in code:
            await broadcast_progress({
                "message": "Validation: Found invalid en-dashes",
                "conversation_id": conversation_id,
                "thread_id": thread_id,
                "message_type": "upf_error",
                "stage": "validate_upf",
                "is_streaming": True
            })
            return "Error: Invalid characters (en-dashes) in code."
        if not code.startswith("upf_version"):
            await broadcast_progress({
                "message": "Validation: Missing UPF version declaration",
                "conversation_id": conversation_id,
                "thread_id": thread_id,
                "message_type": "upf_error",
                "stage": "validate_upf",
                "is_streaming": True
            })
            return "Error: Missing UPF version declaration."
        # Additional UPF 4.0 check
        if "create_value_conversion_method" not in code and "4.0" in code:
            await broadcast_progress({
                "message": "Validation: Missing VCMs for UPF 4.0",
                "conversation_id": conversation_id,
                "thread_id": thread_id,
                "message_type": "upf_error",
                "stage": "validate_upf",
                "is_streaming": True
            })
            return "Warning: UPF 4.0 expects Value Conversion Methods (VCMs)."
        await broadcast_progress({
            "message": "Validation: Passed basic checks",
            "conversation_id": conversation_id,
            "thread_id": thread_id,
            "message_type": "upf_agent",
            "stage": "validate_upf",
            "is_streaming": True
        })
        return "Validation passed: No basic syntax errors found."
    except Exception as e:
        await broadcast_progress({
            "message": f"Validation error: {str(e)}",
            "conversation_id": conversation_id,
            "thread_id": thread_id,
            "message_type": "upf_error",
            "stage": "validate_upf",
            "is_streaming": True
        })
        return f"Validation error: {str(e)}"

tools = [upf_ocr_extract_text, upf_rag_search, write_upf_file, validate_upf]

# Helper function
def check_redis_connection():
    try:
        client = redis.from_url(upf_config.REDIS_URL, decode_responses=True)
        client.ping()
        logger.info("Redis connection successful")
        return True
    except redis.ConnectionError as e:
        logger.error(f"Redis connection failed: {e}")
        return False

# Helper function to preprocess OCR text
def preprocess_ocr_text(text: str) -> str:
    """Clean and structure OCR text for UPF planning."""
    # Split text into tokens and remove noise
    tokens = [token.strip() for token in text.split() if token.strip()]
    # No hard-coded heuristics, just join the text
    return " ".join(tokens)

# Custom async ToolNode
async def upf_async_tool_node(state):
    from langgraph.prebuilt import ToolNode
    tool_node = ToolNode(tools=tools)
    return await tool_node.ainvoke(state)

# ---------------- Node Functions ----------------
async def upf_node_1_extract_and_plan(state: UPFGenerationState) -> UPFGenerationState:
    await broadcast_progress({
        "message": "Node 1: Starting UPF Extract and Plan",
        "conversation_id": state["conversation_id"],
        "thread_id": state["thread_id"],
        "message_type": "upf_agent",
        "stage": "extract_and_plan",
        "is_streaming": True
    })
    timings = state.get("timings", {})
    progress_log = state.get("progress_log", [])
   
    start_time = time.time()
    logger.info(f"Input image_source: {state['image_source']}")
    try:
        ocr_result = await upf_ocr_extract_text.ainvoke({
            "image_source": state["image_source"],
            "conversation_id": state["conversation_id"],
            "thread_id": state["thread_id"]
        })
        logger.info(f"OCR result: {ocr_result}")
    except Exception as e:
        logger.error(f"OCR error: {e}")
        await broadcast_progress({
            "message": f"OCR error: {str(e)}",
            "conversation_id": state["conversation_id"],
            "thread_id": state["thread_id"],
            "message_type": "upf_error",
            "stage": "extract_and_plan",
            "is_streaming": True
        })
        ocr_result = f"ERROR: {str(e)}"
    timings["ocr_extraction"] = time.time() - start_time
    progress_log.append("Node 1: OCR extraction completed")
   
    extracted_text = ocr_result if not ocr_result.startswith("ERROR") else ""
   
    if not extracted_text:
        await broadcast_progress({
            "message": "Node 1: No text extracted; ending",
            "conversation_id": state["conversation_id"],
            "thread_id": state["thread_id"],
            "message_type": "upf_agent",
            "stage": "extract_and_plan",
            "is_streaming": True
        })
        progress_log.append("Node 1: No text extracted")
        return {
            "extracted_text": extracted_text,
            "summary": "No text extracted",
            "current_stage": "error",
            "timings": timings,
            "run_status": "finished",
            "progress_log": progress_log
        }
   
    # Preprocess OCR text
    extracted_text = preprocess_ocr_text(extracted_text)
    logger.info(f"Preprocessed OCR text: {extracted_text}")
    await broadcast_progress({
        "message": f"Node 1: Preprocessed OCR text: {extracted_text[:100]}...",
        "conversation_id": state["conversation_id"],
        "thread_id": state["thread_id"],
        "message_type": "upf_agent",
        "stage": "extract_and_plan",
        "is_streaming": True
    })
   
    llm = UPFChatGPTLLM(model=state["model_name"])
   
    await broadcast_progress({
        "message": "Node 1: Building UPF plan prompt",
        "conversation_id": state["conversation_id"],
        "thread_id": state["thread_id"],
        "message_type": "upf_agent",
        "stage": "extract_and_plan",
        "is_streaming": True
    })
    plan_prompt = f"""Using the provided preprocessed text from a UPF diagram, identify key UPF elements and summarize the steps needed for UPF generation. Do not request additional input; use only the provided text to generate the plan.

Preprocessed text: {extracted_text}

Output a structured plan in the following format:
1. Top-level power domain
2. Supply nets
3. Supply sets
4. Power domain hierarchy
5. Power switches
6. Isolation constraints
7. Retention / state-behavior constraints
8. Level-shift / level-change constraints
9. Power-state tables and transitions
10. Supply-port attributes
11. Value Conversion Methods (VCMs)
12. Refinable macros for IP reuse
13. Source / sink filters, name prefixes/suffixes
14. No vendor-specific extensions
15. Correct syntax & hierarchical paths
16. Consistency with HDL netlist
17. Validation / linting
"""
    start_time = time.time()
    response = await llm.invoke(
        [
            SystemMessage(content="You are an expert at planning UPF generation steps from preprocessed text per IEEE 1801. Use only the provided text and output a structured plan."),
            HumanMessage(content=plan_prompt)
        ],
        stream=True,
        conversation_id=state["conversation_id"],
        thread_id=state["thread_id"]
    )
    timings["model_plan"] = time.time() - start_time
    summary = response.content.strip()
    progress_log.append("Node 1: UPF Plan generated")
    await broadcast_progress({
        "message": f"Node 1: UPF Plan generated: {summary[:100]}...",
        "conversation_id": state["conversation_id"],
        "thread_id": state["thread_id"],
        "message_type": "upf_agent",
        "stage": "extract_and_plan",
        "is_streaming": True
    })
   
    # Save consolidated result for this stage
    await save_stage_result(
        conversation_id=state["conversation_id"],
        thread_id=state["thread_id"],
        stage="extract_and_plan",
        data={
            "content": "Extracted text and created UPF plan",
            "extracted_text": extracted_text,
            "summary": summary,
            "run_status": "version_select"
        }
    )
   
    return {
        "extracted_text": extracted_text,
        "summary": summary,
        "current_stage": "planned",
        "run_status": "version_select",
        "timings": timings,
        "progress_log": progress_log
    }

async def upf_node_2_generate_upf(state: UPFGenerationState) -> UPFGenerationState:
    await broadcast_progress({
        "message": "Node 2: Starting UPF Generation",
        "conversation_id": state["conversation_id"],
        "thread_id": state["thread_id"],
        "message_type": "upf_agent",
        "stage": "generate_upf",
        "is_streaming": True
    })
    timings = state.get("timings", {})
    progress_log = state.get("progress_log", {})
    summary = state["summary"]
    version = state["selected_version"] or ""  # No default version

    start_time = time.time()
    try:
        rag_result = await upf_rag_search.ainvoke({
            "query": f"UPF code examples for switches, isolation, level shifters, VCMs, refinable macros based on: {summary}",
            "conversation_id": state["conversation_id"],
            "thread_id": state["thread_id"]
        })
    except Exception as e:
        logger.error(f"RAG search error: {e}")
        await broadcast_progress({
            "message": f"RAG search error: {str(e)}",
            "conversation_id": state["conversation_id"],
            "thread_id": state["thread_id"],
            "message_type": "upf_error",
            "stage": "generate_upf",
            "is_streaming": True
        })
        rag_result = f"ERROR: {str(e)}"
    timings["rag_search"] = time.time() - start_time
    rag_context = rag_result if not rag_result.startswith("ERROR") else ""
    progress_log.append("Node 2: UPF RAG search completed")
   
    llm = UPFChatGPTLLM(model=state["model_name"])
   
    await broadcast_progress({
        "message": "Node 2: Building UPF generation prompt",
        "conversation_id": state["conversation_id"],
        "thread_id": state["thread_id"],
        "message_type": "upf_agent",
        "stage": "generate_upf",
        "is_streaming": True
    })
    generate_prompt = f"""Generate UPF code based on this summary and RAG context. Use exact names from the summary. Follow the mandatory items in order and emulate standard UPF structure.
Summary: {summary}
RAG Context: {rag_context}
Output only the UPF code, ensuring hierarchy, switches, isolation with clamps, level shifters, retention, power state tables, VCMs, and refinable macros."""
    start_time = time.time()
    response = await llm.invoke(
        [
            SystemMessage(content="You are an expert in generating accurate UPF code matching diagrams per IEEE 1801. Use standard structure and exact names."),
            HumanMessage(content=generate_prompt)
        ],
        stream=True,
        conversation_id=state["conversation_id"],
        thread_id=state["thread_id"]
    )
    timings["model_generate_upf"] = time.time() - start_time
    generated_upf = response.content.strip()
    progress_log.append("Node 2: UPF code generated")
   
    try:
        validation_result = await validate_upf.ainvoke({
            "code": generated_upf,
            "conversation_id": state["conversation_id"],
            "thread_id": state["thread_id"]
        })
    except Exception as e:
        logger.error(f"Validation error: {e}")
        await broadcast_progress({
            "message": f"Validation error: {str(e)}",
            "conversation_id": state["conversation_id"],
            "thread_id": state["thread_id"],
            "message_type": "upf_error",
            "stage": "generate_upf",
            "is_streaming": True
        })
        validation_result = f"ERROR: {str(e)}"
    logger.info(f"UPF Validation: {validation_result}")
    progress_log.append(f"Node 2: Validation result: {validation_result}")
    await broadcast_progress({
        "message": f"Node 2: Validation result: {validation_result}",
        "conversation_id": state["conversation_id"],
        "thread_id": state["thread_id"],
        "message_type": "upf_agent",
        "stage": "generate_upf",
        "is_streaming": True
    })
   
    # Save consolidated result for this stage
    await save_stage_result(
        conversation_id=state["conversation_id"],
        thread_id=state["thread_id"],
        stage="generate_upf",
        data={
            "content": "Generated UPF code",
            "generated_upf": generated_upf,
            "run_status": "generated"
        }
    )
   
    return {
        "rag_context": rag_context,
        "generated_upf": generated_upf,
        "current_stage": "upf_generated",
        "timings": timings,
        "progress_log": progress_log
    }

async def upf_node_3_review_upf(state: UPFGenerationState, config: dict = None) -> UPFGenerationState:
    await broadcast_progress({
        "message": "Node 3: Starting UPF Review",
        "conversation_id": state["conversation_id"],
        "thread_id": state["thread_id"],
        "message_type": "upf_agent",
        "stage": "review_upf",
        "is_streaming": True
    })
    timings = state.get("timings", {})
    progress_log = state.get("progress_log", [])
    generated_upf = state["generated_upf"]
    version = state["selected_version"] or ""
   
    start_time = time.time()
    try:
        rag_result = await upf_rag_search.ainvoke({
            "query": f"Identify syntactic and logical errors in UPF code for: {generated_upf}",
            "conversation_id": state["conversation_id"],
            "thread_id": state["thread_id"]
        })
    except Exception as e:
        logger.error(f"RAG search for issues error: {e}")
        await broadcast_progress({
            "message": f"RAG search for issues error: {str(e)}",
            "conversation_id": state["conversation_id"],
            "thread_id": state["thread_id"],
            "message_type": "upf_error",
            "stage": "review_upf",
            "is_streaming": True
        })
        rag_result = f"ERROR: {str(e)}"
    timings["rag_search_issues"] = time.time() - start_time
    rag_context_issues = rag_result if not rag_result.startswith("ERROR") else ""
    progress_log.append("Node 3: UPF RAG search for issues completed")
   
    llm = UPFChatGPTLLM(model=state["model_name"])
   
    await broadcast_progress({
        "message": "Node 3: Building UPF review prompt",
        "conversation_id": state["conversation_id"],
        "thread_id": state["thread_id"],
        "message_type": "upf_agent",
        "stage": "review_upf",
        "is_streaming": True
    })
    analyze_prompt = f"""Analyze the following generated UPF code for syntactic and logical issues (IEEE 1801). Focus only on UPF-specific elements (e.g., domains, switches, isolation clamps, level shifters, VCMs, refinable macros). Compare to standard UPF practices for completeness.
Generated UPF: {generated_upf}
RAG Context: {rag_context_issues}
Think step by step: Identify only UPF syntactic and logical issues, such as missing domains/switches/isolation/level shifters/VCMs, incorrect hierarchy, or non-adherence to UPF standards. For each issue, provide a possible fix. Output only the list of issues and their suggested fixes. If no issues are found, output 'No issues found'."""
    start_time = time.time()
    response = await llm.invoke(
        [
            SystemMessage(content="You are an expert in reviewing UPF code for issues per IEEE 1801. Focus only on UPF - no TCL/SDC. Output only the issues and suggested fixes."),
            HumanMessage(content=analyze_prompt)
        ],
        stream=True,
        conversation_id=state["conversation_id"],
        thread_id=state["thread_id"]
    )
    timings["model_review"] = time.time() - start_time
    issues = response.content.strip()
    progress_log.append("Node 3: UPF review completed")
   
    try:
        validation_result = await validate_upf.ainvoke({
            "code": generated_upf,
            "conversation_id": state["conversation_id"],
            "thread_id": state["thread_id"]
        })
    except Exception as e:
        logger.error(f"Validation error: {e}")
        await broadcast_progress({
            "message": f"Validation error: {str(e)}",
            "conversation_id": state["conversation_id"],
            "thread_id": state["thread_id"],
            "message_type": "upf_error",
            "stage": "review_upf",
            "is_streaming": True
        })
        validation_result = f"ERROR: {str(e)}"
    logger.info(f"UPF Validation: {validation_result}")
    progress_log.append(f"Node 3: Validation result: {validation_result}")
    await broadcast_progress({
        "message": f"Node 3: Validation result: {validation_result}",
        "conversation_id": state["conversation_id"],
        "thread_id": state["thread_id"],
        "message_type": "upf_agent",
        "stage": "review_upf",
        "is_streaming": True
    })
   
    needs_fix = "no issues found" not in issues.lower() and len(issues) > 50
   
    # Save consolidated result for this stage
    await save_stage_result(
        conversation_id=state["conversation_id"],
        thread_id=state["thread_id"],
        stage="review_upf",
        data={
            "content": "UPF code reviewed",
            "issues": issues,
            "run_status": "reviewed" if not needs_fix else "issues_found"
        }
    )
   
    if needs_fix:
        progress_log.append("Node 3: Issues found; awaiting fix decision")
       
        # Ensure thread_id is always valid
        thread_id = state.get("thread_id") or (config.get("configurable", {}).get("thread_id") if config else None) or str(uuid_module.uuid4())
        logger.info(f"[UPF Node 3] Using thread_id: {thread_id}")
       
        # Update state with thread_id if it was missing
        state["thread_id"] = thread_id
       
        sse_message = {
            "message": f"Issues found in UPF code: {issues[:100]}...",
            "conversation_id": state["conversation_id"],
            "thread_id": thread_id,
            "message_type": "upf_agent",
            "run_status": "issues_found",
            "stage": "review_upf",
            "is_streaming": True
        }
        logger.info(f"[UPF Node 3] Broadcasting SSE message: {json.dumps(sse_message)}")
        await broadcast_progress(sse_message)
       
        return {
            "issues": issues,
            "needs_fix": True,
            "current_stage": "reviewed",
            "run_status": "issues_found",
            "timings": timings,
            "progress_log": progress_log,
            "thread_id": thread_id
        }
    else:
        progress_log.append("Node 3: No issues found; ending")
        return {
            "issues": issues,
            "needs_fix": False,
            "current_stage": "reviewed",
            "run_status": "finished",
            "timings": timings,
            "progress_log": progress_log,
            "thread_id": state.get("thread_id", "unknown")
        }

async def upf_node_4_fix_upf(state: UPFGenerationState) -> UPFGenerationState:
    await broadcast_progress({
        "message": "Node 4: Starting UPF Fix",
        "conversation_id": state["conversation_id"],
        "thread_id": state["thread_id"],
        "message_type": "upf_agent",
        "stage": "fix_upf",
        "is_streaming": True
    })
    timings = state.get("timings", {})
    progress_log = state.get("progress_log", [])
    generated_upf = state["generated_upf"]
    issues = state["issues"]
    version = state["selected_version"] or ""
   
    start_time = time.time()
    try:
        rag_result = await upf_rag_search.ainvoke({
            "query": f"Fix syntactic and logical errors in UPF code for with issues: {issues}",
            "conversation_id": state["conversation_id"],
            "thread_id": state["thread_id"]
        })
    except Exception as e:
        logger.error(f"RAG search for fixes error: {e}")
        await broadcast_progress({
            "message": f"RAG search for fixes error: {str(e)}",
            "conversation_id": state["conversation_id"],
            "thread_id": state["thread_id"],
            "message_type": "upf_error",
            "stage": "fix_upf",
            "is_streaming": True
        })
        rag_result = f"ERROR: {str(e)}"
    timings["rag_search_fix"] = time.time() - start_time
    rag_context_fix = rag_result if not rag_result.startswith("ERROR") else ""
    progress_log.append("Node 4: UPF RAG search for fixes completed")
   
    llm = UPFChatGPTLLM(model=state["model_name"])
   
    await broadcast_progress({
        "message": "Node 4: Building UPF fix prompt",
        "conversation_id": state["conversation_id"],
        "thread_id": state["thread_id"],
        "message_type": "upf_agent",
        "stage": "fix_upf",
        "is_streaming": True
    })
    fix_prompt = f"""Using the identified issues and suggested fixes, generate the corrected UPF code (IEEE 1801). Emulate standard UPF structure, using exact names from the original.
Issues and Suggested Fixes: {issues}
Original UPF Code: {generated_upf}
RAG Context: {rag_context_fix}
Output only the corrected UPF code, ensuring full hierarchy, switches, isolation with clamps, level shifters, retention, power state tables, VCMs, and refinable macros."""
    start_time = time.time()
    response = await llm.invoke(
        [
            SystemMessage(content="You are an expert in correcting UPF code to match diagrams per IEEE 1801. Use standard structure and fix all issues."),
            HumanMessage(content=fix_prompt)
        ],
        stream=True,
        conversation_id=state["conversation_id"],
        thread_id=state["thread_id"]
    )
    timings["model_fix_upf"] = time.time() - start_time
    fixed_upf = response.content.strip()
    progress_log.append("Node 4: Fixed UPF code generated")
   
    try:
        validation_result = await validate_upf.ainvoke({
            "code": fixed_upf,
            "conversation_id": state["conversation_id"],
            "thread_id": state["thread_id"]
        })
    except Exception as e:
        logger.error(f"Validation error: {e}")
        await broadcast_progress({
            "message": f"Validation error: {str(e)}",
            "conversation_id": state["conversation_id"],
            "thread_id": state["thread_id"],
            "message_type": "upf_error",
            "stage": "fix_upf",
            "is_streaming": True
        })
        validation_result = f"ERROR: {str(e)}"
    logger.info(f"Fixed UPF Validation: {validation_result}")
    progress_log.append(f"Node 4: Validation result: {validation_result}")
    await broadcast_progress({
        "message": f"Node 4: Validation result: {validation_result}",
        "conversation_id": state["conversation_id"],
        "thread_id": state["thread_id"],
        "message_type": "upf_agent",
        "stage": "fix_upf",
        "is_streaming": True
    })
   
    try:
        filename = f"upf_{uuid_module.uuid4()}.tcl"
        write_result = await write_upf_file.ainvoke({
            "content": fixed_upf,
            "filename": filename,
            "conversation_id": state["conversation_id"],
            "thread_id": state["thread_id"]
        })
    except Exception as e:
        logger.error(f"Write error: {e}")
        await broadcast_progress({
            "message": f"Write error: {str(e)}",
            "conversation_id": state["conversation_id"],
            "thread_id": state["thread_id"],
            "message_type": "upf_error",
            "stage": "fix_upf",
            "is_streaming": True
        })
        write_result = f"ERROR: {str(e)}"
    logger.info(f"Write UPF file result: {write_result}")
    progress_log.append(f"Node 4: Write result: {write_result}")
   
    # Save consolidated result for this stage
    await save_stage_result(
        conversation_id=state["conversation_id"],
        thread_id=state["thread_id"],
        stage="fix_upf",
        data={
            "content": "UPF code fixed",
            "generated_upf": fixed_upf,
            "issues": issues,
            "run_status": "finished"
        }
    )
   
    return {
        "generated_upf": fixed_upf,
        "issues": f"{issues}\nValidation Result: {validation_result}",
        "current_stage": "fixed",
        "run_status": "finished",
        "timings": timings,
        "progress_log": progress_log
    }

async def upf_node_finish(state: UPFGenerationState) -> UPFGenerationState:
    await broadcast_progress({
        "message": "Node Finish: UPF Generation Completed",
        "conversation_id": state["conversation_id"],
        "thread_id": state["thread_id"],
        "message_type": "upf_agent",
        "stage": "finished",
        "is_streaming": True
    })
    # Save consolidated result for this stage
    await save_stage_result(
        conversation_id=state["conversation_id"],
        thread_id=state["thread_id"],
        stage="finished",
        data={
            "content": "UPF generation completed",
            "run_status": "finished"
        }
    )
    return {
        "run_status": "finished",
        "current_stage": "finished"
    }