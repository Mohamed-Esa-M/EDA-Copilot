# upf_service.py (backend)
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
from typing import Literal
from backend.models.upf_models import UPFGenerationState
from backend.config.llm_config import upf_config  # Import UPFConfig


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

    async def invoke(self, messages, stream=True):
        logger.info(f"Invoking ChatGPT model `{self.model}` for UPF task with stream={stream}")
        await broadcast_progress(f"LLM {self.model} streaming UPF response")
        try:
            if stream:
                full_content = ""
                for chunk in self.llm.stream(messages):
                    if hasattr(chunk, 'content') and chunk.content:
                        full_content += chunk.content
                        await broadcast_progress(f"UPF LLM chunk received: {chunk.content[:50]}...")
                await broadcast_progress("UPF LLM response complete")
                return AIMessage(content=full_content.strip())
            else:
                response = self.llm.invoke(messages)
                await broadcast_progress("UPF LLM non-streaming response received")
                return AIMessage(content=response.content.strip())
        except Exception as e:
            error_msg = str(e)
            if "429" in error_msg or "rate_limit" in error_msg.lower():
                logger.error(f"Rate limit exceeded (429). Advice: Check OpenAI Dashboard: https://platform.openai.com/account/usage")
                await broadcast_progress(f"UPF LLM error: Rate limit exceeded (429)")
            else:
                logger.error(f"Error invoking ChatGPT for UPF: {e}")
                await broadcast_progress(f"UPF LLM error: {str(e)}")
            return AIMessage(content=f"ERROR: {str(e)}")

# ---------------- SSE Broadcasting (UPF-specific) ----------------
async def broadcast_progress(data):
    """Broadcast progress updates to the Redis channel."""
    redis_client = aioredis.from_url(upf_config.REDIS_URL)
    try:
        if isinstance(data, dict):
            message = json.dumps(data)
        else:
            message = str(data)
        await redis_client.publish(upf_config.PROGRESS_CHANNEL, message)
    finally:
        await redis_client.close()

# ---------------- Enhanced Tools (UPF-tuned) ----------------
@tool
async def upf_ocr_extract_text(image_source: str) -> str:
    """Extract text from an image using OCR, optimized for UPF diagrams."""
    logger.info(f"Extracting text from image: {image_source}")
    await broadcast_progress(f"OCR: Starting text extraction from {image_source}")
    try:
        if image_source.startswith(('http://', 'https://')):
            await broadcast_progress("OCR: Fetching image from URL")
            response = requests.get(image_source, timeout=10)
            response.raise_for_status()
            image_data = response.content
        else:
            await broadcast_progress("OCR: Reading local image file")
            with open(image_source, 'rb') as f:
                image_data = f.read()
        
        image = Image.open(io.BytesIO(image_data))
        await broadcast_progress("OCR: Performing text extraction")
        data = pytesseract.image_to_data(image, output_type=pytesseract.Output.DICT)
        n_boxes = len(data['text'])
        
        extracted_text = []
        for i in range(n_boxes):
            if int(data['conf'][i]) > 50 and data['text'][i].strip():
                extracted_text.append(data['text'][i])
        
        text = " ".join(extracted_text).strip()
        if len(text) > 1000:  # Token limit
            text = text[:1000] + "... [truncated]"
            await broadcast_progress("OCR: Text truncated to 1000 chars for token efficiency")
        logger.info(f"Extracted text length: {len(text)}")
        await broadcast_progress(f"OCR: Extracted {len(text)} characters")
        return text
    except Exception as e:
        logger.error(f"OCR error: {e}")
        await broadcast_progress(f"OCR error: {str(e)}")
        return f"ERROR: {str(e)}"

@tool
async def upf_rag_search(query: str, k: int = upf_config.RAG_K) -> str:
    """Search the UPF vector store for relevant context with enhanced retrieval for UPF standards."""
    logger.info(f"Searching UPF collection for query: '{query}' with k={k}")
    await broadcast_progress(f"RAG: Searching with query '{query[:50]}...' (k={k})")
    try:
        if not check_redis_connection():
            await broadcast_progress("RAG: Redis connection failed")
            return "ERROR: Redis connection failed"
        
        vector_store = RedisVectorStore(
            embeddings=embeddings,
            redis_url=upf_config.REDIS_URL,
            index_name=upf_config.REDIS_INDEX_NAME
        )
        
        await broadcast_progress("RAG: Performing similarity search")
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
        await broadcast_progress(f"RAG: Retrieved {len(unique_docs)} unique documents")
        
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
        await broadcast_progress(f"RAG: Average similarity score: {avg_score:.4f}")
        
        rag_details_log = f"rag_retrieval_details_{int(time.time())}.log"
        with open(rag_details_log, 'w') as f:
            f.write(f"Query: {query}\n")
            f.write(f"Metrics: Avg={avg_score:.4f}, Num={len(unique_docs)}\n\n")
            for i, (doc, score) in enumerate(unique_docs):
                f.write(f"Document {i+1} (Score: {score:.4f}):\n{doc.page_content}\n\n")
        logger.info(f"Detailed retrieval log saved to: {rag_details_log}")
        await broadcast_progress(f"RAG: Log saved to {rag_details_log}")
        
        if len(context) > 3000:
            context = context[:3000] + "... [truncated]"
            await broadcast_progress("RAG: Context truncated to 3000 chars for token efficiency")
        
        return context.strip() if context else "No relevant documents found"
    except Exception as e:
        logger.error(f"RAG search error: {e}")
        await broadcast_progress(f"RAG error: {str(e)}")
        return f"ERROR: {str(e)}"

@tool
async def write_upf_file(content: str, filename: str = "generated_upf.tcl") -> str:
    """Write the generated UPF file to a file in the upf_generation folder."""
    await broadcast_progress(f"Writing UPF file: {filename}")
    try:
        os.makedirs("upf_generation", exist_ok=True)
        path = os.path.join("upf_generation", filename)
        with open(path, 'w') as f:
            f.write(content)
        logger.info(f"File written to {path}")
        await broadcast_progress(f"UPF file written to {path}")
        return f"Success: File written to {path}"
    except Exception as e:
        logger.error(f"File write error: {e}")
        await broadcast_progress(f"File write error: {str(e)}")
        return f"ERROR: {str(e)}"

@tool
async def validate_upf(code: str) -> str:
    """Validate UPF code syntax per IEEE 1801 standards (simulated lint)."""
    await broadcast_progress("Validating UPF code")
    try:
        if "en-dash" in code or "–" in code:
            await broadcast_progress("Validation: Found invalid en-dashes")
            return "Error: Invalid characters (en-dashes) in code."
        if not code.startswith("upf_version"):
            await broadcast_progress("Validation: Missing UPF version declaration")
            return "Error: Missing UPF version declaration."
        # Additional UPF 4.0 check
        if "create_value_conversion_method" not in code and "4.0" in code:
            await broadcast_progress("Validation: Missing VCMs for UPF 4.0")
            return "Warning: UPF 4.0 expects Value Conversion Methods (VCMs)."
        await broadcast_progress("Validation: Passed basic checks")
        return "Validation passed: No basic syntax errors found."
    except Exception as e:
        await broadcast_progress(f"Validation error: {str(e)}")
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

# Custom async ToolNode
async def upf_async_tool_node(state):
    from langgraph.prebuilt import ToolNode
    tool_node = ToolNode(tools=tools)
    return await tool_node.ainvoke(state)

# ---------------- Node Functions ----------------
async def upf_node_1_extract_and_plan(state: UPFGenerationState) -> UPFGenerationState:
    await broadcast_progress("Node 1: Starting UPF Extract and Plan")
    timings = state.get("timings", {})
    progress_log = state.get("progress_log", [])
    
    start_time = time.time()
    logger.info(f"Input image_source: {state['image_source']}")
    try:
        ocr_result = await upf_ocr_extract_text.ainvoke({"image_source": state["image_source"]})
        logger.info(f"OCR result: {ocr_result}")
    except Exception as e:
        logger.error(f"OCR error: {e}")
        await broadcast_progress(f"OCR error: {str(e)}")
        ocr_result = f"ERROR: {str(e)}"
    timings["ocr_extraction"] = time.time() - start_time
    progress_log.append("Node 1: OCR extraction completed")
    
    extracted_text = ocr_result if not ocr_result.startswith("ERROR") else ""
    
    if not extracted_text:
        await broadcast_progress("Node 1: No text extracted; ending")
        progress_log.append("Node 1: No text extracted")
        return {
            "extracted_text": extracted_text,
            "summary": "No text extracted",
            "current_stage": "error",
            "timings": timings,
            "run_status": "finished",
            "progress_log": progress_log
        }
    
    llm = UPFChatGPTLLM(model=state["model_name"])
    
    await broadcast_progress("Node 1: Building UPF plan prompt")
    plan_prompt = f"""Extract and identify key UPF elements from the image text. Then summarize the steps needed for UPF generation based on the mandatory items in the following order, ensuring to use exact names from the text. Incorporate UPF 4.0 features (IEEE 1801-2024) if applicable, such as VCMs and refinable macros:
1. Top-level power domain 
2. Supply nets 
3. Supply sets
4. Power domain hierarchy 
5. Power switches 
6. Isolation constraints 
7. Retention / state-behavior constraints (enhanced in UPF 4.0 for complex clocks/setup)
8. Level-shift / level-change constraints 
9. Power-state tables and transitions 
10. Supply-port attributes
11. Value Conversion Methods (VCMs) - migrate from VCTs if using older versions
12. Refinable macros for IP reuse (new in UPF 4.0)
13. Source / sink filters, name prefixes/suffixes 
14. No vendor-specific extensions
15. Correct syntax & hierarchical paths (including mixed-signal support in 4.0)
16. Consistency with the HDL netlist
17. Validation / linting (with successive refinement flows)

Extracted text: {extracted_text}

Output only the summarized steps in the specified order, using exact elements from the text."""
    start_time = time.time()
    response = await llm.invoke([
        SystemMessage(content="You are an expert at planning UPF generation steps from image diagrams. Use exact names and structures per IEEE 1801-2024."),
        HumanMessage(content=plan_prompt)
    ], stream=True)
    timings["model_plan"] = time.time() - start_time
    summary = response.content.strip()
    progress_log.append("Node 1: UPF Plan generated")
    await broadcast_progress("Node 1: UPF Plan generated")
    
    return {
        "extracted_text": extracted_text,
        "summary": summary,
        "current_stage": "planned",
        "run_status": "version_select",
        "timings": timings,
        "progress_log": progress_log
    }

async def upf_node_2_generate_upf(state: UPFGenerationState) -> UPFGenerationState:
    await broadcast_progress("Node 2: Starting UPF Generation")
    timings = state.get("timings", {})
    progress_log = state.get("progress_log", [])
    summary = state["summary"]
    version = state["selected_version"] or "4.0"  # Default to UPF 4.0
    
    start_time = time.time()
    try:
        rag_result = await upf_rag_search.ainvoke({"query": f"UPF {version} code examples for switches, isolation, level shifters, VCMs, refinable macros based on: {summary}"})
    except Exception as e:
        logger.error(f"RAG search error: {str(e)}")
        await broadcast_progress(f"RAG search error: {str(e)}")
        rag_result = f"ERROR: {str(e)}"
    timings["rag_search"] = time.time() - start_time
    rag_context = rag_result if not rag_result.startswith("ERROR") else ""
    progress_log.append("Node 2: UPF RAG search completed")
    
    llm = UPFChatGPTLLM(model=state["model_name"])
    
    await broadcast_progress("Node 2: Building UPF generation prompt")
    generate_prompt = f"""Generate UPF code for version {version} (IEEE 1801 standard) based on this summary and RAG context. Use exact names from the summary. Follow the mandatory items in order and emulate standard UPF structure. For UPF 4.0+, use VCMs instead of VCTs, refinable macros for IP, improved retention modeling, and mixed-signal features if relevant:

Summary: {summary}

RAG Context: {rag_context}

Output only the UPF code for version {version}, ensuring hierarchy, switches, isolation with clamps, level shifters, retention, power state tables, VCMs, and refinable macros."""
    start_time = time.time()
    response = await llm.invoke([
        SystemMessage(content="You are an expert in generating accurate UPF code matching diagrams per IEEE 1801-2024. Use standard structure and exact names."),
        HumanMessage(content=generate_prompt)
    ], stream=True)
    timings["model_generate_upf"] = time.time() - start_time
    generated_upf = response.content.strip()
    progress_log.append("Node 2: UPF code generated")
    
    try:
        validation_result = await validate_upf.ainvoke({"code": generated_upf})
    except Exception as e:
        logger.error(f"Validation error: {str(e)}")
        await broadcast_progress(f"Validation error: {str(e)}")
        validation_result = f"ERROR: {str(e)}"
    logger.info(f"UPF Validation: {validation_result}")
    progress_log.append(f"Node 2: Validation result: {validation_result}")
    await broadcast_progress(f"Node 2: Validation result: {validation_result}")
    
    return {
        "rag_context": rag_context,
        "generated_upf": generated_upf,
        "current_stage": "upf_generated",
        "timings": timings,
        "progress_log": progress_log
    }

async def upf_node_3_review_upf(state: UPFGenerationState, config: dict = None) -> UPFGenerationState:
    await broadcast_progress("Node 3: Starting UPF Review")
    timings = state.get("timings", {})
    progress_log = state.get("progress_log", [])
    generated_upf = state["generated_upf"]
    version = state["selected_version"] or "4.0"
    
    start_time = time.time()
    try:
        rag_result = await upf_rag_search.ainvoke({"query": f"Identify syntactic and logical errors in UPF {version} code for: {generated_upf}"})
    except Exception as e:
        logger.error(f"RAG search for issues error: {str(e)}")
        await broadcast_progress(f"RAG search for issues error: {str(e)}")
        rag_result = f"ERROR: {str(e)}"
    timings["rag_search_issues"] = time.time() - start_time
    rag_context_issues = rag_result if not rag_result.startswith("ERROR") else ""
    progress_log.append("Node 3: UPF RAG search for issues completed")
    
    llm = UPFChatGPTLLM(model=state["model_name"])
    
    await broadcast_progress("Node 3: Building UPF review prompt")
    analyze_prompt = f"""Analyze the following generated UPF code for syntactic and logical issues for version {version} (IEEE 1801). Focus only on UPF-specific elements (e.g., domains, switches, isolation clamps, level shifters, VCMs, refinable macros). Compare to standard UPF practices for completeness, ensuring VCMs for 4.0+ and no VCTs.

Generated UPF: {generated_upf}

RAG Context: {rag_context_issues}

Think step by step: Identify only UPF syntactic and logical issues, such as missing domains/switches/isolation/level shifters/VCMs, incorrect hierarchy, or non-adherence to UPF {version} standards. For each issue, provide a possible fix. Output only the list of issues and their suggested fixes. If no issues are found, output 'No issues found'."""
    start_time = time.time()
    response = await llm.invoke([
        SystemMessage(content="You are an expert in reviewing UPF code for issues per IEEE 1801-2024. Focus only on UPF - no TCL/SDC. Output only the issues and suggested fixes."),
        HumanMessage(content=analyze_prompt)
    ], stream=True)
    timings["model_review"] = time.time() - start_time
    issues = response.content.strip()
    progress_log.append("Node 3: UPF review completed")
    
    try:
        validation_result = await validate_upf.ainvoke({"code": generated_upf})
    except Exception as e:
        logger.error(f"Validation error: {str(e)}")
        await broadcast_progress(f"Validation error: {str(e)}")
        validation_result = f"ERROR: {str(e)}"
    logger.info(f"UPF Validation: {validation_result}")
    progress_log.append(f"Node 3: Validation result: {validation_result}")
    await broadcast_progress(f"Node 3: Validation result: {validation_result}")
    
    needs_fix = "no issues found" not in issues.lower() and len(issues) > 50
    
    if needs_fix:
        progress_log.append("Node 3: Issues found; awaiting fix decision")
        
        # Ensure thread_id is always valid
        thread_id = state.get("thread_id") or (config.get("configurable", {}).get("thread_id") if config else None) or str(uuid_module.uuid4())
        logger.info(f"[UPF Node 3] Using thread_id: {thread_id}")
        
        # Update state with thread_id if it was missing
        state["thread_id"] = thread_id
        
        sse_message = {
            "message": f"Issues found in UPF code: {issues[:100]}...",
            "thread_id": thread_id,
            "run_status": "issues_found"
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
    await broadcast_progress("Node 4: Starting UPF Fix")
    timings = state.get("timings", {})
    progress_log = state.get("progress_log", [])
    generated_upf = state["generated_upf"]
    issues = state["issues"]
    version = state["selected_version"] or "4.0"
    
    start_time = time.time()
    try:
        rag_result = await upf_rag_search.ainvoke({"query": f"Fix syntactic and logical errors in UPF {version} code for with issues: {issues}"})
    except Exception as e:
        logger.error(f"RAG search for fixes error: {str(e)}")
        await broadcast_progress(f"RAG search for fixes error: {str(e)}")
        rag_result = f"ERROR: {str(e)}"
    timings["rag_search_fix"] = time.time() - start_time
    rag_context_fix = rag_result if not rag_result.startswith("ERROR") else ""
    progress_log.append("Node 4: UPF RAG search for fixes completed")
    
    llm = UPFChatGPTLLM(model=state["model_name"])
    
    await broadcast_progress("Node 4: Building UPF fix prompt")
    fix_prompt = f"""Using the identified issues and suggested fixes, generate the corrected UPF code for version {version} (IEEE 1801). Emulate standard UPF structure, using exact names from the original. Ensure VCMs for 4.0+, refinable macros, and mixed-signal support if applicable.

Issues and Suggested Fixes: {issues}

Original UPF Code: {generated_upf}

RAG Context: {rag_context_fix}

Output only the corrected UPF code for version {version}, ensuring full hierarchy, switches, isolation with clamps, level shifters, retention, power state tables, VCMs, and refinable macros."""
    start_time = time.time()
    response = await llm.invoke([
        SystemMessage(content="You are an expert in correcting UPF code to match diagrams per IEEE 1801-2024. Use standard structure and fix all issues."),
        HumanMessage(content=fix_prompt)
    ], stream=True)
    timings["model_fix_upf"] = time.time() - start_time
    fixed_upf = response.content.strip()
    progress_log.append("Node 4: Fixed UPF code generated")
    
    try:
        validation_result = await validate_upf.ainvoke({"code": fixed_upf})
    except Exception as e:
        logger.error(f"Validation error: {str(e)}")
        await broadcast_progress(f"Validation error: {str(e)}")
        validation_result = f"ERROR: {str(e)}"
    logger.info(f"Fixed UPF Validation: {validation_result}")
    progress_log.append(f"Node 4: Validation result: {validation_result}")
    await broadcast_progress(f"Node 4: Validation result: {validation_result}")
    
    try:
        filename = f"upf_v{version}_{uuid_module.uuid4()}.tcl"
        write_result = await write_upf_file.ainvoke({"content": fixed_upf, "filename": filename})
    except Exception as e:
        logger.error(f"Write error: {str(e)}")
        await broadcast_progress(f"Write error: {str(e)}")
        write_result = f"ERROR: {str(e)}"
    logger.info(f"Write UPF file result: {write_result}")
    progress_log.append(f"Node 4: Write result: {write_result}")
    
    return {
        "generated_upf": fixed_upf,
        "issues": f"{issues}\nValidation Result: {validation_result}",
        "current_stage": "fixed",
        "run_status": "finished",
        "timings": timings,
        "progress_log": progress_log
    }

async def upf_node_finish(state: UPFGenerationState) -> UPFGenerationState:
    return {
        "run_status": "finished",
        "current_stage": "finished"
    }