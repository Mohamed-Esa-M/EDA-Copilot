from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from backend.models.users import User
from backend.models.sessions import Session as DBSession
from backend.services.chat_service import ChatService
from backend.schemas.chat_schemas import (
    StartChatRequest,
    ChatResponse,
    SendMessageRequest,
    MessageResponse,
    GetChatMessagesResponse,
    ConversationSummary,
    ShareChatResponse,
    SharedChatResponse,
    APIResponse
)
from backend.models.base import get_db
from backend.services.auth_service import get_current_user, get_current_session
from uuid import UUID
from typing import List
import logging
import json
import asyncio
import ollama

logger = logging.getLogger(__name__)

chat_router = APIRouter(
    prefix="/{session_id}/chat",
    tags=["chat"],
    responses={404: {"description": "Not found"}},
)

shared_chat_router = APIRouter(
    prefix="/chat",
    tags=["chat"],
    responses={404: {"description": "Not found"}},
)

@chat_router.get("/models", response_model=List[dict])
async def get_available_models(
    session_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    session: DBSession = Depends(get_current_session)
):
    logger.info(f"Fetching available models for user {user.user_id}, session {session_id}")
    if session.session_id != session_id:
        logger.error(f"Session ID mismatch: expected {session.session_id}, got {session_id}")
        raise HTTPException(status_code=403, detail="Session ID mismatch")
    
    try:
        # Get models from Ollama
        models_response = ollama.list()
        
        logger.info(f"Raw Ollama response type: {type(models_response)}")
        logger.info(f"Raw Ollama response: {models_response}")
        
        model_list = []
        
        # Handle different response formats from Ollama
        if hasattr(models_response, 'models') and models_response.models:
            # If it's an object with models attribute
            models_data = models_response.models
        elif isinstance(models_response, dict) and 'models' in models_response:
            # If it's a dict with models key
            models_data = models_response['models']
        elif isinstance(models_response, list):
            # If it's directly a list
            models_data = models_response
        else:
            # Try to access models attribute directly
            models_data = getattr(models_response, 'models', [])
        
        logger.info(f"Extracted models_data: {models_data}")
        logger.info(f"Number of models found: {len(models_data) if models_data else 0}")
        
        if not models_data:
            logger.warning("No models returned from Ollama. Check if models are installed on the Ollama server.")
            return []
        
        for model in models_data:
            try:
                # Handle both dict and object formats
                if isinstance(model, dict):
                    model_name = model.get('model', model.get('name', ''))
                else:
                    model_name = getattr(model, 'model', getattr(model, 'name', ''))
                
                if not model_name or not isinstance(model_name, str):
                    logger.warning(f"Skipping model with invalid name: {model}")
                    continue
                
                # Parse model name (remove tag if present)
                name_parts = model_name.split(":")
                base_name = name_parts[0] if name_parts else model_name
                
                if not base_name:
                    logger.warning(f"Skipping model with empty base name: {model_name}")
                    continue
                
                # Get model size info if available
                size_info = ""
                if isinstance(model, dict):
                    size = model.get('size', 0)
                    if size > 0:
                        size_gb = round(size / (1024**3), 1)
                        size_info = f" ({size_gb}GB)"
                else:
                    size = getattr(model, 'size', 0)
                    if size > 0:
                        size_gb = round(size / (1024**3), 1)
                        size_info = f" ({size_gb}GB)"
                
                model_entry = {
                    "id": base_name,
                    "name": f"{base_name.replace('-', ' ').title()}{size_info}",
                    "provider": "ollama",
                    "requiresApi": False,
                    "full_name": model_name
                }
                
                model_list.append(model_entry)
                logger.info(f"Added model: {model_entry}")
                
            except Exception as model_error:
                logger.error(f"Error processing individual model {model}: {str(model_error)}")
                continue
        
        logger.info(f"Successfully retrieved {len(model_list)} valid models from Ollama")
        print(model_list)
        return model_list
        
    except Exception as e:
        logger.error(f"Failed to fetch models from Ollama: {str(e)}")
        logger.error(f"Exception type: {type(e)}")
        import traceback
        logger.error(f"Traceback: {traceback.format_exc()}")
        
        # Return empty list instead of raising exception to allow fallback to hardcoded models
        return []

@chat_router.get("/history", response_model=List[ConversationSummary])
async def list_chat_history(
    session_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    session: DBSession = Depends(get_current_session)
):
    logger.info(f"Fetching chat history for user {user.user_id}, session {session_id}")
    if session.session_id != session_id:
        logger.error(f"Session ID mismatch: expected {session.session_id}, got {session_id}")
        raise HTTPException(status_code=403, detail="Session ID mismatch")
    history = ChatService.list_chat_history(db, user)
    logger.info(f"Retrieved {len(history)} chats")
    return history

@chat_router.post("", response_model=ChatResponse)
async def start_chat(
    session_id: UUID,
    request: StartChatRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    session: DBSession = Depends(get_current_session)
):
    logger.info(f"Starting chat for session_id: {session_id}, user: {user.email}")
    if session.session_id != session_id:
        logger.error(f"Session ID mismatch: expected {session.session_id}, got {session_id}")
        raise HTTPException(status_code=403, detail="Session ID mismatch")
    metadata = await ChatService.create_chat(db, session_id, user, request.dict(exclude_unset=True))
    logger.info(f"Chat created with ID: {metadata.metadata_id}")
    return ChatResponse(
        chat_id=metadata.metadata_id,
        session_id=session_id,
        title=metadata.title,
        created_at=metadata.created_at
    )

@chat_router.post("/{chat_id}", response_model=None)
async def send_message(
    session_id: UUID,
    chat_id: UUID,
    request: SendMessageRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    session: DBSession = Depends(get_current_session)
):
    if session.session_id != session_id:
        raise HTTPException(status_code=403, detail="Session ID mismatch")

    async def stream_response():
        metadata = db.query(ConversationMetadata).filter(
            ConversationMetadata.metadata_id == chat_id,
            ConversationMetadata.user_id == user.user_id,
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
            user_id=user.user_id,
            session_id=session_id,
            message_text=request.message_text,
            message_role="user",
            message_order=next_order,
            write_status="written"
        )
        db.add(user_msg)
        db.commit()

        # Update buffer with user message
        buffer_memory.update_buffer(str(chat_id), {"role": "user", "content": request.message_text})

        # RAG integration
        rag_context = rag_processor.query_unified_rag(request.message_text, request.get("rag_data"))

        # Augment prompt
        full_prompt = PromptTemplate.create_unified_prompt(rag_context, request.message_text)

        # Model handling
        model_name = request.get("model_name", llm_config.DEFAULT_MODEL_NAME) + ":" + llm_config.MODEL_SIZE
        logger.info(f"Loading model {model_name} for chat {chat_id}")

        # Stream response
        response = ollama.chat(
            model=model_name,
            messages=[{"role": "user", "content": full_prompt}],
            options=llm_config.LLM_OPTIONS,
            stream=True
        )

        message_id = str(UUID(int=hash(str(datetime.utcnow()) + request.message_text)))
        full_message = ""
        for chunk in response:
            content = chunk.get('message', {}).get('content', '')
            full_message += content
            yield f"data: {json.dumps({'message_id': message_id, 'message_text': content, 'message_role': 'assistant'})}\n\n"
            await asyncio.sleep(0.1)  # Simulate streaming delay

        # Save assistant message
        assistant_msg = ConversationHistory(
            conversation_id=chat_id,
            user_id=user.user_id,
            session_id=session_id,
            message_text=full_message,
            message_role="assistant",
            message_order=next_order + 1,
            write_status="written"
        )
        db.add(assistant_msg)

        # Update metadata
        metadata.message_count += 2
        metadata.total_tokens += len(request.message_text.split()) + len(full_message.split())
        metadata.updated_at = datetime.utcnow()
        db.commit()
        db.refresh(assistant_msg)

        # Update buffer with assistant response
        buffer_memory.update_buffer(str(chat_id), {"role": "assistant", "content": full_message})

        yield "data: [DONE]\n\n"

    return StreamingResponse(stream_response(), media_type="text/event-stream")

@chat_router.get("/{chat_id}", response_model=GetChatMessagesResponse)
async def get_chat_messages(
    session_id: UUID,
    chat_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    session: DBSession = Depends(get_current_session)
):
    if session.session_id != session_id:
        raise HTTPException(status_code=403, detail="Session ID mismatch")
    response = ChatService.get_chat_messages(db, chat_id, session_id, user)
    return response

@chat_router.post("/{chat_id}/share", response_model=ShareChatResponse)
async def share_chat(
    session_id: UUID,
    chat_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    session: DBSession = Depends(get_current_session)
):
    if session.session_id != session_id:
        raise HTTPException(status_code=403, detail="Session ID mismatch")
    response = await ChatService.share_chat(db, chat_id, user)
    return response

@shared_chat_router.get("/shared/{share_token}", response_model=SharedChatResponse)
async def access_shared_chat(
    share_token: str,
    db: Session = Depends(get_db)
):
    return ChatService.access_shared_chat(db, share_token)

@chat_router.post("/health", response_model=APIResponse)
async def health_check(
    session_id: UUID,
    db: Session = Depends(get_db),
    session: DBSession = Depends(get_current_session)
):
    if session.session_id != session_id:
        raise HTTPException(status_code=403, detail="Session ID mismatch")
    return APIResponse(message="Chat service is healthy")