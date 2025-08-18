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
        self.rag_k = llm_config.RAG_K
        self.broader_search_limit = llm_config.BROADER_SEARCH_LIMIT

    def _initialize_vector_store(self):
        """Initialize and verify Redis vector store at startup."""
        logger.info(f"Initializing Redis vector store at {llm_config.REDIS_URL}")
        
        try:
            client = redis.from_url(llm_config.REDIS_URL, decode_responses=True)
            client.ping()  # Basic connection check
            logger.info("Redis connection successful")
        except redis.ConnectionError as e:
            logger.error(f"Cannot connect to Redis at {llm_config.REDIS_URL}: {e}")
            return None
        
        # First, let's check what indexes exist
        try:
            indexes = client.execute_command("FT._LIST")
            logger.info(f"Available Redis indexes: {indexes}")
            
            # Check if our configured index exists, if not, try to find an alternative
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
        
        try:
            vector_store = Redis(
                embedding=self.embeddings,
                redis_url=llm_config.REDIS_URL,
                index_name=target_index
            )
            
            # Try to verify index and document count
            try:
                index_info = client.execute_command("FT.INFO", target_index)
                doc_count = index_info[index_info.index('num_docs') + 1] if 'num_docs' in index_info else 0
                if doc_count == 0:
                    logger.warning(f"No documents found in index '{target_index}'")
                else:
                    logger.info(f"Successfully connected to Redis vector store '{target_index}' with {doc_count} documents")
            except Exception as index_error:
                logger.warning(f"Could not get index info for '{target_index}': {index_error}")
            
            # Test query
            try:
                test_results = vector_store.similarity_search("test", k=1)
                if test_results:
                    logger.info(f"Sample query successful - found {len(test_results)} results")
                else:
                    logger.warning("Sample query returned no results - index may be empty")
            except Exception as query_error:
                logger.warning(f"Sample query failed: {query_error}")
                
            return vector_store
        except Exception as e:
            logger.error(f"Failed to load Redis vector store: {e}")
            return None

    def search_unified_collection(self, query: str) -> List[Document]:
        """Search across unified Redis knowledge domain."""
        logger.info(f"Searching across unified Redis knowledge domain for query: {query}")
        all_docs = []
        
        if not self.vector_store:
            logger.warning("Vector store not available")
            return all_docs
        
        try:
            # Primary search
            docs = self.vector_store.similarity_search(query, k=self.rag_k)
            if docs:
                all_docs.extend(docs)
                logger.info(f"Found {len(docs)} relevant documents")
        except Exception as e:
            logger.error(f"Error during primary search: {e}")
        
        # Expand search if needed
        if len(all_docs) < 8:
            logger.info("Expanding search with broader queries")
            broader_queries = [
                f"{query} command",
                f"{query} example",
                f"{query} script",
                f"{query} configuration"
            ]
            for broader_query in broader_queries:
                if len(all_docs) >= self.broader_search_limit:
                    break
                try:
                    additional_docs = self.vector_store.similarity_search(broader_query, k=2)
                    all_docs.extend(additional_docs)
                except Exception as e:
                    logger.warning(f"Error in broader search for {broader_query}: {e}")
                    continue
        
        # Remove duplicates
        unique_docs = []
        seen_content = set()
        for doc in all_docs:
            content_hash = hash(doc.page_content[:200])
            if content_hash not in seen_content:
                seen_content.add(content_hash)
                unique_docs.append(doc)
        
        logger.info(f"Total unique documents retrieved: {len(unique_docs)}")
        return unique_docs[:self.rag_k]

    def format_context(self, docs: List[Document]) -> str:
        """Format context from retrieved documents."""
        combined_context = ""
        for doc in docs:
            content = doc.page_content.strip()
            if content:
                combined_context += content + "\n\n"
        return combined_context.strip()

    def query_unified_rag(self, query: str, rag_data: Optional[dict] = None) -> str:
        """Query the unified RAG system using Redis vector store."""
        if not self.vector_store:
            return "ERROR: Redis vector store is not available. Please ensure Redis is running with the correct index."

        logger.info(f"Searching comprehensive EDA knowledge base in Redis for query: {query}")
        all_docs = self.search_unified_collection(query)
        
        if not all_docs:
            return "I don't have specific technical information about that topic in my comprehensive EDA knowledge base. Could you provide more details about what you're trying to accomplish?"
        
        context = self.format_context(all_docs)
        if rag_data:
            temp_doc = Document(page_content=str(rag_data))
            context += "\n\nDynamic Context:\n" + temp_doc.page_content
        
        prompt = PromptTemplate.create_unified_prompt(context, query)
        logger.info("Generating comprehensive response with cross-domain expertise")

        try:
            model_name = llm_config.DEFAULT_MODEL_NAME + ":" + llm_config.MODEL_SIZE
            response = ollama.chat(
                model=model_name,
                messages=[{"role": "user", "content": prompt}],
                options=llm_config.LLM_OPTIONS
            )
            return response['message']['content']
        except Exception as e:
            logger.error(f"Technical error during LLM call: {e}")
            return f"Technical error during comprehensive analysis: {str(e)}. Please try again."