# import os
# import time
# import redis
# import numpy as np
# from collections.abc import Mapping
# from langchain_huggingface import HuggingFaceEmbeddings
# from langchain_community.document_loaders import UnstructuredMarkdownLoader
# from langchain.text_splitter import RecursiveCharacterTextSplitter, CharacterTextSplitter
# from langchain.schema import Document
# from langchain_community.vectorstores import Redis

# # Redis configuration
# REDIS_URL = "redis://localhost:6379"
# REDIS_INDEX_NAME = "copilot_knowledge_base"

# embeddings = HuggingFaceEmbeddings(
#     model_name="sentence-transformers/all-MiniLM-L6-v2",
#     model_kwargs={"device": "cpu"},
#     encode_kwargs={"normalize_embeddings": True}
# )

# def check_redis_connection():
#     """Check if Redis server is accessible."""
#     try:
#         client = redis.from_url(REDIS_URL, decode_responses=True)
#         client.ping()
#         print("Redis server is accessible")
#         return True
#     except redis.ConnectionError as e:
#         print(f"Redis server is not accessible: {e}")
#         print(f"   Trying to connect to: {REDIS_URL}")
#         print("   Please ensure Redis server is running and port 6380 is accessible")
#         return False
#     except Exception as e:
#         print(f"Redis connection error: {type(e).__name__}: {e}")
#         return False

# def normalize_doc(doc, remove_metadata=False):
#     """Convert loader output into a proper Document, optionally removing metadata."""
#     try:
#         if isinstance(doc, tuple):
#             content = doc[0]
#             metadata = {} if remove_metadata else (doc[1] if len(doc) > 1 else {})
#             if not remove_metadata and not isinstance(metadata, Mapping):
#                 metadata = {"info": str(metadata)}
#             return Document(page_content=content, metadata=metadata)
#         elif isinstance(doc, Document):
#             if remove_metadata:
#                 doc.metadata = {}
#             elif not isinstance(doc.metadata, Mapping):
#                 doc.metadata = {"info": str(doc.metadata)}
#             return doc
#         else:
#             return None
#     except Exception as e:
#         print(f"Error normalizing document: {e}")
#         return None

# def apply_text_splitting(docs, strategy="recursive", chunk_size=1000, chunk_overlap=200):
#     """Apply different text splitting strategies to documents."""
#     if strategy == "recursive":
#         text_splitter = RecursiveCharacterTextSplitter(
#             chunk_size=chunk_size,
#             chunk_overlap=chunk_overlap,
#             length_function=len,
#             separators=["\n\n", "\n", " ", ""]
#         )
#     elif strategy == "character":
#         text_splitter = CharacterTextSplitter(
#             chunk_size=chunk_size,
#             chunk_overlap=chunk_overlap,
#             separator="\n"
#         )
#     elif strategy == "semantic":
#         text_splitter = RecursiveCharacterTextSplitter(
#             chunk_size=chunk_size,
#             chunk_overlap=chunk_overlap,
#             separators=[
#                 "\n```\n",  
#                 "\n## ",    
#                 "\n### ",   
#                 "\n\n",     
#                 "\n",       
#                 " ",         
#                 ""
#             ]
#         )
#     else:
#         return docs
#     return text_splitter.split_documents(docs)

# def load_documents_from_folder(folder_path, mode="elements", 
#                               remove_metadata=True, splitting_strategy="semantic", 
#                               chunk_size=800, chunk_overlap=150):
#     """Load and process documents from a folder without creating a vector store."""
#     print(f"Loading documents from {folder_path}")
#     print(f"Settings: mode={mode}, metadata_removed={remove_metadata}, splitting={splitting_strategy}")
    
#     md_files = [os.path.join(folder_path, f) for f in os.listdir(folder_path) if f.endswith(".md")]
    
#     if not md_files:
#         print(f"No markdown files found in {folder_path}")
#         return []

#     docs = []
#     for md_file in md_files:
#         try:
#             loader = UnstructuredMarkdownLoader(md_file, mode=mode)
#             loaded_docs = loader.load()
#             print(f"Loaded {os.path.basename(md_file)}: {len(loaded_docs)} items")
#             for item in loaded_docs:
#                 normalized = normalize_doc(item, remove_metadata=remove_metadata)
#                 if normalized and normalized.page_content.strip():
#                     docs.append(normalized)
#         except Exception as e:
#             print(f"Error loading {md_file}: {e}")

#     print(f"Total documents after loading: {len(docs)}")
#     if mode != "elements" or splitting_strategy != "none":
#         print(f"Applying {splitting_strategy} text splitting...")
#         docs = apply_text_splitting(docs, splitting_strategy, chunk_size, chunk_overlap)
#         print(f"Documents after splitting: {len(docs)}")

#     valid_docs = []
#     for doc in docs:
#         if (doc is not None and 
#             isinstance(doc, Document) and 
#             doc.page_content.strip() and 
#             len(doc.page_content.strip()) > 10):
#             valid_docs.append(doc)

#     print(f"Final valid documents: {len(valid_docs)}")
#     return valid_docs

# def check_redisearch_module():
#     """Check if RediSearch module is loaded."""
#     try:
#         client = redis.from_url(REDIS_URL, decode_responses=True)
#         modules = client.execute_command("MODULE", "LIST")
        
#         for module in modules:
#             if isinstance(module, list) and len(module) >= 2:
#                 module_name = str(module[1]).lower()
#                 if isinstance(module[1], bytes):
#                     module_name = module[1].decode('utf-8').lower()
                
#                 if 'search' in module_name or 'ft' in module_name:
#                     print("RediSearch module is loaded")
#                     return True
        
#         print("RediSearch module is not loaded")
#         print("   Ensure Redis Stack is running with RediSearch module")
#         print("   Docker: docker run -p 6380:6379 redis/redis-stack-server:latest")
#         return False
        
#     except Exception as e:
#         print(f"Could not check RediSearch module: {e}")
#         return test_redisearch_functionality()

# def test_redisearch_functionality():
#     """Test RediSearch functionality by trying to create a test index."""
#     try:
#         client = redis.from_url(REDIS_URL, decode_responses=True)
        
#         test_index = "test_search_index"
#         try:
#             client.execute_command("FT.DROPINDEX", test_index)
#         except:
#             pass
        
#         client.execute_command(
#             "FT.CREATE", test_index,
#             "ON", "HASH",
#             "PREFIX", "1", "test:",
#             "SCHEMA", "title", "TEXT"
#         )
        
#         client.execute_command("FT.DROPINDEX", test_index)
#         print("RediSearch functionality confirmed")
#         return True
        
#     except Exception as e:
#         print(f"RediSearch test failed: {e}")
#         print("Solutions:")
#         print("   1. Use Redis Stack: docker run -p 6380:6379 redis/redis-stack-server:latest")
#         print("   2. Or install RediSearch module in your Redis server")
#         return False

# def create_unified_redis_vector_store():
#     """Create a single unified Redis vector store combining all data sources."""
#     if not check_redis_connection():
#         print("Redis not available")
#         print("HINT: Check Docker container status and port mapping (6380)")
#         return None
    
#     if not check_redisearch_module():
#         print("RediSearch module required for vector operations")
#         return None
    
#     all_docs = load_all_documents()
    
#     if not all_docs:
#         print("No valid documents to create vector store")
#         return None

#     try:
#         print(f"Creating Redis vector store with {len(all_docs)} documents...")
        
#         clear_redis_index()
        
#         vector_store = Redis.from_documents(
#             documents=all_docs,
#             embedding=embeddings,
#             redis_url=REDIS_URL,
#             index_name=REDIS_INDEX_NAME
#         )
        
#         print(f"Unified Redis vector store created successfully")
#         print(f"   Index name: {REDIS_INDEX_NAME}")
#         print(f"   Total documents: {len(all_docs)}")
#         print(f"   Redis URL: {REDIS_URL}")
        
#         return vector_store
        
#     except Exception as e:
#         print(f"Error creating Redis vector store: {type(e).__name__}: {e}")
#         return None

# def load_all_documents():
#     """Load all documents from configured paths."""
#     collections = [
#         {
#             "path": "../openroad_documentations/",
#             "strategy": "semantic",
#             "chunk_size": 800
#         },
#         {
#             "path": "../openroad_flow_script_documentations/",
#             "strategy": "semantic", 
#             "chunk_size": 1000
#         },
#         {
#             "path": "../tcl/",
#             "strategy": "recursive",
#             "chunk_size": 600
#         }
#     ]
    
#     all_docs = []
#     for config in collections:
#         print(f"\n{'='*60}")
#         docs = load_documents_from_folder(
#             folder_path=config["path"],
#             mode="elements",
#             remove_metadata=True,
#             splitting_strategy=config["strategy"],
#             chunk_size=config.get("chunk_size", 800),
#             chunk_overlap=150
#         )
#         all_docs.extend(docs)
#         print(f"{'='*60}\n")
    
#     return all_docs

# def verify_redis_collection():
#     """Verify Redis vector store collection."""
#     print("=" * 60)
#     print("REDIS VECTOR STORE VERIFICATION")
#     print("=" * 60)
    
#     if not check_redis_connection():
#         return None
    
#     try:
#         vector_store = Redis(
#             embedding=embeddings,
#             redis_url=REDIS_URL,
#             index_name=REDIS_INDEX_NAME
#         )
        
#         client = redis.from_url(REDIS_URL, decode_responses=True)
#         try:
#             result = client.execute_command("FT.SEARCH", REDIS_INDEX_NAME, "*", "LIMIT", "0", "0")
#             doc_count = result[0] if result else 0
#         except:
#             doc_count = "unknown"
        
#         print(f"SUCCESS: Successfully loaded Redis vector store!")
#         print(f"INFO: Document count: {doc_count}")
        
#         try:
#             test_results = vector_store.similarity_search("test", k=1)
#             print(f"SUCCESS: Sample query successful - found {len(test_results)} results")
#             if test_results:
#                 preview = test_results[0].page_content[:100].replace('\n', ' ')
#                 print(f"INFO: Sample document preview: {preview}...")
#         except Exception as e:
#             print(f"WARNING: Query test failed: {e}")
        
#         print("Unified Redis vector store loaded successfully")
#         return vector_store
        
#     except Exception as e:
#         print(f"ERROR: Failed to load Redis vector store: {type(e).__name__}: {e}")
#         print("HINT: Ensure Redis server is running with RediSearch module loaded.")
#         return None

# def load_redis_vector_store():
#     """Load existing Redis vector store."""
#     print("Loading Redis vector store")
#     vector_store = verify_redis_collection()
#     if not vector_store:
#         return None
#     print("Unified Redis vector store loaded")
#     return vector_store

# def clear_redis_index():
#     """Clear all documents from Redis index."""
#     try:
#         client = redis.from_url(REDIS_URL, decode_responses=True)
        
#         keys = client.keys(f"doc:{REDIS_INDEX_NAME}:*")
#         if keys:
#             client.delete(*keys)
#             print(f"Cleared {len(keys)} documents from Redis index")
#         else:
#             print("No documents to clear")
            
#         try:
#             client.execute_command("FT.DROPINDEX", REDIS_INDEX_NAME, "DD")
#             print(f"Dropped Redis index '{REDIS_INDEX_NAME}'")
#         except redis.ResponseError:
#             print(f"Index '{REDIS_INDEX_NAME}' didn't exist")
            
#         return True
        
#     except Exception as e:
#         print(f"Error clearing Redis index: {type(e).__name__}: {e}")
#         return False

# if __name__ == "__main__":
#     import sys
    
#     if len(sys.argv) > 1:
#         if sys.argv[1] == "clear":
#             clear_redis_index()
#         elif sys.argv[1] == "verify":
#             verify_redis_collection()
#     else:
#         create_unified_redis_vector_store()



import os
from pathlib import Path
import redis
import ollama
import logging
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_redis import RedisVectorStore
from langchain_community.document_loaders import DirectoryLoader, TextLoader, PyPDFLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('rag_assistant.log')
    ]
)
logger = logging.getLogger(__name__)

# Define Redis configuration
REDIS_URL = "redis://localhost:6379"
REDIS_INDEX_NAME = "default_index"  # Default, will be overridden by user input

# Initialize embeddings
logger.info("Initializing HuggingFace embeddings with model sentence-transformers/all-mpnet-base-v2")
embeddings = HuggingFaceEmbeddings(
    model_name="sentence-transformers/all-mpnet-base-v2",
    model_kwargs={"device": "cpu"},
    encode_kwargs={"normalize_embeddings": True}
)
logger.info("Embeddings initialized successfully")

def check_redis_connection():
    """Check if Redis server is accessible."""
    logger.info("Checking Redis connection at %s", REDIS_URL)
    try:
        client = redis.from_url(REDIS_URL, decode_responses=True)
        client.ping()
        logger.info("Redis connection successful")
        return True
    except redis.ConnectionError as e:
        logger.error("Failed to connect to Redis at %s: %s", REDIS_URL, e)
        return False

def drop_redis_index(index_name):
    """Drop Redis index using FT.DROPINDEX command."""
    logger.info("Attempting to drop Redis index '%s'", index_name)
    try:
        client = redis.from_url(REDIS_URL, decode_responses=True)
        client.execute_command("FT.DROPINDEX", index_name)
        logger.info("Successfully dropped index '%s'", index_name)
    except redis.RedisError as e:
        if "Unknown index name" in str(e):
            logger.info("No existing index '%s' to drop", index_name)
        else:
            logger.error("Error dropping index '%s': %s", index_name, e)

def verify_redis_collection(index_name):
    """Verify Redis vector store collection."""
    logger.info("=" * 60)
    logger.info("Starting Redis vector store verification for index: %s", index_name)
    logger.info("=" * 60)
    
    logger.info("Checking Redis vector store at %s", REDIS_URL)
    
    if not check_redis_connection():
        logger.error("Cannot connect to Redis at %s", REDIS_URL)
        logger.info("HINT: Ensure Redis server is running with RediSearch module and port 6379 is accessible")
        return None
    
    try:
        logger.info("Creating Redis vector store instance for index: %s", index_name)
        vector_store = RedisVectorStore(
            embeddings=embeddings,  # FIXED: __init__ method uses 'embeddings' (plural)
            redis_url=REDIS_URL,
            index_name=index_name
        )
        logger.info("Redis vector store instance created successfully")
        
        # Get document count from Redis
        client = redis.from_url(REDIS_URL, decode_responses=True)
        
        try:
            logger.info("Checking if index %s exists", index_name)
            index_info = client.execute_command("FT.INFO", index_name)
            doc_count = index_info[index_info.index('num_docs') + 1] if 'num_docs' in index_info else 0
            logger.info("Successfully connected to Redis vector store. Document count: %s", doc_count)
            
            if doc_count == 0:
                logger.warning("No documents found in index '%s'", index_name)
                logger.info("HINT: Run the ingestion process to populate the index")
                return None
            
        except Exception as e:
            logger.error("Index '%s' not found: %s", index_name, e)
            logger.info("HINT: Run the ingestion process to create the index")
            return None
        
        try:
            logger.info("Performing sample similarity search with query 'test'")
            test_results = vector_store.similarity_search("test", k=1)
            logger.info("Sample query successful - found %s results", len(test_results))
            if test_results:
                preview = test_results[0].page_content[:100].replace('\n', ' ')
                logger.info("Sample document preview: %s...", preview)
        except Exception as e:
            logger.warning("Sample query failed: %s", e)
        
        logger.info("Redis vector store loaded successfully for index: %s", index_name)
        return vector_store
    except Exception as e:
        logger.error("Failed to load Redis vector store: %s", e)
        logger.info("HINT: Ensure Redis server is running with RediSearch module loaded")
        return None

def load_vector_store(index_name):
    """Load Redis vector store."""
    logger.info("Loading Redis vector store for index: %s", index_name)
    vector_store = verify_redis_collection(index_name)
    if not vector_store:
        logger.error("Failed to load Redis vector store")
        return None
    logger.info("Redis vector store loaded successfully")
    return vector_store

def get_llm(model_name):
    """Check Ollama server connectivity and model availability."""
    logger.info("Checking Ollama server connectivity at http://localhost:11434")
    try:
        response = ollama.list()
        logger.debug("Ollama API response: %s", response)
        available_models = [model['model'] for model in response.get('models', [])]
        logger.info("Available Ollama models: %s", available_models)
        if model_name not in available_models:
            logger.error("Model '%s' not found in available models", model_name)
            return None
        logger.info("Ollama API server is reachable and model '%s' is available", model_name)
        return True
    except Exception as e:
        logger.error("Failed to connect to Ollama server: %s", e)
        logger.info("HINT: Ensure the Ollama server is running and accessible at http://localhost:11434")
        return None

def format_context_without_sources(docs):
    """Format context from retrieved documents."""
    logger.info("Formatting context from %s retrieved documents", len(docs))
    combined_context = ""
    for i, doc in enumerate(docs):
        content = doc.page_content.strip()
        if content:
            logger.debug("Adding content from document %s (length: %s)", i+1, len(content))
            combined_context += content + "\n\n"
    formatted_context = combined_context.strip()
    logger.info("Context formatting complete. Total length: %s characters", len(formatted_context))
    return formatted_context

def create_unified_prompt(context, query):
    """Create prompt for the RAG system."""
    logger.info("Creating unified prompt with context length: %s and query: %s", len(context), query)
    prompt = f"""
Relevant information:
{context}

Question:
{query}

Answer:
"""
    logger.debug("Prompt created: %s...", prompt[:100])
    return prompt

def search_unified_collection(vector_store, query, k=15):
    """Search across Redis knowledge domain."""
    logger.info("Searching Redis knowledge domain with query: %s", query)
    all_docs = []
    
    try:
        logger.info("Performing primary similarity search with k=%s", k)
        docs = vector_store.similarity_search(query, k=k)
        if docs:
            all_docs.extend(docs)
            logger.info("Found %s relevant documents in primary search", len(docs))
    except Exception as e:
        logger.error("Error during primary search: %s", e)
    
    # Expand search if needed
    if len(all_docs) < 8:
        logger.info("Expanding search with broader queries as fewer than 8 documents found")
        broader_queries = [
            f"{query} command",
            f"{query} example",
            f"{query} script",
            f"{query} configuration"
        ]
        for broader_query in broader_queries:
            if len(all_docs) >= 12:
                logger.info("Stopping expansion as %s documents collected", len(all_docs))
                break
            try:
                logger.info("Performing expanded search with query: %s", broader_query)
                additional_docs = vector_store.similarity_search(broader_query, k=2)
                all_docs.extend(additional_docs)
                logger.info("Added %s documents from expanded query: %s", len(additional_docs), broader_query)
            except Exception as e:
                logger.warning("Error during expanded search for query '%s': %s", broader_query, e)
                continue
    
    # Remove duplicates
    logger.info("Removing duplicate documents")
    unique_docs = []
    seen_content = set()
    for doc in all_docs:
        content_hash = hash(doc.page_content[:200])
        if content_hash not in seen_content:
            seen_content.add(content_hash)
            unique_docs.append(doc)
            logger.debug("Kept document with content preview: %s...", doc.page_content[:50])
    
    logger.info("Total unique documents retrieved: %s", len(unique_docs))
    return unique_docs[:15]

def query_unified_rag(vector_store, query, model_name):
    """Query the RAG system using Redis vector store."""
    logger.info("Starting RAG query processing for query: %s with model: %s", query, model_name)
    try:
        if not get_llm(model_name):
            logger.error("Ollama server or model '%s' is not available", model_name)
            return f"ERROR: Ollama server or model '{model_name}' is not available. Please start the Ollama server and ensure the model is available."
        
        logger.info("Searching knowledge base in Redis")
        all_docs = search_unified_collection(vector_store, query)
        
        if not all_docs:
            logger.warning("No documents found for query: %s", query)
            return "I don't have specific information about that topic in my knowledge base. Could you provide more details about what you're trying to accomplish?"
        
        context = format_context_without_sources(all_docs)
        prompt = create_unified_prompt(context, query)
        logger.info("Generating response with model: %s", model_name)
        
        logger.info("OLLAMA RESPONSE")
        logger.info("=" * 80)
        
        response = ollama.chat(
            model=model_name,
            messages=[{"role": "user", "content": prompt}],
            think=False,
            stream=True,
            options={
                "temperature": 0.7,
                "max_tokens": 2048,
                "top_p": 0.9,
                "frequency_penalty": 0.0,
                "presence_penalty": 0.0
            }
        )
        
        response_chunks = []
        
        for chunk in response:
            if chunk.get('message', {}).get('content'):
                content = chunk['message']['content']
                print(content, end="", flush=True)
                response_chunks.append(content)
                logger.debug("Received response chunk: %s...", content[:50])
        
        print("\n" + "=" * 80)
        logger.info("=" * 80)
        
        full_response = "".join(response_chunks)
        logger.info("Response generation complete. Response length: %s characters", len(full_response))
        
        # Enhanced response if needed
        if len(full_response.strip()) < 50:
            logger.info("Generating enhanced response as initial response is too short")
            enhanced_prompt = prompt + "\n\nPlease provide a more comprehensive response with detailed examples and practical implementation guidance."
            logger.debug("Enhanced prompt created: %s...", enhanced_prompt[:100])
            response = ollama.chat(
                model=model_name,
                messages=[{"role": "user", "content": enhanced_prompt}],
                think=False,
                stream=True
            )
            
            response_chunks = []
            
            logger.info("\nENHANCED OLLAMA RESPONSE")
            logger.info("=" * 80)
            print("\nENHANCED OLLAMA RESPONSE")
            print("=" * 80)
            
            for chunk in response:
                if chunk.get('message', {}).get('content'):
                    content = chunk['message']['content']
                    print(content, end="", flush=True)
                    response_chunks.append(content)
                    logger.debug("Received enhanced response chunk: %s...", content[:50])
            
            print("\n" + "=" * 80)
            logger.info("=" * 80)
            full_response = "".join(response_chunks)
            logger.info("Enhanced response generation complete. Response length: %s characters", len(full_response))
        
        return full_response
    except Exception as e:
        logger.error("Technical error during RAG analysis: %s", str(e))
        return f"Technical error during analysis: {str(e)}. Please check your query and try again."

def interactive_unified_loop(vector_store, model_name):
    """Interactive loop for querying the RAG system."""
    logger.info("Starting interactive RAG query loop with model: %s", model_name)
    while True:
        query = input("Enter your query (type 'quit' to exit):\n")
        logger.info("Received user query: %s", query)
        if not query:
            logger.warning("Empty query provided")
            print("Please provide a specific query")
            continue
        if query.lower() == "quit":
            logger.info("Exiting interactive loop")
            print("Thank you for using the Unified RAG Assistant")
            break
        
        try:
            response = query_unified_rag(vector_store, query, model_name)
            if response and not response.startswith("Technical error"):
                print()
                logger.info("Query processed successfully")
        except Exception as e:
            logger.error("Technical error during query processing: %s", str(e))
            print(f"Technical error: {str(e)}")
            print("Try rephrasing your query or check system connectivity")

def validate_directory(dir_path):
    """Validate directory path and provide detailed feedback."""
    logger.info("Validating directory path: %s", dir_path)
    if not os.path.exists(dir_path):
        logger.error("Directory does not exist: %s", dir_path)
        print(f"Error: Directory '{dir_path}' does not exist")
        return False
    if not os.path.isdir(dir_path):
        logger.error("Path is not a directory: %s", dir_path)
        print(f"Error: Path '{dir_path}' is not a directory")
        return False
    if not os.access(dir_path, os.R_OK):
        logger.error("Directory is not readable: %s", dir_path)
        print(f"Error: Directory '{dir_path}' is not readable (check permissions)")
        return False
    logger.info("Directory path validated successfully: %s", dir_path)
    return True

def ingest_documents(parser_type, dir_path, collection_name):
    """Ingest documents into Redis vector store based on parser type."""
    logger.info("Starting document ingestion: parser_type=%s, dir_path=%s, collection_name=%s", 
                parser_type, dir_path, collection_name)
    parser_type = parser_type.lower()
    if parser_type not in ['md', 'pdf', 'txt']:
        logger.error("Invalid parser type '%s'. Supported: md, pdf, txt", parser_type)
        print("Invalid parser type. Supported: md, pdf, txt")
        return False

    if not validate_directory(dir_path):
        return False

    if parser_type == 'pdf':
        loader_cls = PyPDFLoader
        logger.info("Using PyPDFLoader for PDF files")
    else:
        loader_cls = TextLoader
        logger.info("Using TextLoader for %s files", parser_type)

    glob_pattern = f"**/*.{parser_type}"
    logger.info("Loading files with glob pattern: %s", glob_pattern)

    loader = DirectoryLoader(dir_path, glob=glob_pattern, loader_cls=loader_cls)
    
    try:
        logger.info("Loading documents from directory: %s", dir_path)
        docs = loader.load()
        logger.info("Loaded %s documents", len(docs))
        for i, doc in enumerate(docs):
            logger.debug("Document %s: %s", i+1, doc.metadata.get('source', 'Unknown'))
    except Exception as e:
        logger.error("Error loading documents: %s", e)
        print(f"Error loading documents: {e}")
        return False

    if not docs:
        logger.warning("No documents found in directory: %s", dir_path)
        print("No documents found in the directory")
        return False

    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=200,
        length_function=len,
    )
    logger.info("Splitting documents into chunks with chunk_size=1000, chunk_overlap=200")
    splits = text_splitter.split_documents(docs)
    logger.info("Created %s document chunks", len(splits))

    # Drop existing index if it exists
    drop_redis_index(collection_name)

    # Create new index with documents - FIXED: Changed 'embeddings' to 'embedding'
    try:
        logger.info("Creating new Redis index '%s' with %s document chunks", collection_name, len(splits))
        RedisVectorStore.from_documents(
            documents=splits,
            embedding=embeddings,  # FIXED: Changed from 'embeddings' to 'embedding'
            redis_url=REDIS_URL,
            index_name=collection_name,
        )
        logger.info("Successfully ingested %s chunks into index '%s'", len(splits), collection_name)
        print(f"Successfully ingested {len(splits)} chunks into index '{collection_name}'")
        return True
    except Exception as e:
        logger.error("Error ingesting documents: %s", e)
        print(f"Error ingesting documents: {e}")
        return False

def main():
    """Main function to start the Redis-based RAG assistant."""
    logger.info("Starting Redis-based RAG assistant")
    while True:
        parser_type = input("Enter type of parser (md, pdf, txt): ").strip()
        logger.info("User provided parser type: %s", parser_type)
        dir_path = input("Enter directory path to get all the files from the path: ").strip()
        logger.info("User provided directory path: %s", dir_path)
        collection_name = input("Enter collection name to store in the redis: ").strip()
        logger.info("User provided collection name: %s", collection_name)
        model_name = input("Enter model name for RAG (e.g., llama2:7b): ").strip()
        logger.info("User provided RAG model name: %s", model_name)

        if not get_llm(model_name):
            logger.warning("Invalid or unavailable Ollama model '%s', prompting user again", model_name)
            print(f"Error: Model '{model_name}' is not available. Please check available models with 'ollama list' and try again.")
            continue

        if ingest_documents(parser_type, dir_path, collection_name):
            break
        logger.warning("Ingestion failed, prompting user for inputs again")
        print("Ingestion failed. Please provide valid inputs and try again.")

    global REDIS_INDEX_NAME
    REDIS_INDEX_NAME = collection_name
    logger.info("Set REDIS_INDEX_NAME to: %s", REDIS_INDEX_NAME)

    vector_store = load_vector_store(collection_name)
    if not vector_store:
        logger.error("Failed to load Redis vector store")
        print("Failed to load Redis vector store. Please check Redis setup and try again.")
        return
    interactive_unified_loop(vector_store, model_name)

if __name__ == "__main__":
    main()