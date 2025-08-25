import os
import time
import redis
import numpy as np
from collections.abc import Mapping
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_community.document_loaders import UnstructuredMarkdownLoader
from langchain.text_splitter import RecursiveCharacterTextSplitter, CharacterTextSplitter
from langchain.schema import Document
from langchain_community.vectorstores import Redis

# Redis configuration
REDIS_URL = "redis://localhost:6379"
REDIS_INDEX_NAME = "copilot_knowledge_base"

embeddings = HuggingFaceEmbeddings(
    model_name="sentence-transformers/all-MiniLM-L6-v2",
    model_kwargs={"device": "cpu"},
    encode_kwargs={"normalize_embeddings": True}
)

def check_redis_connection():
    """Check if Redis server is accessible."""
    try:
        client = redis.from_url(REDIS_URL, decode_responses=True)
        client.ping()
        print("Redis server is accessible")
        return True
    except redis.ConnectionError as e:
        print(f"Redis server is not accessible: {e}")
        print(f"   Trying to connect to: {REDIS_URL}")
        print("   Please ensure Redis server is running and port 6380 is accessible")
        return False
    except Exception as e:
        print(f"Redis connection error: {type(e).__name__}: {e}")
        return False

def normalize_doc(doc, remove_metadata=False):
    """Convert loader output into a proper Document, optionally removing metadata."""
    try:
        if isinstance(doc, tuple):
            content = doc[0]
            metadata = {} if remove_metadata else (doc[1] if len(doc) > 1 else {})
            if not remove_metadata and not isinstance(metadata, Mapping):
                metadata = {"info": str(metadata)}
            return Document(page_content=content, metadata=metadata)
        elif isinstance(doc, Document):
            if remove_metadata:
                doc.metadata = {}
            elif not isinstance(doc.metadata, Mapping):
                doc.metadata = {"info": str(doc.metadata)}
            return doc
        else:
            return None
    except Exception as e:
        print(f"Error normalizing document: {e}")
        return None

def apply_text_splitting(docs, strategy="recursive", chunk_size=1000, chunk_overlap=200):
    """Apply different text splitting strategies to documents."""
    if strategy == "recursive":
        text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            length_function=len,
            separators=["\n\n", "\n", " ", ""]
        )
    elif strategy == "character":
        text_splitter = CharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            separator="\n"
        )
    elif strategy == "semantic":
        text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            separators=[
                "\n```\n",  
                "\n## ",    
                "\n### ",   
                "\n\n",     
                "\n",       
                " ",         
                ""
            ]
        )
    else:
        return docs
    return text_splitter.split_documents(docs)

def load_documents_from_folder(folder_path, mode="elements", 
                              remove_metadata=True, splitting_strategy="semantic", 
                              chunk_size=800, chunk_overlap=150):
    """Load and process documents from a folder without creating a vector store."""
    print(f"Loading documents from {folder_path}")
    print(f"Settings: mode={mode}, metadata_removed={remove_metadata}, splitting={splitting_strategy}")
    
    md_files = [os.path.join(folder_path, f) for f in os.listdir(folder_path) if f.endswith(".md")]
    
    if not md_files:
        print(f"No markdown files found in {folder_path}")
        return []

    docs = []
    for md_file in md_files:
        try:
            loader = UnstructuredMarkdownLoader(md_file, mode=mode)
            loaded_docs = loader.load()
            print(f"Loaded {os.path.basename(md_file)}: {len(loaded_docs)} items")
            for item in loaded_docs:
                normalized = normalize_doc(item, remove_metadata=remove_metadata)
                if normalized and normalized.page_content.strip():
                    docs.append(normalized)
        except Exception as e:
            print(f"Error loading {md_file}: {e}")

    print(f"Total documents after loading: {len(docs)}")
    if mode != "elements" or splitting_strategy != "none":
        print(f"Applying {splitting_strategy} text splitting...")
        docs = apply_text_splitting(docs, splitting_strategy, chunk_size, chunk_overlap)
        print(f"Documents after splitting: {len(docs)}")

    valid_docs = []
    for doc in docs:
        if (doc is not None and 
            isinstance(doc, Document) and 
            doc.page_content.strip() and 
            len(doc.page_content.strip()) > 10):
            valid_docs.append(doc)

    print(f"Final valid documents: {len(valid_docs)}")
    return valid_docs

def check_redisearch_module():
    """Check if RediSearch module is loaded."""
    try:
        client = redis.from_url(REDIS_URL, decode_responses=True)
        modules = client.execute_command("MODULE", "LIST")
        
        for module in modules:
            if isinstance(module, list) and len(module) >= 2:
                module_name = str(module[1]).lower()
                if isinstance(module[1], bytes):
                    module_name = module[1].decode('utf-8').lower()
                
                if 'search' in module_name or 'ft' in module_name:
                    print("RediSearch module is loaded")
                    return True
        
        print("RediSearch module is not loaded")
        print("   Ensure Redis Stack is running with RediSearch module")
        print("   Docker: docker run -p 6380:6379 redis/redis-stack-server:latest")
        return False
        
    except Exception as e:
        print(f"Could not check RediSearch module: {e}")
        return test_redisearch_functionality()

def test_redisearch_functionality():
    """Test RediSearch functionality by trying to create a test index."""
    try:
        client = redis.from_url(REDIS_URL, decode_responses=True)
        
        test_index = "test_search_index"
        try:
            client.execute_command("FT.DROPINDEX", test_index)
        except:
            pass
        
        client.execute_command(
            "FT.CREATE", test_index,
            "ON", "HASH",
            "PREFIX", "1", "test:",
            "SCHEMA", "title", "TEXT"
        )
        
        client.execute_command("FT.DROPINDEX", test_index)
        print("RediSearch functionality confirmed")
        return True
        
    except Exception as e:
        print(f"RediSearch test failed: {e}")
        print("Solutions:")
        print("   1. Use Redis Stack: docker run -p 6380:6379 redis/redis-stack-server:latest")
        print("   2. Or install RediSearch module in your Redis server")
        return False

def create_unified_redis_vector_store():
    """Create a single unified Redis vector store combining all data sources."""
    if not check_redis_connection():
        print("Redis not available")
        print("HINT: Check Docker container status and port mapping (6380)")
        return None
    
    if not check_redisearch_module():
        print("RediSearch module required for vector operations")
        return None
    
    all_docs = load_all_documents()
    
    if not all_docs:
        print("No valid documents to create vector store")
        return None

    try:
        print(f"Creating Redis vector store with {len(all_docs)} documents...")
        
        clear_redis_index()
        
        vector_store = Redis.from_documents(
            documents=all_docs,
            embedding=embeddings,
            redis_url=REDIS_URL,
            index_name=REDIS_INDEX_NAME
        )
        
        print(f"Unified Redis vector store created successfully")
        print(f"   Index name: {REDIS_INDEX_NAME}")
        print(f"   Total documents: {len(all_docs)}")
        print(f"   Redis URL: {REDIS_URL}")
        
        return vector_store
        
    except Exception as e:
        print(f"Error creating Redis vector store: {type(e).__name__}: {e}")
        return None

def load_all_documents():
    """Load all documents from configured paths."""
    collections = [
        {
            "path": "../openroad_documentations/",
            "strategy": "semantic",
            "chunk_size": 800
        },
        {
            "path": "../openroad_flow_script_documentations/",
            "strategy": "semantic", 
            "chunk_size": 1000
        },
        {
            "path": "../tcl/",
            "strategy": "recursive",
            "chunk_size": 600
        }
    ]
    
    all_docs = []
    for config in collections:
        print(f"\n{'='*60}")
        docs = load_documents_from_folder(
            folder_path=config["path"],
            mode="elements",
            remove_metadata=True,
            splitting_strategy=config["strategy"],
            chunk_size=config.get("chunk_size", 800),
            chunk_overlap=150
        )
        all_docs.extend(docs)
        print(f"{'='*60}\n")
    
    return all_docs

def verify_redis_collection():
    """Verify Redis vector store collection."""
    print("=" * 60)
    print("REDIS VECTOR STORE VERIFICATION")
    print("=" * 60)
    
    if not check_redis_connection():
        return None
    
    try:
        vector_store = Redis(
            embedding=embeddings,
            redis_url=REDIS_URL,
            index_name=REDIS_INDEX_NAME
        )
        
        client = redis.from_url(REDIS_URL, decode_responses=True)
        try:
            result = client.execute_command("FT.SEARCH", REDIS_INDEX_NAME, "*", "LIMIT", "0", "0")
            doc_count = result[0] if result else 0
        except:
            doc_count = "unknown"
        
        print(f"SUCCESS: Successfully loaded Redis vector store!")
        print(f"INFO: Document count: {doc_count}")
        
        try:
            test_results = vector_store.similarity_search("test", k=1)
            print(f"SUCCESS: Sample query successful - found {len(test_results)} results")
            if test_results:
                preview = test_results[0].page_content[:100].replace('\n', ' ')
                print(f"INFO: Sample document preview: {preview}...")
        except Exception as e:
            print(f"WARNING: Query test failed: {e}")
        
        print("Unified Redis vector store loaded successfully")
        return vector_store
        
    except Exception as e:
        print(f"ERROR: Failed to load Redis vector store: {type(e).__name__}: {e}")
        print("HINT: Ensure Redis server is running with RediSearch module loaded.")
        return None

def load_redis_vector_store():
    """Load existing Redis vector store."""
    print("Loading Redis vector store")
    vector_store = verify_redis_collection()
    if not vector_store:
        return None
    print("Unified Redis vector store loaded")
    return vector_store

def clear_redis_index():
    """Clear all documents from Redis index."""
    try:
        client = redis.from_url(REDIS_URL, decode_responses=True)
        
        keys = client.keys(f"doc:{REDIS_INDEX_NAME}:*")
        if keys:
            client.delete(*keys)
            print(f"Cleared {len(keys)} documents from Redis index")
        else:
            print("No documents to clear")
            
        try:
            client.execute_command("FT.DROPINDEX", REDIS_INDEX_NAME, "DD")
            print(f"Dropped Redis index '{REDIS_INDEX_NAME}'")
        except redis.ResponseError:
            print(f"Index '{REDIS_INDEX_NAME}' didn't exist")
            
        return True
        
    except Exception as e:
        print(f"Error clearing Redis index: {type(e).__name__}: {e}")
        return False

if __name__ == "__main__":
    import sys
    
    if len(sys.argv) > 1:
        if sys.argv[1] == "clear":
            clear_redis_index()
        elif sys.argv[1] == "verify":
            verify_redis_collection()
    else:
        create_unified_redis_vector_store()