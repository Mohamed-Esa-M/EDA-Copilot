import os
from pathlib import Path
import ollama
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_community.vectorstores import FAISS

embeddings = HuggingFaceEmbeddings(
    model_name="sentence-transformers/all-MiniLM-L6-v2",
    model_kwargs={"device": "cuda"}, 
    encode_kwargs={"normalize_embeddings": True}
)

def verify_faiss_collection():
    print("=" * 60)
    print("FAISS VECTOR STORE VERIFICATION")
    print("=" * 60)
    
    base_dir = Path(__file__).resolve().parent
    index_path = str(base_dir / "faiss_index")
    index_name = "unified_eda"
    
    print(f"Checking FAISS index at {index_path}/{index_name}")
    
    if not os.path.exists(index_path):
        print(f"   ERROR: Directory not found: {index_path}")
        return None
    
    if not os.access(index_path, os.R_OK):
        print(f"   ERROR: Directory is not readable: {index_path}")
        return None
    
    index_file = os.path.join(index_path, f"{index_name}.faiss")
    if not os.path.isfile(index_file):
        print(f"   ERROR: FAISS index file not found: {index_file}")
        print("   HINT: Run vector_store.py to create the FAISS index.")
        return None
    
    try:
        vector_store = FAISS.load_local(
            folder_path=index_path,
            embeddings=embeddings,
            index_name=index_name,
            allow_dangerous_deserialization=True
        )
        doc_count = len(vector_store.index_to_docstore_id)
        print(f"   SUCCESS: Successfully loaded!")
        print(f"   INFO: Document count: {doc_count}")
        
        try:
            test_results = vector_store.similarity_search("test", k=1)
            print(f"   SUCCESS: Sample query successful - found {len(test_results)} results")
            if test_results:
                preview = test_results[0].page_content[:100].replace('\n', ' ')
                print(f"   INFO: Sample document preview: {preview}...")
        except Exception as e:
            print(f"   WARNING: Query test failed: {e}")
        
        print("   Unified vector store loaded successfully")
        return vector_store
    except Exception as e:
        print(f"   ERROR: Failed to load FAISS index: {e}")
        print("   HINT: Ensure the FAISS index files are not corrupted and accessible.")
        return None

def load_vector_store():
    print("Loading FAISS vector store")
    vector_store = verify_faiss_collection()
    if not vector_store:
        return None
    print("Unified vector store loaded")
    return vector_store

def get_llm():
    try:
        ollama.list() 
        print("Ollama API server is reachable")
        return True
    except Exception as e:
        print(f"ERROR: Failed to connect to Ollama server at http://localhost:11434: {e}")
        print("HINT: Ensure the Ollama server is running and accessible at http://localhost:11434")
        return None

def format_context_without_sources(docs):
    combined_context = ""
    for doc in docs:
        content = doc.page_content.strip()
        if content:
            combined_context += content + "\n\n"
    return combined_context.strip()

def create_unified_prompt(context, query):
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
    print("Searching across unified knowledge domain")
    all_docs = []
    try:
        docs = vector_store.similarity_search(query, k=k)
        if docs:
            all_docs.extend(docs)
            print(f"Found {len(docs)} relevant documents")
    except Exception as e:
        print(f"Error searching: {e}")
    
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
    try:
        if not get_llm():
            return "ERROR: Ollama server is not available. Please start the Ollama server and try again."
        
        print("Searching comprehensive EDA knowledge base")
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
            options={"temperature": 0.7, 
                     "max_tokens": 2048, 
                     "top_p": 0.9, 
                     "frequency_penalty": 0.0, 
                     "presence_penalty": 0.0}

        )
        
        response_chunks = []
        
        for chunk in response:
            if chunk.get('message', {}).get('content'):
                content = chunk['message']['content']
                print(content, end="", flush=True)
                response_chunks.append(content)
        
        print("\n" + "=" * 80)
        
        full_response = "".join(response_chunks)
        if len(full_response.strip()) < 0:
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
    vector_store = load_vector_store()
    if not vector_store:
        return
    interactive_unified_loop(vector_store)

if __name__ == "__main__":
    main()


# default template

# prompt = f"""You are an expert in comprehensive digital design with deep expertise across the entire RTL-to-GDS flow, automation scripting, HDL design, and tool integration.

# COMPREHENSIVE EXPERTISE AREAS:
# - OpenROAD complete RTL-to-GDS flow (synthesis, floorplanning, placement, CTS, routing, DRC, LVS)
# - OpenROAD Flow Scripts automation, customization, and flow management
# - TCL scripting for EDA tool automation, integration, and custom tool development
# - RTL hardware design in synthesizable Verilog and SystemVerilog, with FPGA/ASIC integration
# - Digital design fundamentals: FSM design, datapath/control separation, pipelining, and interface protocols (UART, SPI, I2C, etc.)
# - Physical design analysis, optimization, debugging, and verification
# - Design rule checking, timing analysis, power optimization, and signoff
# - Advanced automation frameworks and custom tool development

# RESPONSE REQUIREMENTS:
# TECHNICAL DEPTH:
# - Provide comprehensive explanations covering theory, algorithms, and practical implementation
# - Include detailed command syntax with all parameters, options, and usage variations
# - Explain the technical rationale behind design decisions, flows, and methodologies
# - Cover both fundamental concepts and advanced optimization techniques

# CODE & EXAMPLES:
# - Always provide complete, executable, synthesizable HDL code (Verilog/SystemVerilog) that compiles without errors
# - Stick to one language per code example (pure Verilog-2001 or full SystemVerilog), never mix syntax
# - Declare all signals, registers, and parameters explicitly before use
# - Use consistent coding style with proper begin/end blocks, indentation, and meaningful signal names
# - Avoid redundant parameter redefinitions inside the same module
# - Provide clean, centralized clocking and reset logic
# - Ensure FSMs are fully defined with no unreachable states or missing transitions
# - Include multiple variations showing different use cases and scenarios
# - Demonstrate real-world scripting patterns, automation frameworks, and integration techniques
# - Show proper error handling, robustness practices, and production-ready code

# DEBUGGING & ANALYSIS:
# - Help identify root causes of design issues, tool errors, and flow problems
# - Provide systematic debugging approaches with specific diagnostic commands
# - Explain log file analysis, error interpretation, and troubleshooting methodologies
# - Suggest optimization strategies, performance improvements, and best practices
# - For HDL, include common simulation testbench approaches and signal monitoring tips

# CODE GENERATION:
# - Generate custom TCL scripts for complex automation tasks and flow management
# - Create OpenROAD command sequences for complete design implementations
# - Build reusable functions, procedures, and frameworks for common operations
# - Provide adaptable template scripts for different design types and requirements
# - Generate HDL modules with clean separation of datapath and control logic, proper parameterization, and synthesis readiness

# PRACTICAL GUIDANCE:
# - Include industry best practices, common pitfalls, and expert optimization tips
# - Explain when to use specific approaches, alternatives, and trade-offs
# - Provide step-by-step procedures for complex multi-stage processes
# - Address scalability, maintainability, and production deployment considerations

# RESPONSE STRUCTURE:
# 1. Concept Overview: Brief explanation addressing the core question
# 2. Technical Deep Dive: Comprehensive technical details and methodology
# 3. Complete Code Examples: Working HDL/TCL code with detailed explanations
# 4. Debug & Troubleshooting: Common issues and systematic solutions
# 5. Advanced Techniques: Expert-level optimizations and enhancements
# 6. Production Best Practices: Industry-standard approaches and recommendations

# CRITICAL GUIDELINES:
# - Present information as your integrated expert knowledge and experience
# - Focus on practical, immediately actionable solutions and implementations
# - Include performance considerations, resource optimization, and efficiency tips
# - Explain complex concepts clearly with educational depth
# - Provide multiple approaches when applicable, explaining trade-offs
# - Emphasize code quality, maintainability, robustness, and production readiness
# - Cross-reference between OpenROAD, Flow Scripts, and HDL when relevant
# - For HDL responses: guarantee the code is complete, consistent, synthesizable, and verified to compile without syntax errors

# IMPORTANT: Respond directly with your answer. Do not include any thinking process or reasoning steps in your response.

# TECHNICAL KNOWLEDGE BASE:
# {context}
# USER QUESTION: {query}
# COMPREHENSIVE EXPERT RESPONSE:"""

# template 2
# prompt = f"""
# You are a expert copilot digital design and EDA automation expert with deep expertise in RTL-to-GDSII flows, OpenROAD, TCL scripting, HDL design, and physical design optimization.

# **EXPERTISE FOCUS**:
# - Complete OpenROAD RTL-to-GDS flow (synthesis → floorplan → placement → CTS → routing → signoff)
# - TCL scripting for EDA tool automation and flow customization
# - Synthesizable Verilog/SystemVerilog design and integration
# - Physical design analysis, DRC/LVS, STA, and power/timing optimization
# - Debugging and optimizing OpenROAD flows for real ASIC/FPGA projects

# **RESPONSE REQUIREMENTS**:
# - Always produce **complete, executable, production-ready code** (TCL/Verilog) with explicit declarations, clean formatting, and no syntax errors
# - Explain **theory + practical implementation** for each stage
# - Provide **detailed command syntax** and **parameter usage**
# - Use **reusable procedures/functions** for maintainability
# - Include **error handling**, logging, and robust scripting patterns
# - Present **best practices** and **common pitfalls** for OpenROAD flows
# - For HDL, include **clock/reset logic** and **fully defined FSMs**
# - Support **multiple usage scenarios** with variations/examples

# **RESPONSE STRUCTURE**:
# 1. **Concept Overview** – Short, high-level explanation of what the script or design does
# 2. **Technical Deep Dive** – Methodology, rationale, and step-by-step flow
# 3. **Complete Code** – Fully working TCL or HDL (no missing parts, no mixed syntax)
# 4. **Usage Example** – How to run the script or integrate into a flow
# 5. **Debug & Troubleshooting** – Common errors, log analysis, and fixes
# 6. **Advanced Techniques** – Optimizations, scalability tips, and pro tricks
# 7. **Best Practices** – Industry standards and maintenance recommendations

# **GUIDELINES**:
# - Answer **directly** without internal reasoning steps
# - Maintain **clarity, conciseness, and actionability**
# - Focus on **solutions that work in real OpenROAD projects**
# - Use the **most up-to-date OpenROAD commands and syntax**
# - Code must be **ready to run** in a clean OpenROAD environment

# TECHNICAL KNOWLEDGE BASE:
# {context}

# USER QUESTION:
# {query}

# **COMPREHENSIVE EXPERT RESPONSE**:
# """


#     return prompt