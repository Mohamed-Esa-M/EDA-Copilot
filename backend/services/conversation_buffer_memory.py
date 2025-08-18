import redis
import json
from typing import List, Dict
from backend.config.llm_config import llm_config
from fastapi import HTTPException

class ConversationBufferMemory:
    def __init__(self):
        self.redis_client = redis.Redis.from_url(llm_config.REDIS_URL, decode_responses=True)
        self.buffer_expiry = llm_config.BUFFER_EXPIRY_SECONDS
        self.max_buffer_size = llm_config.MAX_BUFFER_SIZE

    def get_buffer(self, chat_id: str) -> List[Dict]:
        """Retrieve conversation history from Redis for the given chat_id."""
        buffer_key = f"chat_buffer:{chat_id}"
        history_json = self.redis_client.get(buffer_key)
        return json.loads(history_json) if history_json else []

    def update_buffer(self, chat_id: str, message: Dict) -> None:
        """Append a message to the buffer and update Redis."""
        buffer_key = f"chat_buffer:{chat_id}"
        history = self.get_buffer(chat_id)
        
        if len(history) >= self.max_buffer_size:
            history.pop(0)  # Remove oldest message
        
        history.append(message)
        self.redis_client.set(buffer_key, json.dumps(history), ex=self.buffer_expiry)

    def clear_buffer(self, chat_id: str) -> None:
        """Clear the buffer for a specific chat_id."""
        buffer_key = f"chat_buffer:{chat_id}"
        self.redis_client.delete(buffer_key)

    def get_current_chat_context(self, chat_id: str) -> List[Dict]:
        """Return the current chat's context (history) for LLM."""
        return self.get_buffer(chat_id)