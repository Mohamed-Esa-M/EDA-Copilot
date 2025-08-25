import redis
import ollama
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_community.vectorstores import Redis
from langchain_core.documents import Document
from typing import Optional, List
from backend.config.llm_config import llm_config
from backend.services.prompt_template import PromptTemplate
import logging

logger = logging.getLogger(__name__)

class RAGProcessor:
    def __init__(self):
        self.embeddings = HuggingFaceEmbeddings(
            model_name=llm_config.EMBEDDING_MODEL,
            model_kwargs={"device": llm_config.EMBEDDING_DEVICE},
            encode_kwargs={"normalize_embeddings": llm_config.EMBEDDING_NORMALIZE}
        )
        self.vector_store = self._initialize_vector_store()
        self.rag_k = getattr(llm_config, 'RAG_K', 15)
        self.broader_search_limit = getattr(llm_config, 'BROADER_SEARCH_LIMIT', 12)

    def _check_redis_connection(self):
        """Check Redis connectivity."""
        try:
            client = redis.from_url(llm_config.REDIS_URL, decode_responses=True)
            client.ping()
            return True
        except redis.ConnectionError:
            return False

    def _initialize_vector_store(self):
        """Initialize and verify Redis vector store."""
        logger.info(f"Initializing Redis vector store at {llm_config.REDIS_URL}")
        
        if not self._check_redis_connection():
            logger.error(f"Cannot connect to Redis at {llm_config.REDIS_URL}")
            logger.error("HINT: Ensure Redis server is running with RediSearch module and port 6379 is accessible.")
            return None
        
        try:
            client = redis.from_url(llm_config.REDIS_URL, decode_responses=True)
            
            try:
                indexes = client.execute_command("FT._LIST")
                logger.info(f"Available Redis indexes: {indexes}")
                
                target_index = llm_config.REDIS_INDEX_NAME
                if target_index not in indexes:
                    if "copilot_knowledge_base" in indexes:
                        logger.warning(f"Configured index '{target_index}' not found, using 'copilot_knowledge_base'")
                        target_index = "copilot_knowledge_base"
                    elif indexes:
                        logger.warning(f"Configured index '{target_index}' not found, using first available: '{indexes[0]}'")
                        target_index = indexes[0]
                    else:
                        logger.error("No Redis indexes found")
                        return None
                        
            except Exception as list_error:
                logger.warning(f"Could not list Redis indexes: {list_error}")
                target_index = llm_config.REDIS_INDEX_NAME
            
            vector_store = Redis(
                embedding=self.embeddings,
                redis_url=llm_config.REDIS_URL,
                index_name=target_index
            )
            
            try:
                index_info = client.execute_command("FT.INFO", target_index)
                doc_count = index_info[index_info.index('num_docs') + 1] if 'num_docs' in index_info else 0
                if doc_count == 0:
                    logger.warning(f"No documents found in index '{target_index}'")
                    logger.warning("HINT: Run redis_vector_store.py to populate the index.")
                    return None
                else:
                    logger.info(f"Successfully connected to Redis vector store '{target_index}' with {doc_count} documents")
            except Exception as index_error:
                logger.error(f"Index '{target_index}' not found: {index_error}")
                logger.error("HINT: Run redis_vector_store.py to create the index.")
                return None
            
            try:
                test_results = vector_store.similarity_search("test", k=1)
                if test_results:
                    logger.info(f"Sample query successful - found {len(test_results)} results")
                    preview = test_results[0].page_content[:100].replace('\n', ' ')
                    logger.info(f"Sample document preview: {preview}...")
                else:
                    logger.warning("Sample query returned no results - index may be empty")
            except Exception as query_error:
                logger.warning(f"Sample query failed: {query_error}")
                
            logger.info("Unified Redis vector store loaded successfully")
            return vector_store
            
        except Exception as e:
            logger.error(f"Failed to load Redis vector store: {e}")
            logger.error("HINT: Ensure Redis server is running with RediSearch module loaded.")
            return None

    def search_unified_collection(self, query: str) -> List[Document]:
        """Search across unified Redis knowledge domain."""
        print("Searching across unified Redis knowledge domain")
        logger.info(f"Starting search for query: '{query}'")
        logger.info(f"RAG_K setting: {self.rag_k}, Broader search limit: {self.broader_search_limit}")
        all_docs = []
        
        if not self.vector_store:
            print("WARNING: Vector store not available")
            logger.warning("Vector store not available")
            return all_docs
        
        try:
            print(f"Performing primary search with k={self.rag_k}")
            logger.info(f"Performing primary similarity search with k={self.rag_k}")
            docs = self.vector_store.similarity_search(query, k=self.rag_k)
            if docs:
                all_docs.extend(docs)
                print(f"Found {len(docs)} relevant documents")
                logger.info(f"Primary search found {len(docs)} relevant documents")
                for i, doc in enumerate(docs[:3]):
                    preview = doc.page_content[:150].replace('\n', ' ').strip()
                    print(f"   Doc {i+1} preview: {preview}...")
                    logger.info(f"Document {i+1} preview: {preview}...")
            else:
                print("Primary search returned no documents")
                logger.warning("Primary search returned no documents")
        except Exception as e:
            print(f"Error in primary search: {e}")
            logger.error(f"Error searching: {e}")
        
        print(f"Documents after primary search: {len(all_docs)}")
        
        if len(all_docs) < 8:
            print("Expanding search with broader queries")
            logger.info(f"Expanding search - current docs: {len(all_docs)}, threshold: 8")
            broader_queries = [
                f"{query} command",
                f"{query} example",
                f"{query} script",
                f"{query} configuration"
            ]
            for broader_query in broader_queries:
                if len(all_docs) >= self.broader_search_limit:
                    print(f"Reached broader search limit: {self.broader_search_limit}")
                    break
                try:
                    print(f"   Searching broader query: '{broader_query}'")
                    logger.info(f"Broader search query: '{broader_query}'")
                    additional_docs = self.vector_store.similarity_search(broader_query, k=2)
                    if additional_docs:
                        all_docs.extend(additional_docs)
                        print(f"   Added {len(additional_docs)} more documents")
                        logger.info(f"Broader query '{broader_query}' found {len(additional_docs)} documents")
                    else:
                        print(f"   No results for broader query: '{broader_query}'")
                        logger.info(f"No results for broader query: '{broader_query}'")
                except Exception as broader_error:
                    print(f"   Error in broader search for '{broader_query}': {broader_error}")
                    logger.error(f"Error in broader search for '{broader_query}': {broader_error}")
                    continue
        else:
            print("Skipping broader search - sufficient documents found")
            logger.info("Skipping broader search - sufficient documents found")
        
        print(f"Total documents before deduplication: {len(all_docs)}")
        logger.info(f"Total documents before deduplication: {len(all_docs)}")
        
        unique_docs = []
        seen_content = set()
        for i, doc in enumerate(all_docs):
            content_hash = hash(doc.page_content[:200])
            if content_hash not in seen_content:
                seen_content.add(content_hash)
                unique_docs.append(doc)
            else:
                print(f"   Duplicate document {i+1} removed")
                logger.debug(f"Duplicate document {i+1} removed")
        
        final_docs = unique_docs[:self.rag_k]
        print(f"Total unique documents retrieved: {len(unique_docs)}")
        print(f"Final documents after limit: {len(final_docs)}")
        logger.info(f"Total unique documents retrieved: {len(unique_docs)}, final count: {len(final_docs)}")
        
        if final_docs:
            print("Final document collection summary:")
            logger.info("Final document collection summary:")
            for i, doc in enumerate(final_docs):
                doc_length = len(doc.page_content)
                preview = doc.page_content[:100].replace('\n', ' ').strip()
                print(f"   Final Doc {i+1}: {doc_length} chars - {preview}...")
                logger.info(f"Final document {i+1}: {doc_length} characters")
        else:
            print("No documents in final collection")
            logger.warning("No documents in final collection")
            
        return final_docs

    def format_context(self, docs: List[Document]) -> str:
        """Format context from retrieved documents."""
        combined_context = ""
        for doc in docs:
            content = doc.page_content.strip()
            if content:
                combined_context += content + "\n\n"
        return combined_context.strip()

    async def query_unified_rag(self, query: str, rag_data: Optional[dict] = None, model_name: Optional[str] = None) -> str:
        """Query the unified RAG system and return formatted context."""
        print("RAG CONTEXT RETRIEVAL")
        print("=" * 80)
        logger.info(f"Starting RAG query for: '{query}'")
        
        if not self.vector_store:
            error_msg = "ERROR: Redis vector store is not available. Please ensure Redis is running with the correct index."
            print(f"   {error_msg}")
            logger.error(error_msg)
            return error_msg

        try:
            print("Checking Ollama connectivity...")
            logger.info("Checking Ollama server connectivity...")
            ollama.list()
            print("Ollama API server is reachable")
            logger.info("Ollama API server is reachable")
        except Exception as e:
            error_msg = f"ERROR: Failed to connect to Ollama server at http://localhost:11434: {e}"
            hint_msg = "HINT: Ensure the Ollama server is running and accessible at http://localhost:11434"
            print(f"   {error_msg}")
            print(f"   {hint_msg}")
            logger.error(f"Failed to connect to Ollama server: {e}")
            return "ERROR: Ollama server is not available. Please start the Ollama server and try again."

        print("Searching comprehensive EDA knowledge base in Redis")
        logger.info("Searching comprehensive EDA knowledge base in Redis")
        all_docs = self.search_unified_collection(query)
        
        if not all_docs:
            fallback_msg = "I don't have specific technical information about that topic in my comprehensive EDA knowledge base. Could you provide more details about what you're trying to accomplish?"
            print(f"   No relevant documents found")
            logger.warning("No documents found in RAG search")
            return fallback_msg
        
        print(f"Retrieved {len(all_docs)} documents for context building")
        logger.info(f"Retrieved {len(all_docs)} documents for context building")
        
        print("Formatting context from retrieved documents")
        logger.info("Formatting context from retrieved documents")
        context = self.format_context(all_docs)
        context_length = len(context)
        print(f"   Context length: {context_length} characters")
        logger.info(f"Context formatted - total length: {context_length} characters")
        
        if rag_data:
            temp_doc = Document(page_content=str(rag_data))
            context += "\n\nDynamic Context:\n" + temp_doc.page_content
            print(f"   Added dynamic RAG data: {len(str(rag_data))} characters")
            logger.info(f"Added dynamic RAG data to context: {len(str(rag_data))} characters")
        
        print("\n" + "=" * 80)
        logger.info(f"Successfully retrieved RAG context with {context_length} characters")
        return context


