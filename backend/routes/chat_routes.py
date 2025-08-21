from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from backend.models.users import User
from backend.models.sessions import Session as DBSession
from backend.services.chat_service import ChatService, ensure_model_loaded
from backend.services.conversation_buffer_memory import ConversationBufferMemory
from backend.services.rag_processor import RAGProcessor
from backend.services.prompt_template import PromptTemplate
from backend.config.llm_config import llm_config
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
from backend.models.conversation_metadata import ConversationMetadata
from backend.models.conversation_history import ConversationHistory
from backend.services.auth_service import get_current_user, get_current_session
from uuid import uuid4, UUID
from typing import List
import logging
import json
import asyncio
import ollama
from datetime import datetime
import traceback

logger = logging.getLogger(__name__)

buffer_memory = ConversationBufferMemory()
rag_processor = RAGProcessor()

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

model_cache = {}
async def ensure_model_loaded_cached(model_name: str) -> str:
    if model_name in model_cache:
        return model_cache[model_name]
    
    result = await ensure_model_loaded(model_name)
    model_cache[model_name] = result
    return result


async def save_assistant_message_async(db, chat_id, user_id, session_id, full_message, message_order, metadata, user_message_text):
    try:
        assistant_msg = ConversationHistory(
            conversation_id=chat_id,
            user_id=user_id,
            session_id=session_id,
            message_text=full_message,
            message_role="assistant",
            message_order=message_order,
            write_status="written"
        )
        db.add(assistant_msg)
        
        # Update metadata
        metadata.message_count += 2
        metadata.total_tokens += len(user_message_text.split()) + len(full_message.split())
        metadata.updated_at = datetime.utcnow()
        
        db.commit()
        logger.info(f"Assistant message saved asynchronously with order {message_order}")
        
        # Update buffer
        buffer_memory.update_buffer(str(chat_id), {"role": "assistant", "content": full_message})
        
    except Exception as e:
        logger.error(f"Failed to save assistant message asynchronously: {str(e)}")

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
        models_response = ollama.list()
        logger.info(f"Raw Ollama response type: {type(models_response)}")
        logger.info(f"Raw Ollama response: {models_response}")
        
        model_list = []
        if hasattr(models_response, 'models') and models_response.models:
            models_data = models_response.models
        elif isinstance(models_response, dict) and 'models' in models_response:
            models_data = models_response['models']
        elif isinstance(models_response, list):
            models_data = models_response
        else:
            models_data = getattr(models_response, 'models', [])
        
        logger.info(f"Extracted models_data: {models_data}")
        logger.info(f"Number of models found: {len(models_data) if models_data else 0}")
        
        if not models_data:
            logger.warning("No models returned from Ollama. Check if models are installed on the Ollama server.")
            return []
        
        for model in models_data:
            try:
                if isinstance(model, dict):
                    model_name = model.get('model', model.get('name', ''))
                else:
                    model_name = getattr(model, 'model', getattr(model, 'name', ''))
                
                if not model_name or not isinstance(model_name, str):
                    logger.warning(f"Skipping model with invalid name: {model}")
                    continue
                
                name_parts = model_name.split(":")
                base_name = name_parts[0] if name_parts else model_name
                
                if not base_name:
                    logger.warning(f"Skipping model with empty base name: {model_name}")
                    continue
                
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
        return model_list
    except Exception as e:
        logger.error(f"Failed to fetch models from Ollama: {str(e)}")
        logger.error(f"Exception type: {type(e)}")
        logger.error(f"Traceback: {traceback.format_exc()}")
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
        logger.error(f"Session ID mismatch: expected {session.session_id}, got {session_id}")
        raise HTTPException(status_code=403, detail="Session ID mismatch")

    user_id = user.user_id

    async def stream_response():
        try:
            logger.info(f"Starting message streaming for chat {chat_id}, user {user_id}")
            
            # OPTIMIZATION 1: Pre-validate metadata outside the stream
            metadata = db.query(ConversationMetadata).filter(
                ConversationMetadata.metadata_id == chat_id,
                ConversationMetadata.user_id == user_id,
                ConversationMetadata.session_id == session_id
            ).first()
            if not metadata:
                logger.error(f"Chat {chat_id} not found for user {user_id}")
                yield f"data: {json.dumps({'error': 'Chat not found', 'message': 'Chat not found'})}\n\n"
                return

            # OPTIMIZATION 2: Get model name and validate early
            requested_model = getattr(request, "model_name", None)
            if requested_model:
                model_name = requested_model
                logger.info(f"Using requested model: {model_name}")
            else:
                default_model = getattr(llm_config, 'DEFAULT_MODEL_NAME', 'mistral')
                default_size = getattr(llm_config, 'MODEL_SIZE', '7b')
                model_name = f"{default_model}:{default_size}"
                logger.info(f"Using default model: {model_name}")

            # OPTIMIZATION 3: Quick model validation (cache this if possible)
            try:
                model_name = await ensure_model_loaded(model_name)
                logger.info(f"Model {model_name} loaded successfully")
            except Exception as model_load_error:
                logger.error(f"Failed to load model {model_name}: {str(model_load_error)}")
                yield f"data: {json.dumps({'error': f'Failed to load model: {str(model_load_error)}', 'message': 'Model loading failed'})}\n\n"
                return

            # OPTIMIZATION 4: Save user message first (don't wait for RAG)
            history = buffer_memory.get_current_chat_context(str(chat_id))
            next_order = len(history) + 1

            user_msg = ConversationHistory(
                conversation_id=chat_id,
                user_id=user_id,
                session_id=session_id,
                message_text=request.message_text,
                message_role="user",
                message_order=next_order,
                write_status="written"
            )
            db.add(user_msg)
            db.commit()
            logger.info(f"User message saved to database with order {next_order}")

            buffer_memory.update_buffer(str(chat_id), {"role": "user", "content": request.message_text})

            # OPTIMIZATION 5: Process RAG in parallel or skip if taking too long
            full_prompt = request.message_text  # Default fallback
            try:
                # Set a timeout for RAG processing
                rag_task = asyncio.create_task(
                    rag_processor.query_unified_rag(
                        request.message_text,
                        getattr(request, "rag_data", None),
                        model_name=model_name
                    )
                )
                # Wait max 2 seconds for RAG
                rag_context = await asyncio.wait_for(rag_task, timeout=2.0)
                full_prompt = PromptTemplate.create_unified_prompt(rag_context, request.message_text)
                logger.info("RAG context processed successfully")
            except asyncio.TimeoutError:
                logger.warning("RAG processing timed out, using message without context")
                rag_task.cancel()
            except Exception as rag_error:
                logger.error(f"RAG processing failed: {str(rag_error)}")
                logger.info("Falling back to user message without RAG context")

            # OPTIMIZATION 6: Start streaming immediately
            logger.info("Starting Ollama streaming response")
            message_id = str(uuid4())
            full_message = ""
            
            try:
                # OPTIMIZATION 7: Use async ollama client if available, or use thread pool
                response = ollama.chat(
                    model=model_name,
                    messages=[{"role": "user", "content": full_prompt}],
                    options=getattr(llm_config, 'LLM_OPTIONS', {}),
                    stream=True
                )

                # OPTIMIZATION 8: Remove artificial delays and batch small chunks
                chunk_buffer = ""
                chunk_count = 0
                
                for chunk in response:
                    content = chunk.get('message', {}).get('content', '')
                    if content:
                        full_message += content
                        chunk_buffer += content
                        chunk_count += 1
                        
                        # Send chunks in batches of 3 or when buffer reaches certain size
                        if chunk_count >= 3 or len(chunk_buffer) >= 50:
                            yield f"data: {json.dumps({'message_id': message_id, 'message_text': chunk_buffer, 'message_role': 'assistant'})}\n\n"
                            chunk_buffer = ""
                            chunk_count = 0
                            # REMOVED: await asyncio.sleep(0.01) - This was causing delays!

                # Send any remaining content
                if chunk_buffer:
                    yield f"data: {json.dumps({'message_id': message_id, 'message_text': chunk_buffer, 'message_role': 'assistant'})}\n\n"

                # OPTIMIZATION 9: Save to DB asynchronously after streaming
                asyncio.create_task(save_assistant_message_async(
                    db, chat_id, user_id, session_id, full_message, next_order + 1, metadata, request.message_text
                ))

                yield "data: [DONE]\n\n"

            except Exception as ollama_error:
                logger.error(f"Ollama streaming error: {str(ollama_error)}")
                logger.error(f"Traceback: {traceback.format_exc()}")
                yield f"data: {json.dumps({'error': f'Ollama error: {str(ollama_error)}', 'message': 'Failed to process message'})}\n\n"
                return

        except Exception as e:
            logger.error(f"Error in stream_response: {str(e)}")
            logger.error(f"Traceback: {traceback.format_exc()}")
            yield f"data: {json.dumps({'error': str(e), 'message': 'Failed to process message'})}\n\n"
            return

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
    
    user_id = user.user_id
    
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