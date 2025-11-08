import os
import io
import logging
import time
import uuid as uuid_module
import redis
import requests
import re  
from PIL import Image
import pytesseract
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage
from langchain_core.tools import tool
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_redis import RedisVectorStore
from langchain_openai import ChatOpenAI
import json
import cv2
import numpy as np
import aiofiles
import redis.asyncio as aioredis
from urllib.parse import urlparse, parse_qs  
from typing import Literal, Optional, Dict, List, Tuple
from backend.models.upf_models import UPFGenerationState
from backend.config.llm_config import upf_config
from sqlalchemy.orm import sessionmaker
from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from backend.models.conversation_metadata import ConversationMetadata
from backend.models.conversation_history import ConversationHistory
from backend.models.base import engine, get_db
from paddleocr import PaddleOCR
from io import BytesIO
import aiohttp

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
print("testing !!!!! ---->",upf_config.EMBEDDING_MODEL,upf_config.REDIS_INDEX_NAME)
# Initialize embeddings using UPFConfig
logger.info("Initializing HuggingFace embeddings for UPF context")
embeddings = HuggingFaceEmbeddings(
    model_name=upf_config.EMBEDDING_MODEL,
    model_kwargs={"device": upf_config.EMBEDDING_DEVICE},
    encode_kwargs={"normalize_embeddings": upf_config.EMBEDDING_NORMALIZE}
)

# Verify embedding dimensions match (diagnostic)
test_embedding = embeddings.embed_query("test query")
logger.info(f"Embedding dimension: {len(test_embedding)}")

# DB session maker
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# ---------------- Diagnostic Functions ----------------
def diagnose_vector_store():
    """Diagnostic function to verify vector store state."""
    try:
        vector_store = RedisVectorStore(
            embeddings=embeddings,
            redis_url=upf_config.REDIS_URL,
            index_name=upf_config.REDIS_INDEX_NAME
        )
       
        client = redis.from_url(upf_config.REDIS_URL)
       
        # List all available indices
        try:
            indices = client.execute_command("FT._LIST")
            logger.info(f"Available indices: {indices}")
            logger.info(f"Looking for index: {upf_config.REDIS_INDEX_NAME}")
        except Exception as e:
            logger.error(f"Error listing indices: {e}")
       
        # Get index info
        try:
            index_info = client.execute_command("FT.INFO", upf_config.REDIS_INDEX_NAME)
            logger.info(f"Index info: {index_info}")
        except Exception as e:
            logger.error(f"Index '{upf_config.REDIS_INDEX_NAME}' does not exist: {e}")
           
        # Check document count
        try:
            # FT.SEARCH returns [total_count, ...] for LIMIT 0 0
            search_result = client.execute_command("FT.SEARCH", upf_config.REDIS_INDEX_NAME, "*", "LIMIT", "0", "0")
            doc_count = search_result[0] if search_result else 0
            logger.info(f"Document count: {doc_count}")
        except Exception as e:
            logger.error(f"Error counting documents: {e}")
           
    except Exception as e:
        logger.error(f"Vector store diagnostic error: {e}")

def check_vector_store_connection():
    """Enhanced check for vector store operations beyond basic ping."""
    try:
        if not check_redis_connection():
            return False
        vector_store = RedisVectorStore(
            embeddings=embeddings,
            redis_url=upf_config.REDIS_URL,
            index_name=upf_config.REDIS_INDEX_NAME
        )
        # Try a simple search
        test_results = vector_store.similarity_search("test", k=1)
        logger.info(f"Vector store test returned {len(test_results)} results")
        return True
    except Exception as e:
        logger.error(f"Vector store connection failed: {e}")
        return False

def comprehensive_redis_diagnostics(redis_url, index_name, embeddings):
    """Comprehensive Redis diagnostics for UPF vector store."""
    try:
        # Run existing diagnostics
        diagnose_vector_store()
       
        # Check connection
        connection_ok = check_vector_store_connection()
       
        if not connection_ok:
            logger.error("Redis connection diagnostic failed")
            return False
           
        logger.info("Comprehensive Redis diagnostics passed")
        return True
    except Exception as e:
        logger.error(f"Comprehensive Redis diagnostics failed: {e}")
        return False

def check_upf_data_ingestion_status(redis_url, index_name):
    """Check if data has been ingested into the UPF index by verifying document count."""
    try:
        client = redis.from_url("redis://localhost:6379")
        search_result = client.execute_command("FT.SEARCH", index_name, "*", "LIMIT", "0", "0")
        doc_count = search_result[0] if search_result else 0
        if doc_count > 0:
            logger.info(f"Data ingested: {doc_count} documents")
            return True
        else:
            logger.warning("No documents in index")
            return False
    except Exception as e:
        logger.error(f"Ingestion status check failed: {e}")
        return False

async def test_rag_query():
    """Test the RAG system with a sample query before starting the application."""
    logger.info("=" * 60)
    logger.info("Starting RAG test query")
    print("=" * 60)
    print("Starting RAG test query")
   
    if not check_redis_connection():
        logger.error("RAG test: Cannot connect to Redis at %s", upf_config.REDIS_URL)
        print(f"ERROR: Cannot connect to Redis at {upf_config.REDIS_URL}")
        print("HINT: Ensure Redis server is running with RediSearch module and port 6379 is accessible.")
        return False
   
    try:
        logger.info("Creating Redis vector store instance for index: %s", upf_config.REDIS_INDEX_NAME)
        vector_store = RedisVectorStore(
            embeddings=embeddings,
            redis_url=upf_config.REDIS_URL,
            index_name=upf_config.REDIS_INDEX_NAME
        )
        logger.info("Redis vector store instance created successfully")
       
        # Check index document count
        client = redis.from_url(upf_config.REDIS_URL, decode_responses=True)
        try:
            index_info = client.execute_command("FT.INFO", upf_config.REDIS_INDEX_NAME)
            doc_count = index_info[index_info.index('num_docs') + 1] if 'num_docs' in index_info else 0
            logger.info("RAG test: Document count in index '%s': %s", upf_config.REDIS_INDEX_NAME, doc_count)
            print(f"INFO: Document count in index '{upf_config.REDIS_INDEX_NAME}': {doc_count}")
            if doc_count == 0:
                logger.warning("RAG test: No documents found in index '%s'", upf_config.REDIS_INDEX_NAME)
                print(f"WARNING: No documents found in index '{upf_config.REDIS_INDEX_NAME}'")
                print("HINT: Run document ingestion to populate the index.")
                return False
        except Exception as e:
            logger.error("RAG test: Index '%s' not found: %s", upf_config.REDIS_INDEX_NAME, e)
            print(f"ERROR: Index '{upf_config.REDIS_INDEX_NAME}' not found: {e}")
            print("HINT: Run document ingestion to create the index.")
            return False
       
        # Run test query
        test_query = "test UPF code"
        logger.info("RAG test: Running test query: '%s'", test_query)
        print(f"INFO: Running test query: '{test_query}'")
        result = await upf_rag_search.ainvoke({"query": test_query})
       
        if result.startswith("ERROR"):
            logger.error("RAG test: Failed with error: %s", result)
            print(f"ERROR: RAG test query failed: {result}")
            return False
       
        if result == "No relevant documents found":
            logger.warning("RAG test: No documents found for query '%s'", test_query)
            print(f"WARNING: No documents found for query '{test_query}'")
            print("HINT: Ensure the Redis index 'upf' contains relevant UPF-related documents.")
            return False
       
        logger.info("RAG test: Successfully retrieved context. Length: %s characters", len(result))
        print(f"SUCCESS: RAG test query successful. Retrieved context length: {len(result)} characters")
        print(f"INFO: Context preview: {result[:100]}...")
        return True
   
    except Exception as e:
        logger.error("RAG test: Failed to execute test query: %s", str(e))
        print(f"ERROR: RAG test query failed: {str(e)}")
        print("HINT: Ensure Redis server is running with RediSearch module and the index is properly configured.")
        return False

@tool
async def upf_rag_search(query: str, k: int = 5, conversation_id: str = None, thread_id: str = None) -> str:
    """
    Search the UPF vector store for relevant context using dynamic collections with enhanced retrieval and accuracy logging.
    Always attempts retrieval (no hard aborts). Returns 'No relevant documents found' if empty.
    """
    logger.info(f"Searching UPF collection for query: '{query}' with k={k}")
    logger.info(f"RAG Query Details: length={len(query)}, terms={query.split()[:10]}...")
    await broadcast_progress({
        "message": f"RAG: Searching with query '{query[:50]}...' (k={k})",
        "conversation_id": conversation_id,
        "thread_id": thread_id,
        "message_type": "upf_agent",
        "stage": "rag_search",
        "is_streaming": True
    })
    try:
        # Check Redis connection using config
        if not check_redis_connection(upf_config.REDIS_URL):
            logger.error("Redis connection failed")
            await broadcast_progress({
                "message": "RAG: Redis connection failed",
                "conversation_id": conversation_id,
                "thread_id": thread_id,
                "message_type": "upf_agent",
                "stage": "rag_search",
                "is_streaming": True
            })
            return "ERROR: Redis connection failed"
        # Extract version from query if provided (e.g., "UPF 2.1" -> "upf2")
        version_match = re.search(r"UPF\s+(\d+\.\d+)", query)
        version = version_match.group(1) if version_match else None
        collection_name = f"upf{version.split('.')[0]}" if version else "upf"
        logger.info(f"Using collection: {collection_name}")
        # Initialize vector store with dynamic index
        vector_store = RedisVectorStore(
            embeddings=embeddings,
            redis_url=upf_config.REDIS_URL,
            index_name=collection_name
        )
        await broadcast_progress({
            "message": f"RAG: Performing similarity search on {collection_name}",
            "conversation_id": conversation_id,
            "thread_id": thread_id,
            "message_type": "upf_agent",
            "stage": "rag_search",
            "is_streaming": True
        })
        start_time = time.time()
        # Perform initial similarity search
        docs_with_scores: List[Tuple] = vector_store.similarity_search_with_score(query, k=k)
        # Expand query if no results
        if not docs_with_scores:
            expanded_query = f"{query} UPF specification version {version or 'generic'} commands"
            logger.info(f"No results found; retrying with expanded query: {expanded_query}")
            docs_with_scores = vector_store.similarity_search_with_score(expanded_query, k=k)
        # Deduplicate results
        unique_docs = []
        seen_content = set()
        for doc, score in docs_with_scores:
            content_hash = hash(doc.page_content[:200])
            if content_hash not in seen_content:
                seen_content.add(content_hash)
                unique_docs.append((doc, score))
        # Sort and limit
        unique_docs = sorted(unique_docs, key=lambda x: x[1], reverse=True)[:k]
        logger.info(f"Total unique documents retrieved: {len(unique_docs)}")
        await broadcast_progress({
            "message": f"RAG: Retrieved {len(unique_docs)} unique documents from {collection_name}",
            "conversation_id": conversation_id,
            "thread_id": thread_id,
            "message_type": "upf_agent",
            "stage": "rag_search",
            "is_streaming": True
        })
        if not unique_docs:
            logger.info("No relevant documents found")
            await broadcast_progress({
                "message": "RAG: No relevant documents found",
                "conversation_id": conversation_id,
                "thread_id": thread_id,
                "message_type": "upf_agent",
                "stage": "rag_search",
                "is_streaming": True
            })
            return "No relevant documents found"
        # Build context with focus on command accuracy
        scores = [score for _, score in unique_docs]
        context = ""
        for i, (doc, score) in enumerate(unique_docs):
            content = doc.page_content.strip()
            metadata = doc.metadata or {}
            logger.info(f"Document {i+1}: Score = {score:.4f}, Metadata: {metadata}")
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
        # Save retrieval log
        os.makedirs("rag_logs", exist_ok=True)
        rag_details_log = os.path.join("rag_logs", f"rag_retrieval_details_{collection_name}_{int(time.time())}.log")
        try:
            with open(rag_details_log, 'w') as f:
                f.write(f"Query: {query}\n")
                f.write(f"Metrics: Avg={avg_score:.4f}, Num={len(unique_docs)}\n\n")
                for i, (doc, score) in enumerate(unique_docs):
                    metadata = doc.metadata or {}
                    f.write(f"Document {i+1} (Score: {score:.4f}, Metadata: {metadata}):\n{doc.page_content}\n\n")
            logger.info(f"Detailed retrieval log saved to: {rag_details_log}")
            await broadcast_progress({
                "message": f"RAG: Log saved to {rag_details_log}",
                "conversation_id": conversation_id,
                "thread_id": thread_id,
                "message_type": "upf_agent",
                "stage": "rag_search",
                "is_streaming": True
            })
        except Exception as e:
            logger.error(f"Failed to write retrieval log: {e}")
            await broadcast_progress({
                "message": f"RAG: Failed to write retrieval log: {str(e)}",
                "conversation_id": conversation_id,
                "thread_id": thread_id,
                "message_type": "upf_agent",
                "stage": "rag_search",
                "is_streaming": True
            })
        if len(context) > 3000:
            context = context[:3000] + "... [truncated]"
            logger.info("Context truncated to 3000 chars for token efficiency")
            await broadcast_progress({
                "message": "RAG: Context truncated to 3000 chars for token efficiency",
                "conversation_id": conversation_id,
                "thread_id": thread_id,
                "message_type": "upf_agent",
                "stage": "rag_search",
                "is_streaming": True
            })
        return context.strip()
    except Exception as e:
        logger.error(f"RAG search error: {e}")
        await broadcast_progress({
            "message": f"RAG error: {str(e)}",
            "conversation_id": conversation_id,
            "thread_id": thread_id,
            "message_type": "upf_agent",
            "stage": "rag_search",
            "is_streaming": True
        })
        return f"ERROR: {str(e)}"


# ---------------- LLM Wrapper (UPF-tuned) ----------------
class UPFChatGPTLLM:
    def __init__(self, model=upf_config.DEFAULT_MODEL_NAME):
        self.model = model
        if model == "gpt-4o" and not upf_config.OPENAI_API_KEY:
            logger.warning("Using 'gpt-4o' requires a funded OpenAI account. Consider 'gpt-4o-mini' to reduce costs.")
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
                    "message_type": "upf_agent",
                    "stage": "extract_and_plan",
                    "is_streaming": True
                })
            else:
                logger.error(f"Error invoking ChatGPT for UPF: {e}")
                await broadcast_progress({
                    "message": f"UPF LLM error: {str(e)}",
                    "conversation_id": conversation_id,
                    "thread_id": thread_id,
                    "message_type": "upf_agent",
                    "stage": "extract_and_plan",
                    "is_streaming": True
                })
            return AIMessage(content=f"ERROR: {str(e)}")
    async def stream(self, messages, conversation_id=None, thread_id=None):
        logger.info(f"Streaming ChatGPT model `{self.model}` for UPF task")
        await broadcast_progress({
            "message": f"LLM {self.model} streaming UPF response",
            "conversation_id": conversation_id,
            "thread_id": thread_id,
            "message_type": "upf_chat",
            "stage": "generate_response",
            "is_streaming": True
        })
        try:
            for chunk in self.llm.stream(messages):
                if hasattr(chunk, 'content') and chunk.content:
                    yield chunk
                    await broadcast_progress({
                        "message": f"UPF LLM chunk received: {chunk.content[:50]}...",
                        "conversation_id": conversation_id,
                        "thread_id": thread_id,
                        "message_type": "upf_chat",
                        "stage": "generate_response",
                        "is_streaming": True
                    })
            await broadcast_progress({
                "message": "UPF LLM streaming complete",
                "conversation_id": conversation_id,
                "thread_id": thread_id,
                "message_type": "upf_chat",
                "stage": "generate_response",
                "is_streaming": True
            })
        except Exception as e:
            logger.error(f"Error streaming ChatGPT for UPF: {e}")
            await broadcast_progress({
                "message": f"UPF LLM error: {str(e)}",
                "conversation_id": conversation_id,
                "thread_id": thread_id,
                "message_type": "upf_agent",
                "stage": "generate_response",
                "is_streaming": True
            })
            raise

async def download_image(url: str) -> str:
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=30) as response:
                response.raise_for_status()
                content = await response.read()

        parsed_url = urlparse(url)
        file_extension = os.path.splitext(parsed_url.path)[1] or '.jpg'
        temp_path = f"temp_download_{uuid_module.uuid4()}{file_extension}"

        async with aiofiles.open(temp_path, 'wb') as f:
            await f.write(content)

        logger.info(f"Downloaded image from {url} to {temp_path}")
        return temp_path

    except Exception as e:
        logger.error(f"Failed to download image from {url}: {e}")
        raise Exception(f"Image download failed: {str(e)}")

ocr_instance: PaddleOCR | None = None

def _get_ocr() -> PaddleOCR:
    global ocr_instance
    if ocr_instance is None:
        ocr_instance = PaddleOCR(lang='en', use_angle_cls=False)
    return ocr_instance

def extract_text_paddleocr(image_path: str) -> List[Dict]:
    """Extract text with PaddleOCR (supports local file or URL)."""
    try:
        ocr = _get_ocr()
        # NOTE: ocr.ocr returns [[line, ...]] where line = [bbox, (text, conf)]
        results = ocr.ocr(image_path, cls=False)

        text_elements: List[Dict] = []
        if not results or not results[0]:
            logger.info("PaddleOCR detected no text.")
            return []

        for line in results[0]:
            if len(line) < 2:
                continue
            bbox_raw, (text, conf) = line
            text = str(text).strip()
            confidence = float(conf) if conf is not None else 1.0

            # bbox is list of 4 points
            bbox = [[float(p[0]), float(p[1])] for p in bbox_raw]

            text_elements.append(process_text_element(text, confidence, bbox))

        # Filter low-confidence
        return [e for e in text_elements if e['text'] and e['confidence'] > 0.5]

    except Exception as e:
        logger.error(f"PaddleOCR failed: {e}", exc_info=True)
        return []

def get_image_dimensions(image_path: str) -> Tuple[int, int]:
    """Return (width, height) for local file or remote URL."""
    try:
        if image_path.lower().startswith(('http://', 'https://')):
            resp = requests.get(image_path, timeout=15)
            resp.raise_for_status()
            pil_img = Image.open(io.BytesIO(resp.content))
            return pil_img.size                     # (w, h)
        else:
            img = cv2.imread(image_path)
            if img is None:
                raise ValueError("cv2 failed to load image")
            return img.shape[1], img.shape[0]        # (w, h)
    except Exception as e:
        logger.error(f"Cannot get image size: {e}")
        return 1000, 1000

def detect_colored_shapes(img):
    """Detect shapes with colored backgrounds including various polygon types."""
    shapes_detected = []

    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    color_ranges = {
        'light_green': ([35, 20, 100], [85, 255, 255]),
        'light_blue': ([90, 20, 100], [130, 255, 255]),
        'light_yellow': ([20, 20, 100], [35, 255, 255]),
        'light_pink': ([140, 20, 100], [170, 255, 255]),
        'light_purple': ([125, 20, 100], [145, 255, 255]),
        'cyan': ([85, 50, 100], [95, 255, 255]),
        'orange': ([10, 50, 100], [25, 255, 255]),
        'red': ([0, 50, 100], [10, 255, 255]),
        'light_gray': ([0, 0, 150], [180, 30, 240]),
    }

    _, sat, _ = cv2.split(hsv)
    colored_mask = cv2.threshold(sat, 30, 255, cv2.THRESH_BINARY)[1]

    combined_mask = np.zeros_like(gray)
    for color_name, (lower, upper) in color_ranges.items():
        mask = cv2.inRange(hsv, np.array(lower), np.array(upper))
        combined_mask = cv2.bitwise_or(combined_mask, mask)

    combined_mask = cv2.bitwise_or(combined_mask, colored_mask)

    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    combined_mask = cv2.morphologyEx(combined_mask, cv2.MORPH_CLOSE, kernel)
    combined_mask = cv2.morphologyEx(combined_mask, cv2.MORPH_OPEN, kernel)

    contours, _ = cv2.findContours(combined_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    for contour in contours:
        area = cv2.contourArea(contour)
        if area < 800:
            continue

        x, y, w, h = cv2.boundingRect(contour)

        aspect_ratio = float(max(w, h)) / float(min(w, h)) if min(w, h) > 0 else 0
        if aspect_ratio > 6:
            continue

        if w < 20 or h < 20:
            continue

        extent = area / (w * h) if (w * h) > 0 else 0
        if extent < 0.4:
            continue

        hull = cv2.convexHull(contour)
        hull_area = cv2.contourArea(hull)
        solidity = area / hull_area if hull_area > 0 else 0
        if solidity < 0.6:
            continue

        peri = cv2.arcLength(contour, True)

        approx_values = [0.02, 0.03, 0.04, 0.05]
        best_approx = None
        best_vertices = 0

        for approx_val in approx_values:
            approx = cv2.approxPolyDP(contour, approx_val * peri, True)
            vertices = len(approx)
            if vertices >= 3 and vertices <= 12:
                best_approx = approx
                best_vertices = vertices
                break

        if best_approx is None:
            approx = cv2.approxPolyDP(contour, 0.04 * peri, True)
        else:
            approx = best_approx

        M = cv2.moments(contour)
        if M["m00"] != 0:
            cx = int(M["m10"] / M["m00"])
            cy = int(M["m01"] / M["m00"])
        else:
            cx, cy = x + w // 2, y + h // 2

        mask = np.zeros(gray.shape, np.uint8)
        cv2.drawContours(mask, [contour], 0, 255, -1)
        mean_color = cv2.mean(img, mask=mask)[:3]
        mean_color_bgr = tuple(map(int, mean_color))

        b, g, r = mean_color_bgr
        max_channel = max(r, g, b)
        min_channel = min(r, g, b)
        color_diff = max_channel - min_channel

        if max_channel > 240 and color_diff < 30:
            continue
        if max_channel < 50:
            continue

        shape_type = "Unknown"
        vertices = len(approx)
        circularity = 4 * np.pi * area / (peri * peri) if peri > 0 else 0

        if vertices == 3:
            shape_type = "Triangle"
        elif vertices == 4:
            shape_aspect = float(w) / h if h > 0 else 1
            angles = []
            for i in range(4):
                p1 = approx[i][0]
                p2 = approx[(i+1) % 4][0]
                p3 = approx[(i+2) % 4][0]
                v1 = p1 - p2
                v2 = p3 - p2
                angle = np.arccos(np.dot(v1, v2) / (np.linalg.norm(v1) * np.linalg.norm(v2) + 1e-5))
                angles.append(np.degrees(angle))

            if len(angles) == 4:
                if abs(angles[0] - angles[2]) < 15 and abs(angles[1] - angles[3]) < 15:
                    if abs(angles[0] - 90) > 15:
                        shape_type = "Diamond"
                    elif 0.9 <= shape_aspect <= 1.1:
                        shape_type = "Square"
                    else:
                        shape_type = "Rectangle"
                elif 0.9 <= shape_aspect <= 1.1:
                    shape_type = "Square"
                else:
                    shape_type = "Rectangle"
            elif 0.9 <= shape_aspect <= 1.1:
                shape_type = "Square"
            else:
                shape_type = "Rectangle"

        elif vertices == 5:
            shape_type = "Pentagon"
        elif vertices == 6:
            shape_type = "Hexagon"
        elif vertices == 7:
            shape_type = "Heptagon"
        elif vertices == 8:
            if circularity > 0.85:
                shape_type = "Octagon (Regular)"
            else:
                shape_type = "Octagon"
        elif vertices == 9:
            shape_type = "Nonagon"
        elif vertices == 10:
            shape_type = "Decagon"
        elif vertices > 10:
            if circularity > 0.80:
                if solidity < 0.75:
                    shape_type = "Semi-Circle"
                else:
                    shape_type = "Circle"
            elif circularity > 0.65:
                shape_type = "Rounded Polygon"
            else:
                shape_type = f"Polygon ({vertices} sides)"

        shapes_detected.append({
            'type': shape_type,
            'contour': contour,
            'approx': approx,
            'center': (cx, cy),
            'bbox': (x, y, w, h),
            'color': mean_color_bgr,
            'area': area,
            'vertices': vertices
        })

    return shapes_detected

def draw_dotted_rectangle(img, pt1, pt2, color, thickness=2, gap=10):
    """Draw a dotted rectangle on the image."""
    x1, y1 = pt1
    x2, y2 = pt2
    for i in range(x1, x2, gap * 2):
        cv2.line(img, (i, y1), (min(i + gap, x2), y1), color, thickness)
    for i in range(x1, x2, gap * 2):
        cv2.line(img, (i, y2), (min(i + gap, x2), y2), color, thickness)
    for i in range(y1, y2, gap * 2):
        cv2.line(img, (x1, i), (x1, min(i + gap, y2)), color, thickness)
    for i in range(y1, y2, gap * 2):
        cv2.line(img, (x2, i), (x2, min(i + gap, y2)), color, thickness)

def calculate_text_density_metrics(elements: List[Dict], img_width: int, img_height: int) -> Dict:
    """Calculate comprehensive text density metrics."""
    if not elements:
        return {
            'density_score': 0.0,
            'avg_text_size': 50.0,
            'avg_distance': 100.0,
            'text_coverage': 0.0,
            'element_count': 0,
            'spatial_distribution': 'sparse'
        }
   
    num_elements = len(elements)
    total_image_area = img_width * img_height
   
    total_text_area = sum(elem['area'] for elem in elements)
    text_coverage = total_text_area / total_image_area if total_image_area > 0 else 0
   
    avg_text_area = total_text_area / num_elements if num_elements > 0 else 0
    avg_text_size = np.sqrt(avg_text_area)
   
    distances = []
    for i in range(num_elements):
        for j in range(i + 1, num_elements):
            dist = calculate_distance(elements[i], elements[j])
            distances.append(dist)
   
    avg_distance = np.mean(distances) if distances else 100.0
    median_distance = np.median(distances) if distances else 100.0
   
    density_score = num_elements / (total_image_area / 10000)
   
    if num_elements >= 4:
        x_positions = [elem['center'][0] for elem in elements]
        y_positions = [elem['center'][1] for elem in elements]
       
        x_variance = np.var(x_positions) / (img_width ** 2) if img_width > 0 else 0
        y_variance = np.var(y_positions) / (img_height ** 2) if img_height > 0 else 0
       
        spatial_variance = (x_variance + y_variance) / 2
       
        if spatial_variance > 0.1:
            spatial_distribution = 'sparse'
        elif spatial_variance > 0.05:
            spatial_distribution = 'medium'
        else:
            spatial_distribution = 'dense'
    else:
        spatial_distribution = 'sparse'
   
    return {
        'density_score': density_score,
        'avg_text_size': avg_text_size,
        'avg_distance': avg_distance,
        'median_distance': median_distance,
        'text_coverage': text_coverage,
        'element_count': num_elements,
        'spatial_distribution': spatial_distribution,
        'total_image_area': total_image_area
    }

def calculate_adaptive_proximity_threshold(density_metrics: Dict) -> float:
    """Calculate adaptive proximity threshold based on density metrics."""
    base_threshold = 40.0
    
    density_score = density_metrics['density_score']
    text_coverage = density_metrics['text_coverage']
    avg_distance = density_metrics['avg_distance']
    
    if density_score >= 0.8:
        density_multiplier = 0.85
    elif density_score >= 0.6:
        density_multiplier = 0.95
    elif density_score >= 0.5:
        density_multiplier = 1.0
    elif density_score >= 0.4:
        density_multiplier = 1.4
    elif density_score >= 0.3:
        density_multiplier = 1.75
    else:
        density_multiplier = 2.0
    
    if text_coverage >= 0.15:
        coverage_adjustment = 0.9
    elif text_coverage >= 0.10:
        coverage_adjustment = 0.95
    elif text_coverage >= 0.05:
        coverage_adjustment = 1.0
    else:
        coverage_adjustment = 1.1
    
    if avg_distance >= 500:
        distance_adjustment = 1.1
    elif avg_distance >= 300:
        distance_adjustment = 1.05
    elif avg_distance <= 150:
        distance_adjustment = 0.95
    else:
        distance_adjustment = 1.0
    
    adaptive_threshold = base_threshold * density_multiplier * coverage_adjustment * distance_adjustment
    adaptive_threshold = max(20.0, min(100.0, adaptive_threshold))
    
    print(f"  Debug: density_mult={density_multiplier:.2f}, coverage_adj={coverage_adjustment:.2f}, distance_adj={distance_adjustment:.2f}")
    
    return adaptive_threshold

def calculate_adaptive_merge_distance(density_metrics: Dict) -> float:
    """Calculate adaptive horizontal merge distance."""
    base_distance = 15.0
    
    if density_metrics['density_score'] > 4.0:
        return base_distance * 0.7
    elif density_metrics['density_score'] > 2.0:
        return base_distance * 0.85
    elif density_metrics['density_score'] < 0.5:
        return base_distance * 1.3
    elif density_metrics['density_score'] < 1.0:
        return base_distance * 1.1
    
    return base_distance

def process_text_element(text, confidence, bbox):
    """Helper function to process individual text elements."""
    sanitized_text = str(text).encode('utf-8', errors='ignore').decode('utf-8')
   
    if isinstance(bbox, (list, tuple)) and len(bbox) >= 4:
        x_coords = [float(p[0]) for p in bbox[:4]]
        y_coords = [float(p[1]) for p in bbox[:4]]
    else:
        x_coords = [0, 100, 100, 0]
        y_coords = [0, 0, 50, 50]
   
    x_min, x_max = min(x_coords), max(x_coords)
    y_min, y_max = min(y_coords), max(y_coords)
   
    center_x = (x_min + x_max) / 2
    center_y = (y_min + y_max) / 2
    width = x_max - x_min
    height = y_max - y_min
   
    return {
        'text': sanitized_text.strip(),
        'confidence': float(confidence),
        'bbox': [[float(x_coords[i]), float(y_coords[i])] for i in range(4)],
        'center': (float(center_x), float(center_y)),
        'dimensions': (float(width), float(height)),
        'area': float(width * height),
        'x_min': float(x_min),
        'x_max': float(x_max),
        'y_min': float(y_min),
        'y_max': float(y_max),
        'engine': 'paddleocr'
    }

def are_horizontally_aligned(rect1: Dict, rect2: Dict, tolerance: float = 0.3) -> bool:
    height1 = rect1['y_max'] - rect1['y_min']
    height2 = rect2['y_max'] - rect2['y_min']
    avg_height = (height1 + height2) / 2
    vertical_distance = abs(rect1['center'][1] - rect2['center'][1])
    return vertical_distance <= (avg_height * tolerance)

def are_vertically_aligned(elem1: Dict, elem2: Dict, tolerance: float = 0.3) -> bool:
    width1 = elem1['x_max'] - elem1['x_min']
    width2 = elem2['x_max'] - elem2['x_min']
    avg_width = (width1 + width2) / 2
    horizontal_distance = abs(elem1['center'][0] - elem2['center'][0])
    return horizontal_distance <= (avg_width * tolerance)

def calculate_distance(rect1: Dict, rect2: Dict) -> float:
    x1, y1 = rect1['center']
    x2, y2 = rect2['center']
    return float(np.sqrt((x2 - x1) ** 2 + (y2 - y1) ** 2))

def calculate_proximity_score(elem1: Dict, elem2: Dict) -> float:
    distance = calculate_distance(elem1, elem2)
    alignment_bonus = 0
    if are_horizontally_aligned(elem1, elem2, tolerance=0.3):
        alignment_bonus += 20
    if are_vertically_aligned(elem1, elem2, tolerance=0.3):
        alignment_bonus += 20
    size_diff = abs(elem1['area'] - elem2['area']) / max(elem1['area'], elem2['area'])
    size_bonus = (1 - size_diff) * 10
    conf_diff = abs(elem1['confidence'] - elem2['confidence'])
    conf_bonus = (1 - conf_diff) * 5
    total_score = distance - alignment_bonus - size_bonus - conf_bonus
    return total_score

def are_nearby(elem1: Dict, elem2: Dict, threshold: float) -> bool:
    score = calculate_proximity_score(elem1, elem2)
    avg_size = (elem1['area'] + elem2['area']) / 2
    size_factor = max(1.0, np.sqrt(avg_size) / 20)
    adaptive_threshold = threshold * size_factor
    return score <= adaptive_threshold

def group_by_nearby_content(text_elements: List[Dict], proximity_threshold: float = 100, min_elements: int = 1) -> List[List[Dict]]:
    if not text_elements:
        return []
    n = len(text_elements)
    visited = [False] * n
    clusters = []
    for i in range(n):
        if visited[i]:
            continue
        cluster = []
        stack = [i]
        while stack:
            curr_idx = stack.pop()
            if visited[curr_idx]:
                continue
            visited[curr_idx] = True
            cluster.append(text_elements[curr_idx])
            for j in range(n):
                if not visited[j] and are_nearby(text_elements[curr_idx], text_elements[j], proximity_threshold):
                    stack.append(j)
        if len(cluster) >= min_elements:
            clusters.append(cluster)
        else:
            clusters.extend([[elem] for elem in cluster])
    return clusters

def are_mergeable(elem1: Dict, elem2: Dict, horizontal_merge_distance: float = 15) -> bool:
    return (are_horizontally_aligned(elem1, elem2, tolerance=0.2) and
            abs(elem2['x_min'] - elem1['x_max']) <= horizontal_merge_distance and
            abs(elem1['center'][1] - elem2['center'][1]) < 10)

def merge_two_elements(elem1: Dict, elem2: Dict) -> Dict:
    """Merge two text elements into one."""
    if elem2['x_min'] > elem1['x_max']:
        new_text = f"{elem1['text']} {elem2['text']}"
    else:
        new_text = f"{elem2['text']} {elem1['text']}"
    total_area = elem1['area'] + elem2['area']
    new_confidence = (elem1['confidence'] * elem1['area'] + elem2['confidence'] * elem2['area']) / total_area if total_area > 0 else 0
    new_xmin = min(elem1['x_min'], elem2['x_min'])
    new_xmax = max(elem1['x_max'], elem2['x_max'])
    new_ymin = min(elem1['y_min'], elem2['y_min'])
    new_ymax = max(elem1['y_max'], elem2['y_max'])
    new_bbox = [
        [float(new_xmin), float(new_ymin)],
        [float(new_xmax), float(new_ymin)],
        [float(new_xmax), float(new_ymax)],
        [float(new_xmin), float(new_ymax)]
    ]
    new_center = (float((new_xmin + new_xmax) / 2), float((new_ymin + new_ymax) / 2))
    new_dimensions = (float(new_xmax - new_xmin), float(new_ymax - new_ymin))
    new_area = float(new_dimensions[0] * new_dimensions[1])
    new_elem = elem1.copy()
    new_elem.update({
        'text': new_text,
        'confidence': float(new_confidence),
        'bbox': new_bbox,
        'center': new_center,
        'dimensions': new_dimensions,
        'area': new_area,
        'x_min': float(new_xmin),
        'x_max': float(new_xmax),
        'y_min': float(new_ymin),
        'y_max': float(new_ymax)
    })
    return new_elem


def merge_fragmented_text(text_elements: List[Dict], horizontal_merge_distance: float = 15) -> List[Dict]:
    if not text_elements:
        return []
    merged = []
    sorted_elements = sorted(text_elements, key=lambda x: (x['y_min'], x['x_min']))
    i = 0
    while i < len(sorted_elements):
        current = sorted_elements[i]
        j = i + 1
        while j < len(sorted_elements) and are_mergeable(current, sorted_elements[j], horizontal_merge_distance):
            current = merge_two_elements(current, sorted_elements[j])
            j += 1
        merged.append(current)
        i = j
    return merged

def sort_block_elements(block: List[Dict]) -> List[Dict]:
    return sorted(block, key=lambda x: (x['y_min'], x['x_min']))

def get_block_bounds(block: List[Dict]) -> Dict:
    if not block:
        return {}
    x_mins = [elem['x_min'] for elem in block]
    x_maxs = [elem['x_max'] for elem in block]
    y_mins = [elem['y_min'] for elem in block]
    y_maxs = [elem['y_max'] for elem in block]
    return {
        'x_min': float(min(x_mins)),
        'x_max': float(max(x_maxs)),
        'y_min': float(min(y_mins)),
        'y_max': float(max(y_maxs)),
        'width': float(max(x_maxs) - min(x_mins)),
        'height': float(max(y_maxs) - min(y_mins)),
        'center': (float((min(x_mins) + max(x_maxs)) / 2), float((min(y_mins) + max(y_maxs)) / 2))
    }

def sort_blocks_reading_order(blocks: List[List[Dict]]) -> List[List[Dict]]:
    if not blocks:
        return blocks
    blocks_with_bounds = []
    for block in blocks:
        bounds = get_block_bounds(block)
        blocks_with_bounds.append((block, bounds))
    sorted_blocks = sorted(blocks_with_bounds, key=lambda x: (x[1]['y_min'], x[1]['x_min']))
    return [block for block, bounds in sorted_blocks]





# ---------------- SSE Broadcasting (UPF-specific) ----------------
async def broadcast_progress(data):
    """Broadcast progress updates to Redis channel."""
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
    """
    Save UPF stage result to DB.
    - Uses sync session (safe with current SessionLocal)
    - message_type='upf_agent' now allowed in DB
    - No async with → no __aenter__ error
    """
    with SessionLocal() as db:  # ← Sync session: safe & correct
        try:
            # === 1. Get metadata ===
            metadata = db.query(ConversationMetadata).filter(
                ConversationMetadata.metadata_id == conversation_id
            ).first()
            if not metadata:
                logger.error(f"Metadata not found for conversation_id={conversation_id}")
                return

            # === 2. Next message order ===
            max_order = db.query(func.max(ConversationHistory.message_order)).filter(
                ConversationHistory.conversation_id == conversation_id
            ).scalar() or 0

            # === 3. Build message_text (only values) ===
            message_parts = [
                part for key in ['summary', 'generated_upf', 'issues']
                if (part := data.get(key))
            ]
            message_text = "\n\n".join(message_parts) or f"{stage} completed"

            # === 4. Truncate safely ===
            MAX_LEN = 60_000
            if len(message_text) > MAX_LEN:
                message_text = message_text[:MAX_LEN] + "... [truncated]"
                logger.warning(f"Truncated message_text for stage={stage}")

            # === 5. Create history entry ===
            history_entry = ConversationHistory(
                conversation_id=conversation_id,
                user_id=metadata.user_id,
                session_id=metadata.session_id,
                message_text=message_text,
                message_role="assistant",
                message_order=max_order + 1,
                message_type="upf_agent",   # ← Now allowed in DB
                upf_stage=stage,
                upf_data={
                    "thread_id": thread_id,
                    "stage": stage,
                    "is_stage_result": True,
                    "extracted_text": data.get("extracted_text"),
                    "summary": data.get("summary"),
                    "generated_upf": data.get("generated_upf"),
                    "issues": data.get("issues"),
                    "run_status": data.get("run_status"),
                },
                is_streaming=False,
            )
            db.add(history_entry)
            db.commit()
            logger.info(f"Saved UPF stage result: {stage}")

        except Exception as e:
            db.rollback()
            logger.error(f"Failed to save stage {stage}: {e}", exc_info=True)
            raise

# ---------------- Enhanced Tools (UPF-tuned) ----------------
@tool
async def upf_ocr_extract_text(image_source: str, conversation_id: str = None, thread_id: str = None) -> str:
    """Extract text from image with colored shape grouping, dashed borders, and block-wise reporting."""
    image_path = None
    is_temp_file = False
    img = None  # OpenCV image

    try:
        # === 1. Download or load image ===
        if image_source.startswith(('http://', 'https://')):
            try:
                image_path = await download_image(image_source)
                is_temp_file = True
            except Exception as e:
                logger.error(f"Failed to download image: {e}")
                await broadcast_progress(f"Download error: {str(e)}")
                return f"ERROR: Failed to download image: {str(e)}"
        else:
            image_path = image_source

        # Load with OpenCV for shape detection
        if image_source.startswith(('http://', 'https://')):
            # Already downloaded
            img = cv2.imread(image_path)
        else:
            img = cv2.imread(image_path)
        if img is None:
            return "ERROR: Failed to load image with OpenCV"

        img_width, img_height = img.shape[1], img.shape[0]

        # === 2. OCR ===
        text_elements = extract_text_paddleocr(image_path)
        if not text_elements:
            await broadcast_progress("OCR: No text extracted")
            return "No text extracted"

        # === 3. Density & Adaptive Params ===
        density_metrics = calculate_text_density_metrics(text_elements, img_width, img_height)
        adaptive_proximity = calculate_adaptive_proximity_threshold(density_metrics)
        adaptive_merge_distance = calculate_adaptive_merge_distance(density_metrics)

        # === 4. Merge fragmented text ===
        text_elements = merge_fragmented_text(text_elements, horizontal_merge_distance=adaptive_merge_distance)
        await broadcast_progress(f"OCR: After merging: {len(text_elements)} elements")

        # === 5. Group into proximity blocks ===
        blocks = group_by_nearby_content(text_elements, proximity_threshold=adaptive_proximity)
        blocks = sort_blocks_reading_order(blocks)
        await broadcast_progress(f"OCR: Grouped into {len(blocks)} proximity blocks")

        # === 6. Shape Detection ===
        shapes = detect_colored_shapes(img.copy())
        shape_data = []
        dashed_borders = []

        for idx, sh in enumerate(shapes, 1):
            x, y, w, h = sh['bbox']
            padding_1, padding_2 = 70, 45
            bx1, by1 = x - padding_1, y - padding_2
            bx2, by2 = x + w + padding_1, y + h + padding_2
            draw_dotted_rectangle(img, (bx1, by1), (bx2, by2), (255, 0, 255), 2, 10)

            shape_data.append({
                'id': f"S{idx}", 'type': sh['type'],
                'center': sh['center'], 'bbox': sh['bbox']
            })
            dashed_borders.append({
                'border_id': f"DB{idx}", 'shape_id': f"S{idx}",
                'x1': bx1, 'y1': by1, 'x2': bx2, 'y2': by2
            })

        # === 7. Map Text to Shapes & Borders ===
        text_data = []
        for idx, el in enumerate(text_elements, 1):
            cx, cy = int(el['center'][0]), int(el['center'][1])

            in_shape = "None"
            for s_idx, sh in enumerate(shapes, 1):
                if cv2.pointPolygonTest(sh['contour'], (cx, cy), False) >= 0:
                    in_shape = f"S{s_idx} ({sh['type']})"
                    break

            in_borders = [
                b['border_id'] for b in dashed_borders
                if b['x1'] <= cx <= b['x2'] and b['y1'] <= cy <= b['y2']
            ]

            text_data.append({
                'id': f"T{idx}", 'text': el['text'],
                'x': cx, 'y': cy,
                'in_shape': in_shape, 'in_borders': in_borders
            })

        # === 8. Merge & Assign Nearby Texts ===
        def merge_nearby_texts(texts, dist=50):
            if not texts:
                return []
            sorted_texts = sorted(texts, key=lambda t: (t['y'], t['x']))
            merged = []
            current = [sorted_texts[0]]
            for t in sorted_texts[1:]:
                prev = current[-1]
                if (abs(t['y'] - prev['y']) < dist and
                    abs(t['x'] - prev['x']) < dist * 3):
                    current.append(t)
                else:
                    merged_text = ' '.join([tt['text'] for tt in current])
                    avg_x = sum(tt['x'] for tt in current) // len(current)
                    avg_y = sum(tt['y'] for tt in current) // len(current)
                    merged.append({'text': merged_text, 'x': avg_x, 'y': avg_y})
                    current = [t]
            # Last group
            merged_text = ' '.join([tt['text'] for tt in current])
            avg_x = sum(tt['x'] for tt in current) // len(current)
            avg_y = sum(tt['y'] for tt in current) // len(current)
            merged.append({'text': merged_text, 'x': avg_x, 'y': avg_y})
            return merged

        texts_outside = [t for t in text_data if not t['in_borders']]
        merged_outside = merge_nearby_texts(texts_outside)

        nearby_by_border = {b['border_id']: [] for b in dashed_borders}
        for mt in merged_outside:
            best, best_d = None, float('inf')
            for b in dashed_borders:
                bc_x = (b['x1'] + b['x2']) / 2
                bc_y = (b['y1'] + b['y2']) / 2
                d = ((mt['x'] - bc_x)**2 + (mt['y'] - bc_y)**2)**0.5
                if d < best_d:
                    best_d, best = d, b
            if best:
                nearby_by_border[best['border_id']].append({
                    'text': mt['text'], 'distance': int(best_d)
                })

        # === 9. Build Final Block-Wise Report ===
        result = "BLOCK-WISE TEXT DETECTION RESULTS\n" + "="*80 + "\n\n"
        for idx, border in enumerate(dashed_borders, 1):
            shape = next((s for s in shape_data if s['id'] == border['shape_id']), None)
            shape_type = shape['type'] if shape else 'Unknown'

            inside_texts = [t for t in text_data if border['border_id'] in t['in_borders']]
            nearby_texts = nearby_by_border[border['border_id']]
            nearby_texts.sort(key=lambda x: x['distance'])

            result += f"Block {idx} [{border['border_id']}] - Shape: {shape_type}\n"
            result += "-" * 80 + "\n"

            if inside_texts:
                result += f"  Texts Inside Block ({len(inside_texts)}):\n"
                for t in inside_texts:
                    result += f"    • '{t['text']}'\n"
            else:
                result += "  Texts Inside Block (0):\n    • No text detected\n"

            if nearby_texts:
                result += f"\n  Nearby Texts ({len(nearby_texts)}):\n"
                for nt in nearby_texts:
                    result += f"    • '{nt['text']}' - {nt['distance']}px away\n"
            result += "\n"

        # Optional: Save annotated image
        annotated_path = image_path.rsplit(".", 1)[0] + "_annotated.jpg"
        cv2.imwrite(annotated_path, img)
        result += f"\n[Annotated image saved: {annotated_path}]"

        if len(result) > 6000:
            result = result[:6000] + "\n... [truncated]"
        logger.info(f"OCR FINAL OUTPUT:\n{result}")
        logger.info(f"OCR: {len(dashed_borders)} shape blocks detected")
        await broadcast_progress(f"OCR: {len(dashed_borders)} shape blocks with text mapping")
        return result

    except Exception as e:
        logger.error(f"OCR Pipeline Error: {e}", exc_info=True)
        await broadcast_progress(f"OCR Pipeline Error: {str(e)}")
        return f"ERROR: {str(e)}"

    finally:
        if is_temp_file and image_path and os.path.exists(image_path):
            try:
                os.remove(image_path)
            except:
                pass



@tool
async def upf_rag_search(query: str, k: int = 5, conversation_id: str = None, thread_id: str = None) -> str:
    """
    Search the UPF vector store for relevant context with enhanced retrieval, accuracy logging, and detailed diagnostics.
    Always attempts retrieval (no hard aborts). Returns 'No relevant documents found' if empty.
    """
    logger.info(f"Searching UPF collection for query: '{query}' with k={k}")
    logger.info(f"RAG Query Details: length={len(query)}, terms={query.split()[:10]}...")
    await broadcast_progress({
        "message": f"RAG: Searching with query '{query[:50]}...' (k={k})",
        "conversation_id": conversation_id,
        "thread_id": thread_id,
        "message_type": "upf_agent",
        "stage": "rag_search",
        "is_streaming": True
    })
    try:
        # Check Redis connection using config
        if not check_redis_connection(upf_config.REDIS_URL):
            logger.error("Redis connection failed")
            await broadcast_progress({
                "message": "RAG: Redis connection failed",
                "conversation_id": conversation_id,
                "thread_id": thread_id,
                "message_type": "upf_agent",
                "stage": "rag_search",
                "is_streaming": True
            })
            return "ERROR: Redis connection failed"
        # Initialize vector store with correct embeddings object and config
        vector_store = RedisVectorStore(
            embeddings=embeddings, # Use global embeddings object
            redis_url=upf_config.REDIS_URL, # FIX: Use config instead of hardcoded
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
        start_time = time.time()
        docs_with_scores: List[Tuple] = vector_store.similarity_search_with_score(query, k=k)
        logger.info(f"RAG Similarity Search Time: {time.time() - start_time:.2f}s")
        if not docs_with_scores:
            logger.info("No relevant documents found")
            await broadcast_progress({
                "message": "RAG: No relevant documents found",
                "conversation_id": conversation_id,
                "thread_id": thread_id,
                "message_type": "upf_agent",
                "stage": "rag_search",
                "is_streaming": True
            })
            return "No relevant documents found"
        # Deduplicate results
        unique_docs = []
        seen_content = set()
        for doc, score in docs_with_scores:
            content_hash = hash(doc.page_content[:200])
            if content_hash not in seen_content:
                seen_content.add(content_hash)
                unique_docs.append((doc, score))
        # Sort & limit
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
        # Build context
        scores = [score for _, score in unique_docs]
        context = ""
        for i, (doc, score) in enumerate(unique_docs):
            content = doc.page_content.strip()
            metadata = doc.metadata or {}
            logger.info(f"Document {i+1}: Score = {score:.4f}, Metadata: {metadata}")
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
        # Save retrieval log
        os.makedirs("rag_logs", exist_ok=True)
        rag_details_log = os.path.join("rag_logs", f"rag_retrieval_details_{int(time.time())}.log")
        try:
            with open(rag_details_log, 'w') as f:
                f.write(f"Query: {query}\n")
                f.write(f"Metrics: Avg={avg_score:.4f}, Num={len(unique_docs)}\n\n")
                for i, (doc, score) in enumerate(unique_docs):
                    metadata = doc.metadata or {}
                    f.write(f"Document {i+1} (Score: {score:.4f}, Metadata: {metadata}):\n{doc.page_content}\n\n")
            logger.info(f"Detailed retrieval log saved to: {rag_details_log}")
            await broadcast_progress({
                "message": f"RAG: Log saved to {rag_details_log}",
                "conversation_id": conversation_id,
                "thread_id": thread_id,
                "message_type": "upf_agent",
                "stage": "rag_search",
                "is_streaming": True
            })
        except Exception as e:
            logger.error(f"Failed to write retrieval log: {e}")
            await broadcast_progress({
                "message": f"RAG: Failed to write retrieval log: {str(e)}",
                "conversation_id": conversation_id,
                "thread_id": thread_id,
                "message_type": "upf_agent",
                "stage": "rag_search",
                "is_streaming": True
            })
        if len(context) > 3000:
            context = context[:3000] + "... [truncated]"
            logger.info("Context truncated to 3000 chars for token efficiency")
            await broadcast_progress({
                "message": "RAG: Context truncated to 3000 chars for token efficiency",
                "conversation_id": conversation_id,
                "thread_id": thread_id,
                "message_type": "upf_agent",
                "stage": "rag_search",
                "is_streaming": True
            })
        return context.strip()
    except Exception as e:
        logger.error(f"RAG search error: {e}")
        await broadcast_progress({
            "message": f"RAG error: {str(e)}",
            "conversation_id": conversation_id,
            "thread_id": thread_id,
            "message_type": "upf_agent",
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
            "message_type": "upf_agent",
            "stage": "write_upf",
            "is_streaming": True
        })
        return f"ERROR: {str(e)}"

@tool
async def validate_upf(code: str, version: str = None, conversation_id: str = None, thread_id: str = None) -> str:
    """Validate UPF code syntax per IEEE 1801 standards."""
    await broadcast_progress({
        "message": "Validating UPF code",
        "conversation_id": conversation_id,
        "thread_id": thread_id,
        "message_type": "upf_agent",
        "stage": "validate_upf",
        "is_streaming": True
    })
    try:
        # Check for invalid characters
        if "en-dash" in code or "–" in code:
            await broadcast_progress({
                "message": "Validation: Found invalid en-dashes",
                "conversation_id": conversation_id,
                "thread_id": thread_id,
                "message_type": "upf_agent",
                "stage": "validate_upf",
                "is_streaming": True
            })
            return "Error: Invalid characters (en-dashes) in code."
        
        # Use the passed version instead of parsing
        if version and f"upf_version {version}" not in code:
            await broadcast_progress({
                "message": f"Validation: Missing UPF version {version} declaration",
                "conversation_id": conversation_id,
                "thread_id": thread_id,
                "message_type": "upf_agent",
                "stage": "validate_upf",
                "is_streaming": True
            })
            return f"Error: Missing UPF version {version} declaration."
        
        # Additional UPF 4.0 check
        if version == "4.0" and "create_value_conversion_method" not in code:
            await broadcast_progress({
                "message": "Validation: Missing VCMs for UPF 4.0",
                "conversation_id": conversation_id,
                "thread_id": thread_id,
                "message_type": "upf_agent",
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
            "message_type": "upf_agent",
            "stage": "validate_upf",
            "is_streaming": True
        })
        return f"Validation error: {str(e)}"

tools = [upf_ocr_extract_text, upf_rag_search, write_upf_file, validate_upf]

def check_redis_connection(redis_url: str = None) -> bool:
    try:
        url = redis_url or upf_config.REDIS_URL
        client = redis.from_url(url, decode_responses=True)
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

async def search_unified_collection(query: str, k: int = 15, index_name: str = "upf") -> str:
    """Search across unified Redis knowledge domain (adapted from working reference)."""
    logger.info(f"Searching Redis knowledge domain with query: '{query}' on index: '{index_name}'")
    await broadcast_progress({
        "message": f"RAG: Searching with query '{query[:50]}...' (k={k}) on index '{index_name}'",
        "conversation_id": None,  # Will be handled by calling function
        "thread_id": None,
        "message_type": "upf_agent",
        "stage": "rag_search",
        "is_streaming": True
    })
    try:
        if not check_redis_connection(upf_config.REDIS_URL):
            await broadcast_progress({
                "message": "RAG: Redis connection failed",
                "conversation_id": None,
                "thread_id": None,
                "message_type": "upf_agent",
                "stage": "rag_search",
                "is_streaming": True
            })
            return "ERROR: Redis connection failed"
        
        vector_store = RedisVectorStore(
            embeddings=embeddings,
            redis_url=upf_config.REDIS_URL,
            index_name=index_name
        )
        
        await broadcast_progress({
            "message": "RAG: Performing primary similarity search",
            "conversation_id": None,
            "thread_id": None,
            "message_type": "upf_agent",
            "stage": "rag_search",
            "is_streaming": True
        })
        all_docs = vector_store.similarity_search(query, k=k)
        
        # Expand search if needed
        if len(all_docs) < 8:
            await broadcast_progress({
                "message": "RAG: Expanding search with broader queries as fewer than 8 documents found",
                "conversation_id": None,
                "thread_id": None,
                "message_type": "upf_agent",
                "stage": "rag_search",
                "is_streaming": True
            })
            broader_queries = [
                f"{query} command",
                f"{query} example",
                f"{query} script",
                f"{query} configuration"
            ]
            for broader_query in broader_queries:
                if len(all_docs) >= 12:
                    await broadcast_progress({
                        "message": f"RAG: Stopping expansion as {len(all_docs)} documents collected",
                        "conversation_id": None,
                        "thread_id": None,
                        "message_type": "upf_agent",
                        "stage": "rag_search",
                        "is_streaming": True
                    })
                    break
                try:
                    await broadcast_progress({
                        "message": f"RAG: Performing expanded search with query: '{broader_query}'",
                        "conversation_id": None,
                        "thread_id": None,
                        "message_type": "upf_agent",
                        "stage": "rag_search",
                        "is_streaming": True
                    })
                    additional_docs = vector_store.similarity_search(broader_query, k=2)
                    all_docs.extend(additional_docs)
                    await broadcast_progress({
                        "message": f"RAG: Added {len(additional_docs)} documents from expanded query: '{broader_query}'",
                        "conversation_id": None,
                        "thread_id": None,
                        "message_type": "upf_agent",
                        "stage": "rag_search",
                        "is_streaming": True
                    })
                except Exception as e:
                    logger.warning(f"Error during expanded search for query '{broader_query}': {e}")
                    continue
        
        # Remove duplicates
        await broadcast_progress({
            "message": "RAG: Removing duplicate documents",
            "conversation_id": None,
            "thread_id": None,
            "message_type": "upf_agent",
            "stage": "rag_search",
            "is_streaming": True
        })
        unique_docs = []
        seen_content = set()
        for doc in all_docs:
            content_hash = hash(doc.page_content[:200])
            if content_hash not in seen_content:
                seen_content.add(content_hash)
                unique_docs.append(doc)
        
        unique_docs = unique_docs[:15]
        logger.info(f"Total unique documents retrieved: {len(unique_docs)}")
        await broadcast_progress({
            "message": f"RAG: Retrieved {len(unique_docs)} unique documents",
            "conversation_id": None,
            "thread_id": None,
            "message_type": "upf_agent",
            "stage": "rag_search",
            "is_streaming": True
        })
        
        # Format context
        combined_context = ""
        for i, doc in enumerate(unique_docs):
            content = doc.page_content.strip()
            if content:
                combined_context += content + "\n\n"
        
        formatted_context = combined_context.strip()
        if len(formatted_context) > 3000:
            formatted_context = formatted_context[:3000] + "... [truncated]"
            await broadcast_progress({
                "message": "RAG: Context truncated to 3000 chars for token efficiency",
                "conversation_id": None,
                "thread_id": None,
                "message_type": "upf_agent",
                "stage": "rag_search",
                "is_streaming": True
            })
        
        return formatted_context if formatted_context else "No relevant documents found"
    except Exception as e:
        logger.error(f"RAG search error on index '{index_name}': {e}")
        await broadcast_progress({
            "message": f"RAG error on index '{index_name}': {str(e)}",
            "conversation_id": None,
            "thread_id": None,
            "message_type": "upf_agent",
            "stage": "rag_search",
            "is_streaming": True
        })
        return f"RAG ERROR: {str(e)}"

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
        logger.info(f"OCR result length: {len(ocr_result)}")
    except Exception as e:
        logger.error(f"OCR error: {e}")
        await broadcast_progress({
            "message": f"OCR error: {str(e)}",
            "conversation_id": state["conversation_id"],
            "thread_id": state["thread_id"],
            "message_type": "upf_agent",
            "stage": "extract_and_plan",
            "is_streaming": True
        })
        ocr_result = f"ERROR: {str(e)}"
    timings["ocr_extraction"] = time.time() - start_time
    progress_log.append("Node 1: OCR extraction completed")

    # === EXTRACT RAW TEXT FROM OCR BLOCKS ===
    
    raw_texts = []
    ocr_structure = ocr_result  # Keep full block report for context
    if not ocr_result.startswith("ERROR"):
        lines = [line.strip() for line in ocr_result.split('\n') if line.strip()]
        for line in lines:
            if "•" in line:
                # Extract text after bullet, remove quotes and distance
                text = line.split("•", 1)[-1].strip().strip("'\"")
                if text and "px away" not in text and not text.startswith("[") and not text.startswith("No text"):
                    raw_texts.append(text)
    extracted_text = " ".join(raw_texts)
    logger.info(f"Extracted {len(raw_texts)} raw text elements from OCR blocks")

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
    logger.info(f"Preprocessed OCR text: {extracted_text[:200]}...")
    await broadcast_progress({
        "message": f"Node 1: Preprocessed OCR text: {extracted_text[:100]}...",
        "conversation_id": state["conversation_id"],
        "thread_id": state["thread_id"],
        "message_type": "upf_agent",
        "stage": "extract_and_plan",
        "is_streaming": True
    })

    llm = UPFChatGPTLLM(model=state["model_name"])

    # === PHASE 1: INVENTORY EXTRACTION ===
    await broadcast_progress({
        "message": "Node 1: Building inventory prompt",
        "conversation_id": state["conversation_id"],
        "thread_id": state["thread_id"],
        "message_type": "upf_agent",
        "stage": "extract_and_plan",
        "is_streaming": True
    })
    inventory_prompt = f"""List every technical term, identifier, and component mentioned in this text:

{extracted_text}

Output format:
- Terms: [all unique technical terms found]
- Identifiers: [all names/labels found]
- Components: [all component references]
- Connections: [all relationship indicators]"""
    
    start_time = time.time()
    inventory_response = await llm.invoke([
        SystemMessage(content="You are an expert at identifying technical terms, identifiers, components, and connections from text. Use exact terms from the input."),
        HumanMessage(content=inventory_prompt)
    ], stream=True, conversation_id=state["conversation_id"], thread_id=state["thread_id"])
    timings["model_inventory"] = time.time() - start_time
    inventory_result = inventory_response.content.strip()
    progress_log.append("Node 1: Inventory generated")
    await broadcast_progress({
        "message": "Node 1: Inventory generated",
        "conversation_id": state["conversation_id"],
        "thread_id": state["thread_id"],
        "message_type": "upf_agent",
        "stage": "extract_and_plan",
        "is_streaming": True
    })

    # === PHASE 2: STRUCTURED PLANNING WITH OCR TOPOLOGY ===
    await broadcast_progress({
        "message": "Node 1: Building UPF structuring prompt",
        "conversation_id": state["conversation_id"],
        "thread_id": state["thread_id"],
        "message_type": "upf_agent",
        "stage": "extract_and_plan",
        "is_streaming": True
    })
    structure_prompt = f"""User prompt: {state.get('query')}

OCR BLOCK STRUCTURE (use for topology):
{ocr_result}

INVENTORY:
{inventory_result}

Organize into UPF plan using block relationships (e.g., text near a domain → retention/isolation). Map to:

1. Top-level power domain
2. Supply nets (VDD, VSS, etc.)
3. Supply ports
4. Supply sets
5. Power domain hierarchy
6. Power switches
7. Isolation constraints
8. Retention constraints
9. Level-shift constraints
10. Power-state tables
11. Supply-port attributes
12. Value Conversion Methods (VCMs)
13. Refinable macros
14. Naming patterns
15. Hierarchical paths
16. HDL consistency
17. Validation needs

Use ONLY inventory items. Infer relationships from OCR block proximity. also try to include the  ocr result in the summary here as block wise like how the ocr result reciving"""
    
    start_time = time.time()
    response = await llm.invoke(
        [
            SystemMessage(content="You are an expert at planning UPF from diagram OCR with block topology. Use exact names and infer hierarchy from spatial grouping."),
            HumanMessage(content=structure_prompt)
        ],
        stream=True,
        conversation_id=state["conversation_id"],
        thread_id=state["thread_id"]
    )
    timings["model_structure"] = time.time() - start_time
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

    await save_stage_result(
        conversation_id=state["conversation_id"],
        thread_id=state["thread_id"],
        stage="extract_and_plan",
        data={
            "content": "Extracted text and created UPF plan",
            "extracted_text": extracted_text,
            "ocr_structure": ocr_structure,
            "summary": summary,
            "run_status": "version_select"
        }
    )

    return {
        "extracted_text": extracted_text,
        "ocr_structure": ocr_structure,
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
    progress_log = state.get("progress_log", [])
    summary = state["summary"]
    version = state["selected_version"] or ""

    # Read reference code (for structure only)
    reference_code = ""
    try:
        async with aiofiles.open("/home/esa/Documents/Copilot/rag/static_rag/play_studio/reference_code.txt", mode='r') as file:
            reference_code = await file.read()
        progress_log.append("Node 2: Reference code loaded (structure only)")
    except Exception as e:
        logger.error(f"Error reading reference code: {str(e)}")
        reference_code = ""

    # === RAG SEARCH: NO CODE, ONLY STRUCTURE + SUMMARY ===
    start_time = time.time()
    try:
        collection_name = f"upf{version.split('.')[0]}" if version else "upf"
        rag_result = await search_unified_collection(
            query=f"UPF {version} standard structure: power domains, supply ports, switches, isolation, retention, level shifters, VCMs, PST. Use IEEE 1801 order. Summary: {summary}",
            k=15,
            index_name=collection_name
        )
    except Exception as e:
        logger.error(f"RAG search error: {str(e)}")
        await broadcast_progress({
            "message": f"RAG search error: {str(e)}",
            "conversation_id": state["conversation_id"],
            "thread_id": state["thread_id"],
            "message_type": "upf_agent",
            "stage": "generate_upf",
            "is_streaming": True
        })
        rag_result = f"ERROR: {str(e)}"
    timings["rag_search"] = time.time() - start_time
    található_context = rag_result if not rag_result.startswith("ERROR") else ""
    progress_log.append("Node 2: RAG search completed")

    llm = UPFChatGPTLLM(model=state["model_name"])

    await broadcast_progress({
        "message": "Node 2: Building UPF generation prompt",
        "conversation_id": state["conversation_id"],
        "thread_id": state["thread_id"],
        "message_type": "upf_agent",
        "stage": "generate_upf",
        "is_streaming": True
    })

    # === PROMPT: STRUCTURE PATTERN, NO NAMES ===
    structure_hint = ""
    if reference_code and version == "2.1":
        # Extract command order only
        commands = []
        for line in reference_code.split('\n'):
            line = line.strip()
            if line.startswith(("create_power_domain", "create_supply_port", "create_supply_net", "create_pst", "set_isolation", "set_retention", "set_level_shifter")):
                cmd = line.split()[0]
                if cmd not in commands:
                    commands.append(cmd)
        structure_hint = f"Follow command order: {' → '.join(commands)}"

    generate_prompt = f"""Generate UPF code for version {version} using exact names from summary.

UPF Structure Guidelines:
- Start with create_power_domain
- Define supply ports/nets
- Group into supply sets
- Add switches, isolation, retention, level shifters
- Include power state table (PST)
- Add VCMs if needed
- Use refinable macros
{structure_hint}

Summary (use these names only):
{summary}

RAG Context (standard patterns):
{rag_result}

Output ONLY valid UPF code. No explanations."""
    
    start_time = time.time()
    response = await llm.invoke(
        [
            SystemMessage(content="You are a UPF code generator. Use exact names from summary. Follow IEEE 1801 structure. Never copy names from reference."),
            HumanMessage(content=generate_prompt)
        ],
        stream=True,
        conversation_id=state["conversation_id"],
        thread_id=state["thread_id"]
    )
    timings["model_generate_upf"] = time.time() - start_time
    generated_upf = response.content.strip()
    progress_log.append("Node 2: UPF code generated")

    # === VALIDATION ===
    try:
        version_for_val = state["selected_version"] or version
        validation_result = await validate_upf.ainvoke({
            "code": generated_upf,
            "version": version_for_val,
            "conversation_id": state["conversation_id"],
            "thread_id": state["thread_id"]
        })
    except Exception as e:
        logger.error(f"Validation error: {e}")
        validation_result = f"ERROR: {str(e)}"
    logger.info(f"UPF Validation: {validation_result}")
    progress_log.append(f"Node 2: Validation: {validation_result}")
    await broadcast_progress({
        "message": f"Node 2: Validation: {validation_result}",
        "conversation_id": state["conversation_id"],
        "thread_id": state["thread_id"],
        "message_type": "upf_agent",
        "stage": "generate_upf",
        "is_streaming": True
    })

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
        "rag_context": rag_result,
        "generated_upf": generated_upf,
        "current_stage": "upf_generated",
        "timings": timings,
        "progress_log": progress_log
    }

async def upf_node_3_review_upf(state: UPFGenerationState, config: dict = None) -> UPFGenerationState:
    logger.info(f"Node 3: Entered with state: {state}")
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
    generated_upf = state.get("generated_upf", "")
    version = state.get("selected_version", "")
    skip_validation = state.get("skip_validation", False)

    # Check if node is being called
    logger.info(f"Node 3: skip_validation={skip_validation}, generated_upf_length={len(generated_upf)}")

    # Check if generated_upf is valid
    if not generated_upf or not isinstance(generated_upf, str) or len(generated_upf.strip()) == 0:
        logger.error("Node 3: generated_upf is empty or invalid")
        await broadcast_progress({
            "message": "Node 3: Error: No valid UPF code to review or write",
            "conversation_id": state["conversation_id"],
            "thread_id": state["thread_id"],
            "message_type": "upf_agent",
            "stage": "review_upf",
            "is_streaming": True
        })
        progress_log.append("Node 3: Error: No valid UPF code to review or write")
        return {
            "issues": "No valid UPF code provided",
            "needs_fix": False,
            "current_stage": "reviewed",
            "run_status": "error",
            "timings": timings,
            "progress_log": progress_log,
            "thread_id": state.get("thread_id", "unknown")
        }

    # Initialize issues, validation_result, and write_result
    issues = "No issues found"
    validation_result = "Skipped"
    write_result = None  # Initialize write_result to avoid UnboundLocalError

    # Perform review unless explicitly skipped
    if not skip_validation:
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
                "message_type": "upf_agent",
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
                "version": version,
                "conversation_id": state["conversation_id"],
                "thread_id": state["thread_id"]
            })
        except Exception as e:
            logger.error(f"Validation error: {e}")
            await broadcast_progress({
                "message": f"Validation error: {str(e)}",
                "conversation_id": state["conversation_id"],
                "thread_id": state["thread_id"],
                "message_type": "upf_agent",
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

    # Determine if fixes are needed (only if not skipping validation)
    needs_fix = (not skip_validation and ("no issues found" not in issues.lower() or validation_result.startswith("ERROR")))

    if not needs_fix:
        progress_log.append(f"Node 3: {'No issues found' if not skip_validation else 'Validation skipped'}; writing UPF file")
        logger.info(f"Node 3: {'No issues found' if not skip_validation else 'Validation skipped'}; proceeding to write UPF file")
        await broadcast_progress({
            "message": f"Node 3: {'No issues found' if not skip_validation else 'Validation skipped'}; writing UPF file",
            "conversation_id": state["conversation_id"],
            "thread_id": state["thread_id"],
            "message_type": "upf_agent",
            "stage": "review_upf",
            "is_streaming": True
        })

        # Write the UPF file
        try:
            # Ensure directory exists
            os.makedirs("upf_generation", exist_ok=True)
            filename = f"upf_{uuid_module.uuid4()}.upf"
            full_path = os.path.join("upf_generation", filename)
            logger.info(f"Node 3: Attempting to write UPF file to {full_path}")
            await broadcast_progress({
                "message": f"Node 3: Attempting to write UPF file to {full_path}",
                "conversation_id": state["conversation_id"],
                "thread_id": state["thread_id"],
                "message_type": "upf_agent",
                "stage": "review_upf",
                "is_streaming": True
            })
            write_result = await write_upf_file.ainvoke({
                "content": generated_upf,
                "filename": filename,
                "conversation_id": state["conversation_id"],
                "thread_id": state["thread_id"]
            })
            logger.info(f"Node 3: Write UPF file result: {write_result}")
            progress_log.append(f"Node 3: Write result: {write_result}")
            await broadcast_progress({
                "message": f"Node 3: Write result: {write_result}",
                "conversation_id": state["conversation_id"],
                "thread_id": state["thread_id"],
                "message_type": "upf_agent",
                "stage": "review_upf",
                "is_streaming": True
            })
            if write_result.startswith("ERROR"):
                logger.error(f"Node 3: Failed to write UPF file: {write_result}")
                return {
                    "issues": issues,
                    "needs_fix": False,
                    "current_stage": "reviewed",
                    "run_status": "error",
                    "timings": timings,
                    "progress_log": progress_log,
                    "thread_id": state.get("thread_id", "unknown")
                }
            # Verify file was written
            if os.path.exists(full_path):
                logger.info(f"Node 3: Confirmed file exists at {full_path}")
                await broadcast_progress({
                    "message": f"Node 3: Confirmed file written at {full_path}",
                    "conversation_id": state["conversation_id"],
                    "thread_id": state["thread_id"],
                    "message_type": "upf_agent",
                    "stage": "review_upf",
                    "is_streaming": True
                })
            else:
                logger.error(f"Node 3: File not found at {full_path} after write")
                await broadcast_progress({
                    "message": f"Node 3: Error: File not found at {full_path} after write",
                    "conversation_id": state["conversation_id"],
                    "thread_id": state["thread_id"],
                    "message_type": "upf_agent",
                    "stage": "review_upf",
                    "is_streaming": True
                })
                return {
                    "issues": issues,
                    "needs_fix": False,
                    "current_stage": "reviewed",
                    "run_status": "error",
                    "timings": timings,
                    "progress_log": progress_log,
                    "thread_id": state.get("thread_id", "unknown")
                }
        except Exception as e:
            logger.error(f"Node 3: Write UPF file exception: {str(e)}")
            await broadcast_progress({
                "message": f"Node 3: Write UPF file error: {str(e)}",
                "conversation_id": state["conversation_id"],
                "thread_id": state["thread_id"],
                "message_type": "upf_agent",
                "stage": "review_upf",
                "is_streaming": True
            })
            progress_log.append(f"Node 3: Write error: {str(e)}")
            return {
                "issues": issues,
                "needs_fix": False,
                "current_stage": "reviewed",
                "run_status": "error",
                "timings": timings,
                "progress_log": progress_log,
                "thread_id": state.get("thread_id", "unknown")
            }

    # Save consolidated result for review stage
    await save_stage_result(
        conversation_id=state["conversation_id"],
        thread_id=state["thread_id"],
        stage="review_upf",
        data={
            "content": f"UPF code reviewed ({'issues found' if needs_fix else 'no issues' if not skip_validation else 'validation skipped'})",
            "issues": issues,
            "generated_upf": generated_upf,
            "validation_result": validation_result,
            "write_result": write_result,  # Now safe to use
            "run_status": "issues_found" if needs_fix else "finished"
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
            "message": f"Issues found in UPF code: {issues[:100]}..." if not validation_result.startswith("ERROR") else f"Validation failed: {validation_result[:100]}...",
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
            "message_type": "upf_agent",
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
            "message_type": "upf_agent",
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
        filename = f"upf_{uuid_module.uuid4()}.upf"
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
            "message_type": "upf_agent",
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
    logger.info(f"Node Finish: Entered with state: {state}")
    await broadcast_progress({
        "message": "Node Finish: UPF Generation Completed",
        "conversation_id": state["conversation_id"],
        "thread_id": state["thread_id"],
        "message_type": "upf_agent",
        "stage": "finished",
        "is_streaming": True
    })
    timings = state.get("timings", {})
    progress_log = state.get("progress_log", [])
    generated_upf = state.get("generated_upf", "")

    # Fallback: Write file if generated_upf exists and hasn't been written
    if generated_upf and isinstance(generated_upf, str) and len(generated_upf.strip()) > 0:
        try:
            # Check if file was already written (e.g., in review_upf)
            if not any("Write result: Success" in log for log in progress_log):
                logger.info("Node Finish: No prior file write detected; writing UPF file")
                await broadcast_progress({
                    "message": "Node Finish: No prior file write detected; writing UPF file",
                    "conversation_id": state["conversation_id"],
                    "thread_id": state["thread_id"],
                    "message_type": "upf_agent",
                    "stage": "finished",
                    "is_streaming": True
                })
                os.makedirs("upf_generation", exist_ok=True)
                filename = f"upf_{uuid_module.uuid4()}.upf"
                full_path = os.path.join("upf_generation", filename)
                logger.info(f"Node Finish: Attempting to write UPF file to {full_path}")
                write_result = await write_upf_file.ainvoke({
                    "content": generated_upf,
                    "filename": filename,
                    "conversation_id": state["conversation_id"],
                    "thread_id": state["thread_id"]
                })
                logger.info(f"Node Finish: Write UPF file result: {write_result}")
                progress_log.append(f"Node Finish: Write result: {write_result}")
                await broadcast_progress({
                    "message": f"Node Finish: Write result: {write_result}",
                    "conversation_id": state["conversation_id"],
                    "thread_id": state["thread_id"],
                    "message_type": "upf_agent",
                    "stage": "finished",
                    "is_streaming": True
                })
                if write_result.startswith("ERROR"):
                    logger.error(f"Node Finish: Failed to write UPF file: {write_result}")
                    progress_log.append(f"Node Finish: Write error: {write_result}")
                    return {
                        "run_status": "error",
                        "current_stage": "finished",
                        "timings": timings,
                        "progress_log": progress_log
                    }
                if os.path.exists(full_path):
                    logger.info(f"Node Finish: Confirmed file exists at {full_path}")
                    await broadcast_progress({
                        "message": f"Node Finish: Confirmed file written at {full_path}",
                        "conversation_id": state["conversation_id"],
                        "thread_id": state["thread_id"],
                        "message_type": "upf_agent",
                        "stage": "finished",
                        "is_streaming": True
                    })
                else:
                    logger.error(f"Node Finish: File not found at {full_path} after write")
                    await broadcast_progress({
                        "message": f"Node Finish: Error: File not found at {full_path} after write",
                        "conversation_id": state["conversation_id"],
                        "thread_id": state["thread_id"],
                        "message_type": "upf_agent",
                        "stage": "finished",
                        "is_streaming": True
                    })
                    progress_log.append(f"Node Finish: Write error: File not found at {full_path}")
                    return {
                        "run_status": "error",
                        "current_stage": "finished",
                        "timings": timings,
                        "progress_log": progress_log
                    }
        except Exception as e:
            logger.error(f"Node Finish: Write UPF file exception: {str(e)}")
            await broadcast_progress({
                "message": f"Node Finish: Write UPF file error: {str(e)}",
                "conversation_id": state["conversation_id"],
                "thread_id": state["thread_id"],
                "message_type": "upf_agent",
                "stage": "finished",
                "is_streaming": True
            })
            progress_log.append(f"Node Finish: Write error: {str(e)}")
            return {
                "run_status": "error",
                "current_stage": "finished",
                "timings": timings,
                "progress_log": progress_log
            }

    # Save consolidated result for this stage
    await save_stage_result(
        conversation_id=state["conversation_id"],
        thread_id=state["thread_id"],
        stage="finished",
        data={
            "content": "UPF generation completed",
            "generated_upf": generated_upf,
            "run_status": "finished"
        }
    )
    return {
        "run_status": "finished",
        "current_stage": "finished",
        "timings": timings,
        "progress_log": progress_log
    }



        