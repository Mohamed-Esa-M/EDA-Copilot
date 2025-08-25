from sqlalchemy.orm import Session
from sqlalchemy import desc
from backend.models.conversation_metadata import ConversationMetadata
from backend.models.conversation_history import ConversationHistory
from backend.models.users import User
from backend.models.sessions import Session as DBSession
from typing import List, Dict
from datetime import datetime
from uuid import UUID
import asyncio
import secrets
import logging
import traceback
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
        logger.info(f"Checking available models for: {model_name}")
        models_response = await asyncio.wait_for(
            asyncio.to_thread(ollama.list), timeout=10.0
        )
        available_models = []
        
        if hasattr(models_response, 'models') and models_response.models:
            available_models = [m.model for m in models_response.models if hasattr(m, 'model')]
        elif isinstance(models_response, dict) and 'models' in models_response:
            available_models = [m.get('model', '') for m in models_response['models']]
        
        logger.info(f"Available models in Ollama: {available_models}")
        
        if model_name in available_models:
            logger.info(f"Model {model_name} found in available models")
            return model_name
        
        base_name = model_name.split(':')[0]
        for model in available_models:
            if model.startswith(base_name):
                logger.info(f"Found matching model: {model} for requested: {model_name}")
                return model
        
        logger.warning(f"Model {model_name} not found. Available: {available_models}")
        
        if available_models:
            fallback_model = available_models[0]
            logger.info(f"Using fallback model: {fallback_model}")
            return fallback_model
        else:
            logger.error("No models available in Ollama")
            raise Exception("No models available in Ollama")
            
    except asyncio.TimeoutError:
        logger.warning(f"Timeout checking models for {model_name}. Assuming model exists.")
        return model_name
    except Exception as e:
        logger.error(f"Error ensuring model is loaded: {str(e)}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Model loading error: {str(e)}")

class ChatService:
    @staticmethod
    async def create_chat(db: Session, session_id: UUID, user: User, data: dict) -> ConversationMetadata:
        user_id = user.user_id
        
        def get_session():
            try:
                logger.info(f"Checking session for session_id: {session_id}, user_id: {user_id}")
                session = db.query(DBSession).filter(
                    DBSession.session_id == session_id,
                    DBSession.user_id == user_id,
                    DBSession.is_active
                ).first()
                logger.info(f"Session found: {session is not None}")
                return session
            except Exception as e:
                logger.error(f"Error checking session: {str(e)}")
                logger.error(traceback.format_exc())
                raise
        
        session = await asyncio.to_thread(get_session)
        if not session:
            raise HTTPException(status_code=404, detail="Session not found or inactive")

        metadata = ConversationMetadata(
            session_id=session_id,
            user_id=user_id,
            title=data.get("title", "New Conversation"),
            description=data.get("description", ""),
            is_shared=False,
            message_count=0,
            total_tokens=0
        )
        
        def save_metadata():
            try:
                logger.info(f"Saving metadata for chat: {metadata.title}")
                db.add(metadata)
                db.commit()
                db.refresh(metadata)
            except Exception as e:
                logger.error(f"Error saving metadata: {str(e)}")
                logger.error(traceback.format_exc())
                raise
        
        await asyncio.to_thread(save_metadata)
        logger.info(f"Created chat with metadata_id: {metadata.metadata_id}")

        buffer_memory.update_buffer(str(metadata.metadata_id), {})
        return metadata

    @staticmethod
    def get_chat_messages(db: Session, chat_id: UUID, session_id: UUID, user: User) -> dict:
        user_id = user.user_id
        
        try:
            logger.info(f"Fetching chat messages for chat_id: {chat_id}, user_id: {user_id}, session_id: {session_id}")
            metadata = db.query(ConversationMetadata).filter(
                ConversationMetadata.metadata_id == chat_id,
                ConversationMetadata.user_id == user_id
            ).first()
            
            if not metadata:
                logger.error(f"Chat not found for chat_id: {chat_id}, user_id: {user_id}")
                raise HTTPException(status_code=404, detail=f"Chat not found for user {user_id}")
            
            logger.info(f"Chat found for chat_id: {chat_id}, stored session_id: {metadata.session_id}")

            messages = db.query(ConversationHistory).filter(
                ConversationHistory.conversation_id == chat_id
            ).order_by(ConversationHistory.message_order).all()

            logger.info(f"Retrieved {len(messages)} messages for chat_id: {chat_id}")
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
                    "last_summary": metadata.last_summary,
                    "session_id": metadata.session_id
                }
            }
        except Exception as e:
            logger.error(f"Error fetching chat messages for chat_id {chat_id}: {str(e)}")
            logger.error(traceback.format_exc())
            raise HTTPException(status_code=500, detail=f"Failed to fetch chat messages: {str(e)}")

    @staticmethod
    def list_chat_history(db: Session, user: User) -> List[dict]:
        user_id = user.user_id
        
        try:
            logger.info(f"Fetching chat history for user_id: {user_id}")
            chats = db.query(ConversationMetadata).filter(
                ConversationMetadata.user_id == user_id
            ).order_by(desc(ConversationMetadata.updated_at)).all()
            
            logger.info(f"Retrieved {len(chats)} chats for user_id: {user_id}")
            return [
                {
                    "chat_id": chat.metadata_id,
                    "title": chat.title,
                    "created_at": chat.created_at,
                    "updated_at": chat.updated_at,
                    "is_shared": chat.is_shared,
                    "message_count": chat.message_count,
                    "total_tokens": chat.total_tokens,
                    "session_id": chat.session_id
                } for chat in chats
            ]
        except Exception as e:
            logger.error(f"Error fetching chat history for user_id {user_id}: {str(e)}")
            logger.error(traceback.format_exc())
            raise HTTPException(status_code=500, detail=f"Failed to fetch chat history: {str(e)}")

    @staticmethod
    async def share_chat(db: Session, chat_id: UUID, user: User) -> dict:
        user_id = user.user_id
        
        def get_metadata_sync():
            try:
                logger.info(f"Fetching metadata for chat_id: {chat_id}, user_id: {user_id}")
                metadata = db.query(ConversationMetadata).filter(
                    ConversationMetadata.metadata_id == chat_id,
                    ConversationMetadata.user_id == user_id
                ).first()
                logger.info(f"Metadata found: {metadata is not None}")
                return metadata
            except Exception as e:
                logger.error(f"Error fetching metadata: {str(e)}")
                logger.error(traceback.format_exc())
                raise
        
        metadata = await asyncio.to_thread(get_metadata_sync)
        if not metadata:
            raise HTTPException(status_code=404, detail="Chat not found")

        if metadata.is_shared:
            raise HTTPException(status_code=400, detail="Chat already shared")

        share_token = secrets.token_urlsafe(32)
        metadata.is_shared = True
        metadata.share_token = share_token
        metadata.shared_at = datetime.utcnow()
        
        def commit_changes():
            try:
                logger.info(f"Sharing chat with share_token: {share_token}")
                db.commit()
                db.refresh(metadata)
            except Exception as e:
                logger.error(f"Error committing share changes: {str(e)}")
                logger.error(traceback.format_exc())
                raise
        
        await asyncio.to_thread(commit_changes)

        return {
            "chat_id": metadata.metadata_id,
            "share_token": share_token,
            "shared_at": metadata.shared_at
        }

    @staticmethod
    def access_shared_chat(db: Session, share_token: str) -> dict:
        try:
            logger.info(f"Accessing shared chat with share_token: {share_token}")
            metadata = db.query(ConversationMetadata).filter(
                ConversationMetadata.share_token == share_token,
                ConversationMetadata.is_shared
            ).first()
            
            if not metadata:
                logger.error(f"Invalid or expired share token: {share_token}")
                raise HTTPException(status_code=404, detail="Invalid or expired share token")

            messages = db.query(ConversationHistory).filter(
                ConversationHistory.conversation_id == metadata.metadata_id
            ).order_by(ConversationHistory.message_order).all()

            logger.info(f"Retrieved {len(messages)} messages for shared chat_id: {metadata.metadata_id}")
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
        except Exception as e:
            logger.error(f"Error accessing shared chat with share_token {share_token}: {str(e)}")
            logger.error(traceback.format_exc())
            raise HTTPException(status_code=500, detail=f"Failed to access shared chat: {str(e)}")