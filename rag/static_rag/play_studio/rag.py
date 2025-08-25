import os
from pathlib import Path
import ollama
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_community.vectorstores import Redis
from vectore_store_db import REDIS_URL, REDIS_INDEX_NAME, check_redis_connection

embeddings = HuggingFaceEmbeddings(
    model_name="sentence-transformers/all-MiniLM-L6-v2",
    model_kwargs={"device": "cpu"}, 
    encode_kwargs={"normalize_embeddings": True}
)

def verify_redis_collection():
    """Verify Redis vector store collection."""
    print("=" * 60)
    print("REDIS VECTOR STORE VERIFICATION")
    print("=" * 60)
    
    print(f"Checking Redis vector store at {REDIS_URL}")
    
    if not check_redis_connection():
        print(f"   ERROR: Cannot connect to Redis at {REDIS_URL}")
        print("   HINT: Ensure Redis server is running with RediSearch module and port 6379 is accessible.")
        return None
    
    try:
        vector_store = Redis(
            embedding=embeddings,
            redis_url=REDIS_URL,
            index_name=REDIS_INDEX_NAME
        )
        
        # Get document count from Redis
        import redis
        client = redis.from_url(REDIS_URL, decode_responses=True)
        
        try:
            # Check if index exists
            index_info = client.execute_command("FT.INFO", REDIS_INDEX_NAME)
            doc_count = index_info[index_info.index('num_docs') + 1] if 'num_docs' in index_info else 0
            print(f"   SUCCESS: Successfully connected to Redis vector store!")
            print(f"   INFO: Document count: {doc_count}")
            
            if doc_count == 0:
                print(f"   WARNING: No documents found in index '{REDIS_INDEX_NAME}'")
                print("   HINT: Run redis_vector_store.py to populate the index.")
                return None
            
        except Exception as e:
            print(f"   ERROR: Index '{REDIS_INDEX_NAME}' not found: {e}")
            print("   HINT: Run redis_vector_store.py to create the index.")
            return None
        
        try:
            test_results = vector_store.similarity_search("test", k=1)
            print(f"   SUCCESS: Sample query successful - found {len(test_results)} results")
            if test_results:
                preview = test_results[0].page_content[:100].replace('\n', ' ')
                print(f"   INFO: Sample document preview: {preview}...")
        except Exception as e:
            print(f"   WARNING: Query test failed: {e}")
        
        print("   Unified Redis vector store loaded successfully")
        return vector_store
    except Exception as e:
        print(f"   ERROR: Failed to load Redis vector store: {e}")
        print("   HINT: Ensure Redis server is running with RediSearch module loaded.")
        return None

def load_vector_store():
    """Load Redis vector store."""
    print("Loading Redis vector store")
    vector_store = verify_redis_collection()
    if not vector_store:
        return None
    print("Unified Redis vector store loaded")
    return vector_store

def get_llm():
    """Check Ollama server connectivity."""
    try:
        ollama.list() 
        print("Ollama API server is reachable")
        return True
    except Exception as e:
        print(f"ERROR: Failed to connect to Ollama server at http://localhost:11434: {e}")
        print("HINT: Ensure the Ollama server is running and accessible at http://localhost:11434")
        return None

def format_context_without_sources(docs):
    """Format context from retrieved documents."""
    combined_context = ""
    for doc in docs:
        content = doc.page_content.strip()
        if content:
            combined_context += content + "\n\n"
    return combined_context.strip()

def create_unified_prompt(context, query):
    """Create unified prompt for the EDA expert system."""
    prompt = f"""
You are a expert copilot digital design and EDA automation expert with deep expertise in RTL-to-GDSII flows, OpenROAD, TCL scripting, HDL design, and physical design optimization.

**EXPERTISE FOCUS**:
- Complete OpenROAD RTL-to-GDS flow (synthesis → floorplan → placement → CTS → routing → signoff)
- TCL scripting for EDA tool automation and flow customization
- Synthesizable Verilog/SystemVerilog design and integration
- Physical design analysis, DRC/LVS, STA, and power/timing optimization
- Debugging and optimizing OpenROAD flows for real ASIC/FPGA projects

**RESPONSE REQUIREMENTS**:
- Always produce **complete, executable, production-ready code** (TCL/Verilog) with explicit declarations, clean formatting, and no syntax errors
- Explain **theory + practical implementation** for each stage
- Provide **detailed command syntax** and **parameter usage**
- Use **reusable procedures/functions** for maintainability
- Include **error handling**, logging, and robust scripting patterns
- Present **best practices** and **common pitfalls** for OpenROAD flows
- For HDL, include **clock/reset logic** and **fully defined FSMs**
- Support **multiple usage scenarios** with variations/examples

**RESPONSE STRUCTURE**:
1. **Concept Overview** – Short, high-level explanation of what the script or design does
2. **Technical Deep Dive** – Methodology, rationale, and step-by-step flow
3. **Complete Code** – Fully working TCL or HDL (no missing parts, no mixed syntax)
4. **Usage Example** – How to run the script or integrate into a flow

**GUIDELINES**:
- Answer **directly** without internal reasoning steps
- Maintain **clarity, conciseness, and actionability**
- Focus on **solutions that work in real OpenROAD projects**
- Use the **most up-to-date OpenROAD commands and syntax**
- Code must be **ready to run** in a clean OpenROAD environment

**Additional Guidelines**:
- Dont include any thinking process or reasoning steps in your response.
- Dont include any emojies in your response
- Make sure you have to mention yourself as an expert copilot digital design and EDA automation expert only,  when ever user ask about who you are not every time .
- You should not deviate other context instead of other topics just say iam not trained for that tasks.

TECHNICAL KNOWLEDGE BASE:
{context}

USER QUESTION:
{query}

**COMPREHENSIVE EXPERT RESPONSE**:
"""
    return prompt

def search_unified_collection(vector_store, query, k=15):
    """Search across unified Redis knowledge domain."""
    print("Searching across unified Redis knowledge domain")
    all_docs = []
    
    try:
        # Primary search
        docs = vector_store.similarity_search(query, k=k)
        if docs:
            all_docs.extend(docs)
            print(f"Found {len(docs)} relevant documents")
    except Exception as e:
        print(f"Error searching: {e}")
    
    # Expand search if needed
    if len(all_docs) < 8:
        print("Expanding search with broader queries")
        broader_queries = [
            f"{query} command",
            f"{query} example",
            f"{query} script",
            f"{query} configuration"
        ]
        for broader_query in broader_queries:
            if len(all_docs) >= 12:
                break
            try:
                additional_docs = vector_store.similarity_search(broader_query, k=2)
                all_docs.extend(additional_docs)
            except:
                continue
    
    # Remove duplicates
    unique_docs = []
    seen_content = set()
    for doc in all_docs:
        content_hash = hash(doc.page_content[:200])
        if content_hash not in seen_content:
            seen_content.add(content_hash)
            unique_docs.append(doc)
    
    print(f"Total unique documents retrieved: {len(unique_docs)}")
    return unique_docs[:15]

def query_unified_rag(vector_store, query):
    """Query the unified RAG system using Redis vector store."""
    try:
        if not get_llm():
            return "ERROR: Ollama server is not available. Please start the Ollama server and try again."
        
        print("Searching comprehensive EDA knowledge base in Redis")
        all_docs = search_unified_collection(vector_store, query)
        
        if not all_docs:
            return "I don't have specific technical information about that topic in my comprehensive EDA knowledge base. Could you provide more details about what you're trying to accomplish?"
        
        context = format_context_without_sources(all_docs)
        prompt = create_unified_prompt(context, query)
        print("Generating comprehensive response with cross-domain expertise")
        
        print("OLLAMA COMPREHENSIVE EXPERT RESPONSE")
        print("=" * 80)
        
        response = ollama.chat(
            model="gpt-oss:20b",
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
        
        print("\n" + "=" * 80)
        
        full_response = "".join(response_chunks)
        
        # Enhanced response if needed
        if len(full_response.strip()) < 50:
            print("Generating enhanced response for more detail")
            enhanced_prompt = prompt + "\n\nPlease provide a more comprehensive response with detailed examples, complete code snippets, and practical implementation guidance."
            response = ollama.chat(
                model="gpt-oss:20b",
                messages=[{"role": "user", "content": enhanced_prompt}],
                think=False,
                stream=True
            )
            
            response_chunks = []
            
            print("\nENHANCED OLLAMA COMPREHENSIVE EXPERT RESPONSE")
            print("=" * 80)
            
            for chunk in response:
                if chunk.get('message', {}).get('content'):
                    content = chunk['message']['content']
                    print(content, end="", flush=True)
                    response_chunks.append(content)
            
            print("\n" + "=" * 80)
            full_response = "".join(response_chunks)
        
        return full_response
    except Exception as e:
        return f"Technical error during comprehensive analysis: {str(e)}. Please check your query and try again."

def interactive_unified_loop(vector_store):
    """Interactive loop for querying the unified EDA system."""
    while True:
        query = input("Enter your comprehensive EDA query (type 'quit' to exit):\n")
        if not query:
            print("Please provide a specific technical query")
            continue
        if query.lower() == "quit":
            print("Thank you for using the Unified EDA Engineering Assistant")
            break
        
        try:
            response = query_unified_rag(vector_store, query)
            if response and not response.startswith("Technical error"):
                print()
        except Exception as e:
            print(f"Technical error: {str(e)}")
            print("Try rephrasing your query or check system connectivity")

def main():
    """Main function to start the Redis-based EDA assistant."""
    vector_store = load_vector_store()
    if not vector_store:
        print("Failed to load Redis vector store. Please check Redis setup and try again.")
        return
    interactive_unified_loop(vector_store)

if __name__ == "__main__":
    main()