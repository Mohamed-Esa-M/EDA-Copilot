import os
import io
import logging
import time
import uuid as uuid_module
import redis
import requests
import re  # ADD THIS IMPORT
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
from urllib.parse import urlparse, parse_qs  # ADD parse_qs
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
                "message_type": "upf_error",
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
                "message_type": "upf_error",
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
            "message_type": "upf_error",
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
                "message_type": "upf_error",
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

def extract_text_paddleocr(image_path: str) -> List[Dict]:
    """Extract text elements with bounding boxes and confidence using PaddleOCR."""
      # Use global instance like working reference
    try:
        # Use global ocr_instance instead of creating new one
        ocr = PaddleOCR(lang='en')
        result = ocr.predict(image_path)  # FIX: Use ocr() not predict()
        text_elements = []
       
        # Handle PaddleOCR result structure correctly
        if result and isinstance(result, list) and len(result) > 0:
            result_obj = result[0]
           
            # Handle OCRResult object - access as dictionary keys
            try:
                texts = result_obj[0]  # FIX: Direct access for newer PaddleOCR versions
                for line in texts:
                    if line and len(line) == 2:  # Each line has [bbox, (text, confidence)]
                        bbox, (text, confidence) = line
                        text = str(text).strip()
                        confidence = float(confidence) if confidence is not None else 1.0
                       
                        # Convert bbox to our format
                        if bbox and len(bbox) > 0:
                            # bbox is list of points: [[x1,y1], [x2,y2], [x3,y3], [x4,y4]]
                            bbox_coords = [[float(point[0]), float(point[1])] for point in bbox[0]]
                        else:
                            bbox_coords = [[0, 0], [100, 0], [100, 50], [0, 50]]
                       
                        text_elements.append(process_text_element(text, confidence, bbox_coords))
                       
            except (KeyError, TypeError, IndexError) as e:
                logger.error(f"Error accessing OCR result: {e}")
                # Fallback: Try older format
                try:
                    texts = result_obj['rec_texts']
                    scores = result_obj['rec_scores']
                    polys = result_obj['rec_polys']
                   
                    for i in range(len(texts)):
                        text = texts[i]
                        confidence = scores[i] if i < len(scores) else 1.0
                       
                        if i < len(polys):
                            poly_coords = polys[i]
                            if hasattr(poly_coords, 'tolist'):
                                poly_coords = poly_coords.tolist()
                            bbox = [[float(point[0]), float(point[1])] for point in poly_coords]
                        else:
                            bbox = [[0, 0], [100, 0], [100, 50], [0, 50]]
                       
                        text_elements.append(process_text_element(text, confidence, bbox))
                except Exception as e2:
                    logger.error(f"Fallback OCR processing also failed: {e2}")
               
        return [e for e in text_elements if e['text'] and e['confidence'] > 0.5]
    except Exception as e:
        logger.error(f"PaddleOCR error: {str(e)}")
        raise

def get_image_dimensions(image_path: str) -> Tuple[int, int]:
    """Get image dimensions from URL or local path."""
    try:
        if image_path.startswith(('http://', 'https://')):
            # Handle URL
            response = requests.get(image_path, timeout=10)
            response.raise_for_status()
            pil_image = Image.open(io.BytesIO(response.content))
            return pil_image.size # width, height
        else:
            # Handle local file
            img = cv2.imread(image_path)
            if img is None:
                raise ValueError(f"Failed to load image: {image_path}")
            return img.shape[1], img.shape[0] # width, height
    except Exception as e:
        logger.error(f"Error getting image dimensions: {e}")
        return 1000, 1000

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
    base_threshold = 36.0
   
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
    if elem2['x_min'] > elem1['x_max']:
        new_text = f"{elem1['text']}_{elem2['text']}"
    else:
        new_text = f"{elem2['text']}_{elem1['text']}"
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
    """Extract text from an image using PaddleOCR with proximity grouping and reading order sorting."""
    image_path = None  #  Initialize to avoid "referenced before assignment"
    is_temp_file = False
    
    try:
        # Handle URL or local file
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
            is_temp_file = False

        # Extract text elements
        try:
            text_elements = extract_text_paddleocr(image_path)
        except Exception as e:
            logger.error(f"OCR error: {e}")
            await broadcast_progress(f"OCR error: {str(e)}")
            return f"ERROR: {str(e)}"

        if not text_elements:
            await broadcast_progress("OCR: No text extracted")
            return "No text extracted"

        # Get image dimensions
        img_width, img_height = get_image_dimensions(image_path)

        # Calculate density metrics
        density_metrics = calculate_text_density_metrics(text_elements, img_width, img_height)

        # Calculate adaptive parameters
        adaptive_proximity = calculate_adaptive_proximity_threshold(density_metrics)
        adaptive_merge_distance = calculate_adaptive_merge_distance(density_metrics)

        # Merge fragmented text with adaptive distance
        text_elements = merge_fragmented_text(text_elements, horizontal_merge_distance=adaptive_merge_distance)
        await broadcast_progress(f"OCR: After merging: {len(text_elements)} text elements")

        # Group by nearby content with adaptive threshold
        blocks = group_by_nearby_content(text_elements, proximity_threshold=adaptive_proximity, min_elements=1)
        await broadcast_progress(f"OCR: Grouped into {len(blocks)} blocks")

        # Sort blocks in reading order
        blocks = sort_blocks_reading_order(blocks)

        # Format as structured blocks
        result = "COMPLETE TEXT IN READING ORDER:\n" + "=" * 80 + "\n"
        for i, block in enumerate(blocks, 1):
            result += f"\nBlock {i}:\n" + "-" * 20 + "\n"
            sorted_block = sort_block_elements(block)
            for j, element in enumerate(sorted_block, 1):
                result += f"  {j}. {element['text']} (conf: {element['confidence']:.2f})\n"

        if len(result) > 5000:
            result = result[:5000] + "... [truncated]"

        logger.info(f"Extracted structured text with {len(blocks)} blocks")
        await broadcast_progress(f"OCR: Structured text with {len(blocks)} blocks")
        return result

    finally:
        #  Clean up temp file safely
        if is_temp_file and image_path and os.path.exists(image_path):
            try:
                os.remove(image_path)
                logger.info(f"Cleaned up temporary file: {image_path}")
            except Exception as e:
                logger.warning(f"Failed to clean up temp file {image_path}: {e}")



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
                "message_type": "upf_error",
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
                "message_type": "upf_error",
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
                "message_type": "upf_error",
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
                "message_type": "upf_error",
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
                "message_type": "upf_error",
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
            "message_type": "upf_error",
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
 
    # NEW: Phase 1 - Inventory Extraction (added to match Code 2's logic)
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
    
    # NEW: Phase 2 - Structured Planning (updated to use inventory like Code 2)
    await broadcast_progress({
        "message": "Node 1: Building UPF structuring prompt",
        "conversation_id": state["conversation_id"],
        "thread_id": state["thread_id"],
        "message_type": "upf_agent",
        "stage": "extract_and_plan",
        "is_streaming": True
    })
    structure_prompt = f""" User prompt: {state.get('query')} Using this inventory: {inventory_result}
And original text: {extracted_text}

Organize the inventory items into a UPF implementation plan by mapping to these UPF requirements in order:

1. Top-level power domain - identify from inventory - 
2. Supply nets - map relevant net identifiers - usually mapping to nets (VDD, VCC, VSS, etc)
3. Supply ports - map relevant port/interface identifiers - usually represent supply ports (VDD, VCC, VSS, etc)
3. Supply sets - group related supply terms - identify sets of supplies (usually XXX_VDD_1, XXX_VSS_2)
4. Power domain hierarchy - show relationships from connections 
5. Power switches - identify switch components
6. Isolation constraints - map isolation-related items
7. Retention / state-behavior constraints - identify retention elements
8. Level-shift / level-change constraints - map level shift components
9. Power-state tables and transitions - identify state-related terms
10. Supply-port attributes - map port/interface terms
11. Value Conversion Methods (VCMs) - map conversion-related terms
12. Refinable macros for IP reuse - identify reusable macros
13. Source / sink filters, name prefixes/suffixes - identify naming patterns
14. No vendor-specific extensions - note any vendor terms to avoid
15. Correct syntax & hierarchical paths - establish path structure
16. Consistency with the HDL netlist - map to logic elements
17. Validation / linting - identify validation requirements

Use ONLY elements from the inventory - do not add items not found in the original text."""
    
    start_time = time.time()
    response = await llm.invoke(
        [
            SystemMessage(content="You are an expert at planning UPF generation steps from inventory and text per IEEE 1801. Use exact names and structures, mapping only inventory items."),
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
    version = state["selected_version"] or ""

    # Read the reference code file
    reference_code = ""
    try:
        async with aiofiles.open("/home/esa/Documents/Copilot/rag/static_rag/play_studio/reference_code.txt", mode='r') as file:
            reference_code = await file.read()
        progress_log.append("Node 2: Successfully read reference code file")
        await broadcast_progress({
            "message": "Node 2: Successfully read reference code file",
            "conversation_id": state["conversation_id"],
            "thread_id": state["thread_id"],
            "message_type": "upf_agent",
            "stage": "generate_upf",
            "is_streaming": True
        })
    except Exception as e:
        logger.error(f"Error reading reference code file: {str(e)}")
        await broadcast_progress({
            "message": f"Error reading reference code file: {str(e)}",
            "conversation_id": state["conversation_id"],
            "thread_id": state["thread_id"],
            "message_type": "upf_error",
            "stage": "generate_upf",
            "is_streaming": True
        })
        reference_code = f"ERROR: Could not read reference code file - {str(e)}"
    
    start_time = time.time()
    try:
        collection_name = f"upf{version.split('.')[0]}" if version else "upf"
        rag_result = await search_unified_collection(
            query=f"""UPF {version} Reference Code:
{reference_code}
Attached code is only for reference to follow the structure and command usage; do not copy any names from it. Use it as a pattern, but you are not limited to this file. For versions other than 2.1, rely primarily on RAG results.
Summary: {summary}""",
            k=15,
            index_name=collection_name
        )
    except Exception as e:
        logger.error(f"RAG search error: {str(e)}")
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
    generate_prompt = f"""Generate UPF code for version {version} based on this summary and RAG context. Use exact names from the summary. Follow the mandatory items in order and emulate standard UPF structure. Use the reference code only for structure and command usage, not names, especially for version 2.1. For other versions, prioritize RAG results.
Reference Code:
{reference_code}
Attached code is only for reference to follow the structure and command usage; do not copy any names from it. Use it as a pattern, but you are not limited to this file. For versions other than 2.1, rely primarily on RAG results. Don't dirctly pick up values from the reference code; required power states & values should come from the user else leave it empty. 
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
            "version": state["selected_version"],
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
            "message_type": "upf_error",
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
                    "message_type": "upf_error",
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
                "message_type": "upf_error",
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
                        "message_type": "upf_error",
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
                "message_type": "upf_error",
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



        