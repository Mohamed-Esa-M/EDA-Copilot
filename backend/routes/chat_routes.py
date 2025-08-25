from fastapi import APIRouter, Depends, HTTPException, Request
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
    GetChatMessagesResponse,
    ConversationSummary,
    ShareChatResponse,
    SharedChatResponse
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
import queue
import threading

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

async def save_assistant_message_async(
    db: Session,
    chat_id: UUID,
    user_id: UUID,
    session_id: UUID,
    full_message: str,
    message_order: int,
    metadata: ConversationMetadata,
    user_message_text: str,
):
    """Persist assistant reply + update metadata + buffer."""
    try:
        logger.info(f"Saving assistant message for chat_id: {chat_id}, order: {message_order}")
        assistant_msg = ConversationHistory(
            conversation_id=chat_id,
            user_id=user_id,
            session_id=session_id,
            message_text=full_message,
            message_role="assistant",
            message_order=message_order,
            write_status="written",
        )
        db.add(assistant_msg)

        metadata.message_count += 2
        metadata.total_tokens += len(user_message_text.split()) + len(full_message.split())
        metadata.updated_at = datetime.utcnow()
        db.commit()

        buffer_memory.update_buffer(str(chat_id), {"role": "assistant", "content": full_message})
        logger.info(f"Assistant message saved for chat_id: {chat_id}, order: {message_order}")
    except Exception as e:
        logger.error(f"Failed to save assistant message for chat_id {chat_id}: {str(e)}")
        logger.error(traceback.format_exc())
        raise

@chat_router.get("/models", response_model=List[dict])
async def get_available_models(
    session_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    session: DBSession = Depends(get_current_session),
):
    try:
        logger.info(f"Fetching available models for session_id: {session_id}")
        if session.session_id != session_id:
            raise HTTPException(status_code=403, detail="Session ID mismatch")

        models_response = await asyncio.to_thread(ollama.list)
        model_list = []
        models_data = []

        if hasattr(models_response, "models") and models_response.models:
            models_data = models_response.models
        elif isinstance(models_response, dict) and "models" in models_response:
            models_data = models_response["models"]
        elif isinstance(models_response, list):
            models_data = models_response

        for model in models_data:
            if isinstance(model, dict):
                model_name = model.get("model", model.get("name", ""))
                size = model.get("size", 0)
            else:
                model_name = getattr(model, "model", getattr(model, "name", ""))
                size = getattr(model, "size", 0)

            if not model_name:
                continue

            size_info = f" ({round(size / (1024**3), 1)}GB)" if size else ""
            base_name = model_name.split(":")[0]
            model_list.append(
                {
                    "id": base_name,
                    "name": f"{base_name.replace('-', ' ').title()}{size_info}",
                    "provider": "ollama",
                    "requiresApi": False,
                    "full_name": model_name,
                }
            )

        logger.info(f"Retrieved {len(model_list)} models")
        return model_list
    except Exception as e:
        logger.error(f"Failed to fetch models from Ollama: {str(e)}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Failed to fetch models: {str(e)}")

@chat_router.get("/history", response_model=List[ConversationSummary])
async def list_chat_history(
    session_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    session: DBSession = Depends(get_current_session),
):
    try:
        logger.info(f"Session ID: {session_id}")
        logger.info(f"DB Session: {db}")
        logger.info(f"User: {user}")
        logger.info(f"Session: {session}")
        logger.info(f"Getting chat history for user: {user.user_id}")
        if session.session_id != session_id:
            raise HTTPException(status_code=403, detail="Session ID mismatch")
        
        result = ChatService.list_chat_history(db, user)
        logger.info(f"Successfully retrieved {len(result)} chats")
        return result
        
    except Exception as e:
        logger.error(f"Error in list_chat_history: {str(e)}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=str(e))

@chat_router.post("", response_model=ChatResponse)
async def start_chat(
    session_id: UUID,
    request: StartChatRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    session: DBSession = Depends(get_current_session),
):
    try:
        logger.info(f"Starting new chat for session_id: {session_id}, user: {user.user_id}")
        if session.session_id != session_id:
            raise HTTPException(status_code=403, detail="Session ID mismatch")

        metadata = await ChatService.create_chat(db, session_id, user, request.dict(exclude_unset=True))
        logger.info(f"Created chat with metadata_id: {metadata.metadata_id}")
        return ChatResponse(
            chat_id=metadata.metadata_id,
            session_id=session_id,
            title=metadata.title,
            created_at=metadata.created_at,
        )
    except Exception as e:
        logger.error(f"Error starting chat: {str(e)}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=str(e))

@chat_router.post("/{chat_id}", response_model=None)
async def send_message(
    session_id: UUID,
    chat_id: UUID,
    request: SendMessageRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    session: DBSession = Depends(get_current_session),
    request_context: Request = None,
):
    try:
        logger.info(f"=== STREAM RESPONSE STARTED for chat_id: {chat_id}, session_id: {session_id}, user: {user.user_id} ===")
        if session.session_id != session_id:
            raise HTTPException(status_code=403, detail="Session ID mismatch")

        user_id = user.user_id

        async def stream_response():
            try:
                yield f"data: {json.dumps({'debug': 'Stream response started'})}\n\n"

                def get_metadata_sync():
                    try:
                        logger.info(f"Fetching metadata for chat_id: {chat_id}, user_id: {user_id}")
                        metadata = db.query(ConversationMetadata).filter(
                            ConversationMetadata.metadata_id == chat_id,
                            ConversationMetadata.user_id == user_id,
                        ).first()
                        logger.info(f"Metadata found: {metadata is not None}")
                        return metadata
                    except Exception as e:
                        logger.error(f"Error fetching metadata: {str(e)}")
                        raise

                metadata = await asyncio.to_thread(get_metadata_sync)
                if not metadata:
                    logger.error(f"Chat not found for chat_id: {chat_id}")
                    yield f"data: {json.dumps({'error': 'Chat not found'})}\n\n"
                    return

                if getattr(request, "model_name", None):
                    model_name = request.model_name
                else:
                    model_name = f"{getattr(llm_config, 'DEFAULT_MODEL_NAME', 'llama3')}:{getattr(llm_config, 'MODEL_SIZE', 'latest')}"

                try:
                    logger.info(f"Ensuring model is loaded: {model_name}")
                    model_name = await asyncio.wait_for(ensure_model_loaded(model_name), timeout=10.0)
                    logger.info(f"Model loaded successfully: {model_name}")
                except asyncio.TimeoutError:
                    logger.warning(f"Timeout loading model {model_name}. Assuming model exists.")
                    model_name = "gpt-oss:20b"
                except Exception as e:
                    logger.error(f"Model load failed: {str(e)}")
                    yield f"data: {json.dumps({'error': f'Model load failed: {str(e)}'})}\n\n"
                    return

                try:
                    logger.info(f"Testing model availability: {model_name}")
                    test_response = await asyncio.to_thread(lambda: ollama.generate(model=model_name, prompt="test", stream=False))
                    logger.info(f"Model test successful: {test_response.get('response', 'No response')}")
                except Exception as e:
                    logger.error(f"Model test failed: {str(e)}")
                    yield f"data: {json.dumps({'error': f'Model test failed: {str(e)}'})}\n\n"
                    return

                history = buffer_memory.get_current_chat_context(str(chat_id))
                next_order = len(history) + 1
                logger.info(f"Retrieved history with {len(history)} messages, next_order: {next_order}")

                user_msg = ConversationHistory(
                    conversation_id=chat_id,
                    user_id=user_id,
                    session_id=session_id,
                    message_text=request.message_text,
                    message_role="user",
                    message_order=next_order,
                    write_status="written",
                )
                
                def save_user_msg_sync():
                    try:
                        logger.info(f"Saving user message for chat_id: {chat_id}")
                        db.add(user_msg)
                        db.commit()
                    except Exception as e:
                        logger.error(f"Error saving user message: {str(e)}")
                        raise
                
                await asyncio.to_thread(save_user_msg_sync)
                logger.info(f"User message saved for chat_id: {chat_id}")

                buffer_memory.update_buffer(str(chat_id), {"role": "user", "content": request.message_text})

                full_prompt = request.message_text
                try:
                    logger.info("Starting RAG processing")
                    rag_task = asyncio.create_task(
                        rag_processor.query_unified_rag(
                            request.message_text, getattr(request, "rag_data", None), model_name=model_name
                        )
                    )
                    rag_context = await asyncio.wait_for(rag_task, timeout=2.0)
                    full_prompt = PromptTemplate.create_unified_prompt(rag_context, request.message_text)
                    logger.info("RAG processing completed")
                except Exception as e:
                    logger.warning(f"RAG processing failed: {str(e)}")
                    pass

                conversation_messages = []
                for msg in buffer_memory.get_current_chat_context(str(chat_id)):
                    role = msg.get("role") or msg.get("message_role") or "user"
                    content = msg.get("content") or msg.get("message_text") or ""
                    conversation_messages.append({"role": role, "content": content})

                conversation_messages.append({"role": "user", "content": full_prompt})
                logger.info(f"Conversation messages: {conversation_messages}")
                logger.info(f"LLM Options: {getattr(llm_config, 'LLM_OPTIONS', {})}")

                async def async_ollama_stream():
                    q = queue.Queue()

                    def producer():
                        try:
                            logger.info(f"Starting ollama.chat with model: {model_name}")
                            response = ollama.chat(
                                model=model_name,
                                messages=conversation_messages,
                                options=getattr(llm_config, "LLM_OPTIONS", {}),
                                stream=True,
                            )
                            logger.info(f"Ollama.chat returned iterator: {type(response)}")
                            for chunk in response:
                                logger.debug(f"Produced chunk: {chunk}")
                                q.put(chunk)
                            q.put(None)
                        except Exception as e:
                            logger.error(f"Ollama producer error: {str(e)}")
                            q.put(e)

                    thread = threading.Thread(target=producer)
                    thread.start()

                    loop = asyncio.get_running_loop()
                    while True:
                        try:
                            chunk = await loop.run_in_executor(None, lambda: q.get(timeout=10))
                            if chunk is None:
                                logger.info("Ollama stream completed")
                                break
                            if isinstance(chunk, Exception):
                                logger.error(f"Error in stream chunk: {str(chunk)}")
                                raise chunk
                            yield chunk
                        except queue.Empty:
                            logger.error("Ollama stream timed out waiting for chunks")
                            raise HTTPException(status_code=500, detail="Ollama stream timed out")
                        except Exception as e:
                            logger.error(f"Error in async_ollama_stream: {str(e)}")
                            raise

                    thread.join()

                message_id = str(uuid4())
                full_message = ""
                chunk_buffer = ""
                chunk_count = 0

                BATCH_CHUNKS = 8
                BATCH_CHARS = 200

                try:
                    async for chunk in async_ollama_stream():
                        content = chunk.get("message", {}).get("content", "")
                        if content:
                            full_message += content
                            chunk_buffer += content
                            chunk_count += 1
                            logger.debug(f"Processed chunk {chunk_count}: {content}")

                            if chunk_count >= BATCH_CHUNKS or len(chunk_buffer) >= BATCH_CHARS:
                                json_data = await asyncio.to_thread(json.dumps, {
                                    "message_id": message_id,
                                    "message_text": chunk_buffer,
                                    "message_role": "assistant",
                                })
                                yield f"data: {json_data}\n\n"
                                chunk_buffer, chunk_count = "", 0
                except asyncio.CancelledError:
                    logger.info(f"Stream cancelled by user for chat_id: {chat_id}")
                    # Save partial response before stopping
                    if full_message.strip():
                        asyncio.create_task(
                            save_assistant_message_async(
                                db, chat_id, user_id, session_id, full_message, next_order + 1, metadata, request.message_text
                            )
                        )
                    yield f"data: {json.dumps({'stopped': True, 'message': 'Response stopped by user'})}\n\n"
                    return

                if chunk_buffer:
                    json_data = await asyncio.to_thread(json.dumps, {
                        "message_id": message_id,
                        "message_text": chunk_buffer,
                        "message_role": "assistant",
                    })
                    yield f"data: {json_data}\n\n"
                    logger.info(f"Flushed residual chunk for message_id: {message_id}")

                asyncio.create_task(
                    save_assistant_message_async(
                        db, chat_id, user_id, session_id, full_message, next_order + 1, metadata, request.message_text
                    )
                )

                yield "data: [DONE]\n\n"
                logger.info(f"Stream response completed for chat_id: {chat_id}")

            except Exception as e:
                logger.error(f"Error in stream_response: {str(e)}")
                logger.error(traceback.format_exc())
                json_data = await asyncio.to_thread(json.dumps, {'error': {'message': str(e), 'type': type(e).__name__}})
                yield f"data: {json_data}\n\n"

        headers = {
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        }
        return StreamingResponse(stream_response(), media_type="text/event-stream", headers=headers)

    except Exception as e:
        logger.error(f"Error initializing send_message: {str(e)}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=str(e))

@chat_router.get("/{chat_id}", response_model=GetChatMessagesResponse)
async def get_chat_messages(
    session_id: UUID,
    chat_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    session: DBSession = Depends(get_current_session),
):
    try:
        logger.info(f"Session ID: {session_id}, Chat ID: {chat_id}")
        logger.info(f"DB Session: {db}")
        logger.info(f"User: {user}")
        logger.info(f"Session: {session}")
        if session.session_id != session_id:
            raise HTTPException(status_code=403, detail="Session ID mismatch")
        return ChatService.get_chat_messages(db, chat_id, session_id, user)
    except Exception as e:
        logger.error(f"Error in get_chat_messages endpoint: {str(e)}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=str(e))

@chat_router.post("/{chat_id}/share", response_model=ShareChatResponse)
async def share_chat(
    session_id: UUID,
    chat_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    session: DBSession = Depends(get_current_session),
):
    try:
        logger.info(f"Sharing chat for chat_id: {chat_id}, session_id: {session_id}")
        if session.session_id != session_id:
            raise HTTPException(status_code=403, detail="Session ID mismatch")
        return await ChatService.share_chat(db, chat_id, user)
    except Exception as e:
        logger.error(f"Error in share_chat: {str(e)}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=str(e))

@shared_chat_router.get("/shared/{share_token}", response_model=SharedChatResponse)
async def access_shared_chat(share_token: str, db: Session = Depends(get_db)):
    try:
        logger.info(f"Accessing shared chat with share_token: {share_token}")
        return ChatService.access_shared_chat(db, share_token)
    except Exception as e:
        logger.error(f"Error in access_shared_chat: {str(e)}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=str(e))