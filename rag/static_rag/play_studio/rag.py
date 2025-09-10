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

def verify_redis_collection(index_name):
    """Verify Redis vector store collection."""
    logger.info("=" * 60)
    logger.info("Starting Redis vector store verification for index: %s", index_name)
    logger.info("=" * 60)
    
    logger.info("Checking Redis vector store at %s", REDIS_URL)
    
    if not check_redis_connection():
        logger.error("Cannot connect to Redis at %s", REDIS_URL)
        logger.info("HINT: Ensure Redis server is running with RediSearch module and port 6379 is accessible")
        print(f"ERROR: Cannot connect to Redis at {REDIS_URL}")
        print("HINT: Ensure Redis server is running with RediSearch module and port 6379 is accessible.")
        return None
    
    try:
        logger.info("Creating Redis vector store instance for index: %s", index_name)
        vector_store = RedisVectorStore(
            embeddings=embeddings,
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
            print(f"SUCCESS: Successfully connected to Redis vector store!")
            print(f"INFO: Document count: {doc_count}")
            
            if doc_count == 0:
                logger.warning("No documents found in index '%s'", index_name)
                logger.info("HINT: Run document ingestion to populate the index")
                print(f"WARNING: No documents found in index '{index_name}'")
                print("HINT: Run document ingestion to populate the index.")
                return None
            
        except Exception as e:
            logger.error("Index '%s' not found: %s", index_name, e)
            logger.info("HINT: Run document ingestion to create the index")
            print(f"ERROR: Index '{index_name}' not found: {e}")
            print("HINT: Run document ingestion to create the index.")
            return None
        
        try:
            logger.info("Performing sample similarity search with query 'test'")
            test_results = vector_store.similarity_search("test", k=1)
            logger.info("Sample query successful - found %s results", len(test_results))
            print(f"SUCCESS: Sample query successful - found {len(test_results)} results")
            if test_results:
                preview = test_results[0].page_content[:100].replace('\n', ' ')
                logger.info("Sample document preview: %s...", preview)
                print(f"INFO: Sample document preview: {preview}...")
        except Exception as e:
            logger.warning("Sample query failed: %s", e)
            print(f"WARNING: Query test failed: {e}")
        
        logger.info("Redis vector store loaded successfully for index: %s", index_name)
        print("Unified Redis vector store loaded successfully")
        return vector_store
    except Exception as e:
        logger.error("Failed to load Redis vector store: %s", e)
        logger.info("HINT: Ensure Redis server is running with RediSearch module loaded")
        print(f"ERROR: Failed to load Redis vector store: {e}")
        print("HINT: Ensure Redis server is running with RediSearch module loaded.")
        return None

def load_vector_store(index_name):
    """Load Redis vector store."""
    logger.info("Loading Redis vector store for index: %s", index_name)
    print("Loading Redis vector store")
    vector_store = verify_redis_collection(index_name)
    if not vector_store:
        logger.error("Failed to load Redis vector store")
        print("Failed to load Redis vector store")
        return None
    logger.info("Redis vector store loaded successfully")
    print("Unified Redis vector store loaded")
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
            logger.error("Model '%s' not found in available models: %s", model_name, available_models)
            print(f"ERROR: Model '{model_name}' not found. Available models: {available_models}")
            return None
        logger.info("Ollama API server is reachable and model '%s' is available", model_name)
        print("Ollama API server is reachable and model is available")
        return True
    except Exception as e:
        logger.error("Failed to connect to Ollama server: %s", e)
        logger.info("HINT: Ensure the Ollama server is running and accessible at http://localhost:11434")
        print(f"ERROR: Failed to connect to Ollama server at http://localhost:11434: {e}")
        print("HINT: Ensure the Ollama server is running and accessible at http://localhost:11434")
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
    """Create unified prompt for the RAG system."""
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
    """Search across unified Redis knowledge domain."""
    logger.info("Searching Redis knowledge domain with query: %s", query)
    print("Searching across unified Redis knowledge domain")
    all_docs = []
    
    try:
        logger.info("Performing primary similarity search with k=%s", k)
        docs = vector_store.similarity_search(query, k=k)
        if docs:
            all_docs.extend(docs)
            logger.info("Found %s relevant documents in primary search", len(docs))
            print(f"Found {len(docs)} relevant documents")
    except Exception as e:
        logger.error("Error during primary search: %s", e)
        print(f"Error searching: {e}")
    
    # Expand search if needed
    if len(all_docs) < 8:
        logger.info("Expanding search with broader queries as fewer than 8 documents found")
        print("Expanding search with broader queries")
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
    print(f"Total unique documents retrieved: {len(unique_docs)}")
    return unique_docs[:15]

def query_unified_rag(vector_store, query, model_name):
    """Query the unified RAG system using Redis vector store."""
    logger.info("Starting RAG query processing for query: %s with model: %s", query, model_name)
    try:
        if not get_llm(model_name):
            logger.error("Ollama server or model '%s' is not available", model_name)
            print("ERROR: Ollama server or model is not available. Please check and try again.")
            return "ERROR: Ollama server or model is not available. Please check and try again."
        
        logger.info("Searching knowledge base in Redis")
        print("Searching comprehensive knowledge base in Redis")
        all_docs = search_unified_collection(vector_store, query)
        
        if not all_docs:
            logger.warning("No documents found for query: %s", query)
            print("I don't have specific information about that topic in my knowledge base. Could you provide more details about what you're trying to accomplish?")
            return "I don't have specific information about that topic in my knowledge base. Could you provide more details about what you're trying to accomplish?"
        
        context = format_context_without_sources(all_docs)
        prompt = create_unified_prompt(context, query)
        logger.info("Generating response with model: %s", model_name)
        print("Generating comprehensive response")
        
        logger.info("OLLAMA COMPREHENSIVE EXPERT RESPONSE")
        print("OLLAMA COMPREHENSIVE EXPERT RESPONSE")
        logger.info("=" * 80)
        print("=" * 80)
        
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
            print("Generating enhanced response for more detail")
            enhanced_prompt = prompt + "\n\nPlease provide a more comprehensive response with detailed examples, complete code snippets, and practical implementation guidance."
            logger.debug("Enhanced prompt created: %s...", enhanced_prompt[:100])
            response = ollama.chat(
                model=model_name,
                messages=[{"role": "user", "content": enhanced_prompt}],
                think=True,
                stream=True
            )
            
            response_chunks = []
            
            logger.info("ENHANCED OLLAMA COMPREHENSIVE EXPERT RESPONSE")
            print("\nENHANCED OLLAMA COMPREHENSIVE EXPERT RESPONSE")
            logger.info("=" * 80)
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
        print(f"Technical error during comprehensive analysis: {str(e)}. Please check your query and try again.")
        return f"Technical error during comprehensive analysis: {str(e)}. Please check your query and try again."

def interactive_unified_loop(vector_store, model_name):
    """Interactive loop for querying the unified system."""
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
            print("Thank you for using the Unified Assistant")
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

def main():
    """Main function to start the Redis-based assistant."""
    logger.info("Starting Redis-based RAG assistant")
    while True:
        collection_name = input("Enter collection name: ").strip()
        logger.info("User provided collection name: %s", collection_name)
        model_name = input("Enter model name for RAG: ").strip()
        logger.info("User provided RAG model name: %s", model_name)

        if not get_llm(model_name):
            logger.warning("Invalid or unavailable Ollama model '%s', prompting user again", model_name)
            print(f"Error: Model '{model_name}' is not available. Please check available models with 'ollama list' and try again.")
            continue

        vector_store = load_vector_store(collection_name)
        if not vector_store:
            logger.error("Failed to load Redis vector store, prompting user again")
            print("Failed to load Redis vector store. Please check Redis setup or collection name and try again.")
            continue
        
        interactive_unified_loop(vector_store, model_name)
        break

if __name__ == "__main__":
    main()