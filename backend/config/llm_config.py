import os
from typing import Optional


class LLMConfig:
    def __init__(self):
        self.REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")
        self.REDIS_INDEX_NAME = os.getenv("REDIS_INDEX_NAME", "copilot_knowledge_base")

        self.DEFAULT_MODEL_NAME = os.getenv("DEFAULT_MODEL_NAME", "gpt-oss")
        self.MODEL_SIZE = os.getenv("MODEL_SIZE", "20b")
        self.LLM_OPTIONS = {
            "temperature": float(os.getenv("LLM_TEMPERATURE", 0.1)),
            "max_tokens": int(os.getenv("LLM_MAX_TOKENS", 2048)),
            "top_p": float(os.getenv("LLM_TOP_P", 0.85)),
            "frequency_penalty": float(os.getenv("LLM_FREQUENCY_PENALTY", 0.1)),
            "presence_penalty": float(os.getenv("LLM_PRESENCE_PENALTY", 0.1))
        }

        self.EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
        self.EMBEDDING_DEVICE = os.getenv("EMBEDDING_DEVICE", "cuda")
        self.EMBEDDING_NORMALIZE = os.getenv("EMBEDDING_NORMALIZE", "True").lower() == "true"

        self.BUFFER_EXPIRY_SECONDS = int(os.getenv("BUFFER_EXPIRY_SECONDS", 3600))
        self.MAX_BUFFER_SIZE = int(os.getenv("MAX_BUFFER_SIZE", 100))

        self.RAG_K = int(os.getenv("RAG_K", 15))  # Default k=15 as per your script
        self.BROADER_SEARCH_LIMIT = int(os.getenv("BROADER_SEARCH_LIMIT", 15))

        if not self.REDIS_URL or not self.DEFAULT_MODEL_NAME:
            raise ValueError("Required LLM configuration (REDIS_URL, DEFAULT_MODEL_NAME) is missing")


class UPFConfig:
    def __init__(self):
        # Redis settings for UPF-specific collection
        self.REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")  # Shared with LLMConfig
        self.REDIS_INDEX_NAME = os.getenv("UPF_REDIS_INDEX_NAME", "upf")  # UPF-specific collection
        self.PROGRESS_CHANNEL = os.getenv("UPF_PROGRESS_CHANNEL", "upf_progress_channel")

        # OpenAI settings for UPF agent
        self.OPENAI_API_KEY = os.getenv("OPENAI_API_KEY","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")
        self.DEFAULT_MODEL_NAME = os.getenv("DEFAULT_MODEL_NAME", "gpt-4.1-mini")  # UPF prefers smaller model
        self.LLM_OPTIONS = {
            "temperature": float(os.getenv("LLM_TEMPERATURE", 0.1)),
            "max_tokens": int(os.getenv("LLM_MAX_TOKENS", 2048)),  # Suitable for UPF code
            "max_retries": int(os.getenv("UPF_LLM_MAX_RETRIES", 3)),
        }

        # Embeddings for UPF RAG searches
        self.EMBEDDING_MODEL = os.getenv("UPF_EMBEDDING_MODEL", "sentence-transformers/all-mpnet-base-v2")
        self.EMBEDDING_DEVICE = os.getenv("UPF_EMBEDDING_DEVICE", "cpu")  # CPU for UPF to avoid GPU overhead
        self.EMBEDDING_NORMALIZE = os.getenv("UPF_EMBEDDING_NORMALIZE", "True").lower() == "true"
        self.RAG_K = int(os.getenv("UPF_RAG_K", 5))  # Smaller k for precise UPF searches

        # Validation
        if not self.REDIS_URL or not self.OPENAI_API_KEY:
            raise ValueError("Required UPF configuration (REDIS_URL, OPENAI_API_KEY) is missing")

llm_config = LLMConfig()
upf_config = UPFConfig()