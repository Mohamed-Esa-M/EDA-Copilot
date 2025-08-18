from pydantic import BaseModel, Field
from typing import List, Optional
from uuid import UUID
from datetime import datetime

class StartChatRequest(BaseModel):
    title: Optional[str] = Field(None, max_length=100)
    description: Optional[str] = Field(None, max_length=500)
    rag_type: Optional[str] = Field(None, pattern="^(static|dynamic)$")
    model_provider: Optional[str] = Field(None, max_length=50)
    model_name: Optional[str] = Field(None, max_length=50)

    class Config:
        schema_extra = {
            "example": {
                "title": "EDA Discussion",
                "description": "Chat for EDA automation queries",
                "rag_type": "dynamic",
                "model_provider": "ollama",
                "model_name": "gpt-oss:20b"
            }
        }

class ChatResponse(BaseModel):
    chat_id: UUID
    session_id: UUID
    title: str
    created_at: datetime

class SendMessageRequest(BaseModel):
    message_text: str = Field(..., max_length=1000)
    rag_data: Optional[dict] = None
    model_name: Optional[str] = Field(None, max_length=50)

    class Config:
        schema_extra = {
            "example": {
                "message_text": "How to optimize OpenROAD placement?",
                "rag_data": {"log": "placement_stats.txt"},
                "model_name": "gpt-oss:20b"
            }
        }

class MessageResponse(BaseModel):
    message_id: UUID
    message_text: str
    message_role: str
    created_at: datetime
    chat_id: UUID

class GetChatMessagesResponse(BaseModel):
    chat_id: UUID
    title: str
    messages: List[dict]
    metadata: dict

class ConversationSummary(BaseModel):
    chat_id: UUID
    title: str
    created_at: datetime
    updated_at: datetime
    is_shared: bool
    message_count: int
    total_tokens: int

class ShareChatResponse(BaseModel):
    chat_id: UUID
    share_token: str
    shared_at: datetime

class SharedChatResponse(BaseModel):
    chat_id: UUID
    title: str
    messages: List[dict]

class APIResponse(BaseModel):
    message: str

# Ensure compatibility with Pydantic v2
class Config:
    arbitrary_types_allowed = True