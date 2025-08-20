from sqlalchemy.orm import Session
from sqlalchemy import desc
from backend.models.conversation_metadata import ConversationMetadata
from backend.models.conversation_history import ConversationHistory
from backend.models.users import User
from backend.models.sessions import Session as DBSession
from typing import List, Optional, Dict
from datetime import datetime
from uuid import UUID
import secrets
import logging
from fastapi import HTTPException
from backend.services.prompt_template import PromptTemplate
from backend.services.conversation_buffer_memory import ConversationBufferMemory
from backend.services.rag_processor import RAGProcessor
from backend.config.llm_config import llm_config
import ollama

logger = logging.getLogger(__name__)

# Initialize services globally
buffer_memory = ConversationBufferMemory()
rag_processor = RAGProcessor()

async def ensure_model_loaded(model_name: str) -> str:
    """
    Ensure the model is loaded in Ollama and return the correct model name.
    """
    try:
        # List available models
        models_response = ollama.list()
        available_models = []
        
        if hasattr(models_response, 'models') and models_response.models:
            available_models = [m.model for m in models_response.models if hasattr(m, 'model')]
        elif isinstance(models_response, dict) and 'models' in models_response:
            available_models = [m.get('model', '') for m in models_response['models']]
        
        logger.info(f"Available models in Ollama: {available_models}")
        
        # Check if the exact model name exists
        if model_name in available_models:
            return model_name
        
        # Try to find a close match
        base_name = model_name.split(':')[0]
        for model in available_models:
            if model.startswith(base_name):
                logger.info(f"Found matching model: {model} for requested: {model_name}")
                return model
        
        # If no match found, try to pull the model (optional)
        logger.warning(f"Model {model_name} not found. Available: {available_models}")
        
        # Return the first available model as fallback
        if available_models:
            fallback_model = available_models[0]
            logger.info(f"Using fallback model: {fallback_model}")
            return fallback_model
        else:
            raise Exception("No models available in Ollama")
            
    except Exception as e:
        logger.error(f"Error ensuring model is loaded: {e}")
        raise HTTPException(status_code=500, detail=f"Model loading error: {str(e)}")

class ChatService:

    @staticmethod
    async def create_chat(db: Session, session_id: UUID, user: User, data: dict) -> ConversationMetadata:
        # SOLUTION: Extract user_id early to avoid session issues
        user_id = user.user_id
        
        session = db.query(DBSession).filter(
            DBSession.session_id == session_id,
            DBSession.user_id == user_id,  # Use extracted user_id
            DBSession.is_active
        ).first()
        if not session:
            raise HTTPException(status_code=404, detail="Session not found or inactive")

        metadata = ConversationMetadata(
            session_id=session_id,
            user_id=user_id,  # Use extracted user_id
            title=data.get("title", "New Conversation"),
            description=data.get("description", ""),
            is_shared=False,
            message_count=0,
            total_tokens=0
        )
        db.add(metadata)
        db.commit()
        db.refresh(metadata)

        # Initialize Redis buffer
        buffer_memory.update_buffer(str(metadata.metadata_id), {})

        return metadata

    @staticmethod
    async def send_message(db: Session, chat_id: UUID, session_id: UUID, user: User, data: dict) -> ConversationHistory:
        # SOLUTION: Extract user_id early to avoid session issues
        user_id = user.user_id
        
        metadata = db.query(ConversationMetadata).filter(
            ConversationMetadata.metadata_id == chat_id,
            ConversationMetadata.user_id == user_id,  # Use extracted user_id
            ConversationMetadata.session_id == session_id
        ).first()
        if not metadata:
            raise HTTPException(status_code=404, detail="Chat not found")

        # Get current chat buffer
        history = buffer_memory.get_current_chat_context(str(chat_id))

        # Get next order
        next_order = len(history) + 1

        # Save user message
        user_msg = ConversationHistory(
            conversation_id=chat_id,
            user_id=user_id,  # Use extracted user_id
            session_id=session_id,
            message_text=data["message_text"],
            message_role="user",
            message_order=next_order,
            write_status="written"
        )
        db.add(user_msg)
        db.commit()

        # Update buffer with user message
        buffer_memory.update_buffer(str(chat_id), {"role": "user", "content": data["message_text"]})

        # RAG integration (used for every request)
        rag_context = rag_processor.query_unified_rag(data["message_text"], data.get("rag_data"))

        # Augment prompt
        full_prompt = PromptTemplate.create_unified_prompt(rag_context, data["message_text"])

        # FIXED MODEL NAME HANDLING (Issue 2)
        requested_model = data.get("model_name", None)
        
        # If model info provided
        if data.get("model") and data["model"].get("full_name"):
            model_name = data["model"]["full_name"]
        elif requested_model:
            if ':' in requested_model:
                model_name = requested_model
            else:
                model_name = f"{requested_model}:{getattr(llm_config, 'MODEL_SIZE', 'latest')}"
        else:
            default_model = getattr(llm_config, 'DEFAULT_MODEL_NAME', 'llama3')
            default_size = getattr(llm_config, 'MODEL_SIZE', 'latest')
            model_name = f"{default_model}:{default_size}"

        # Ensure model is loaded (Issue 5)
        model_name = await ensure_model_loaded(model_name)

        logger.info(f"Loading model {model_name} for chat {chat_id}")
        response = ollama.chat(
            model=model_name,
            messages=[{"role": "user", "content": full_prompt}],
            options=llm_config.LLM_OPTIONS
        )
        llm_response = response['message']['content']

        # Save assistant message
        assistant_msg = ConversationHistory(
            conversation_id=chat_id,
            user_id=user_id,  # Use extracted user_id
            session_id=session_id,
            message_text=llm_response,
            message_role="assistant",
            message_order=next_order + 1,
            write_status="written"
        )
        db.add(assistant_msg)

        # Update metadata
        metadata.message_count += 2
        metadata.total_tokens += len(data["message_text"].split()) + len(llm_response.split())
        metadata.updated_at = datetime.utcnow()
        db.commit()
        db.refresh(assistant_msg)

        # Update buffer with assistant response
        buffer_memory.update_buffer(str(chat_id), {"role": "assistant", "content": llm_response})

        return assistant_msg

    @staticmethod
    def get_chat_messages(db: Session, chat_id: UUID, session_id: UUID, user: User) -> dict:
        # SOLUTION: Extract user_id early to avoid session issues
        user_id = user.user_id
        
        metadata = db.query(ConversationMetadata).filter(
            ConversationMetadata.metadata_id == chat_id,
            ConversationMetadata.user_id == user_id,  # Use extracted user_id
            ConversationMetadata.session_id == session_id
        ).first()
        if not metadata:
            raise HTTPException(status_code=404, detail="Chat not found")

        messages = db.query(ConversationHistory).filter(
            ConversationHistory.conversation_id == chat_id
        ).order_by(ConversationHistory.message_order).all()

        return {
            "chat_id": metadata.metadata_id,
            "title": metadata.title,
            "messages": [
                {
                    "message_id": msg.message_id,
                    "message_text": msg.message_text,
                    "message_role": msg.message_role,
                    "created_at": msg.created_at
                } for msg in messages
            ],
            "metadata": {
                "message_count": metadata.message_count,
                "total_tokens": metadata.total_tokens,
                "last_summary": metadata.last_summary
            }
        }


    @staticmethod
    def list_chat_history(db: Session, user: User) -> List[dict]:
        # SOLUTION: Extract user_id early to avoid session issues
        user_id = user.user_id
        
        chats = db.query(ConversationMetadata).filter(
            ConversationMetadata.user_id == user_id  # Use extracted user_id
        ).order_by(desc(ConversationMetadata.updated_at)).all()

        return [
            {
                "chat_id": chat.metadata_id,
                "title": chat.title,
                "created_at": chat.created_at,
                "updated_at": chat.updated_at,
                "is_shared": chat.is_shared,
                "message_count": chat.message_count,
                "total_tokens": chat.total_tokens
            } for chat in chats
        ]

    @staticmethod
    async def share_chat(db: Session, chat_id: UUID, user: User) -> dict:
        # SOLUTION: Extract user_id early to avoid session issues
        user_id = user.user_id
        
        metadata = db.query(ConversationMetadata).filter(
            ConversationMetadata.metadata_id == chat_id,
            ConversationMetadata.user_id == user_id  # Use extracted user_id
        ).first()
        if not metadata:
            raise HTTPException(status_code=404, detail="Chat not found")

        if metadata.is_shared:
            raise HTTPException(status_code=400, detail="Chat already shared")

        share_token = secrets.token_urlsafe(32)
        metadata.is_shared = True
        metadata.share_token = share_token
        metadata.shared_at = datetime.utcnow()
        db.commit()
        db.refresh(metadata)

        return {
            "chat_id": metadata.metadata_id,
            "share_token": share_token,
            "shared_at": metadata.shared_at
        }

    @staticmethod
    def access_shared_chat(db: Session, share_token: str) -> dict:
        metadata = db.query(ConversationMetadata).filter(
            ConversationMetadata.share_token == share_token,
            ConversationMetadata.is_shared
        ).first()
        if not metadata:
            raise HTTPException(status_code=404, detail="Invalid or expired share token")

        messages = db.query(ConversationHistory).filter(
            ConversationHistory.conversation_id == metadata.metadata_id
        ).order_by(ConversationHistory.message_order).all()

        return {
            "chat_id": metadata.metadata_id,
            "title": metadata.title,
            "messages": [
                {
                    "message_id": msg.message_id,
                    "message_text": msg.message_text,
                    "message_role": msg.message_role,
                    "created_at": msg.created_at
                } for msg in messages
            ]
        }