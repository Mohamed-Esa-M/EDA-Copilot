import os
import logging
import json
import asyncio  # Added missing import
from uuid import uuid4, UUID
from threading import Lock
from fastapi import APIRouter, Request, HTTPException, Query, Depends
from fastapi.responses import StreamingResponse, JSONResponse
from sqlalchemy.orm import sessionmaker, Session  # Added Session import
from sqlalchemy import func
from backend.models.base import engine, get_db
from backend.models.conversation_metadata import ConversationMetadata
from backend.models.conversation_history import ConversationHistory
from backend.config.llm_config import upf_config
from backend.services.upf_service import UPFChatGPTLLM, upf_rag_search, broadcast_progress
from backend.services.upf_graph import upf_app_graph
from backend.models.upf_models import StartRequest, ResumeRequest, GraphResponse, UPFGenerationState
from backend.models.users import User
from backend.services.auth_service import get_current_user, get_current_session
from backend.services.conversation_buffer_memory import ConversationBufferMemory
from backend.services.notification_service import notification_service
from backend.routes.upf_routes import save_assistant_message_async
import redis.asyncio as aioredis
from typing import AsyncGenerator, Optional
from langchain.schema import SystemMessage, HumanMessage
from pydantic import BaseModel, Field
from datetime import datetime

# Router definition - ADD THIS LINE
router = APIRouter(prefix="/graph", tags=["graph"])

# Existing logger, SessionLocal, buffer_memory, save_assistant_message_async, and other routes remain unchanged
# You'll need to define these variables as well if they're missing:
logger = logging.getLogger(__name__)
buffer_memory = ConversationBufferMemory()  # Adjust based on your actual implementation

# Existing ChatRequest model (unchanged)
class ChatRequest(BaseModel):
    query: str
    conversation_id: Optional[str] = None
    thread_id: Optional[str] = None
    model_name: Optional[str] = None
    use_violation_logs: bool = False

# Improved Pydantic model for graph chat request with validation
class GraphChatRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=10000, description="User query for graph analysis")
    conversation_id: Optional[str] = Field(None, description="Existing conversation ID")  # Keep as string
    thread_id: Optional[str] = Field(None, description="Thread ID for tracking")  # Keep as string
    model_name: Optional[str] = Field(None, description="LLM model name to use")
    graph_data: list[dict] = Field(default_factory=list, description="Array of graph data dictionaries")
    
    class Config:
        json_schema_extra = {
            "example": {
                "query": "Analyze the network performance metrics",
                "conversation_id": "optional-conversation-id",
                "thread_id": "optional-thread-id", 
                "graph_data": [
                    {
                        "type": "network",
                        "command": "ping",
                        "stats": {"latency": 25.3, "packet_loss": 0.1}
                    }
                ]
            }
        }

@router.post("/analysis", response_description="Chat with RAG for graph-related queries with graph data analysis")
async def graph_chat_with_rag(
    request: GraphChatRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    request_context: Request = None
):
    """Handle a text query with RAG and stream a response, analyzing provided graph data."""
    logger.info(f"=== GRAPH CHAT RESPONSE STARTED for query: '{request.query[:50]}...', conversation_id: {request.conversation_id}, user: {user.user_id} ===")

    # Generate or validate conversation_id
    conversation_id = str(request.conversation_id or uuid4())
    model_name = request.model_name or upf_config.DEFAULT_MODEL_NAME
    user_id = user.user_id
    print(request.graph_data)

    # Validate or create conversation metadata
    def get_metadata_sync():
        try:
            logger.info(f"Fetching metadata for conversation_id: {conversation_id}, user_id: {user_id}")
            metadata = db.query(ConversationMetadata).filter(
                ConversationMetadata.metadata_id == conversation_id,
                ConversationMetadata.user_id == user_id
            ).first()
            if not metadata and request.conversation_id:
                logger.error(f"Conversation ID {conversation_id} not found")
                raise HTTPException(status_code=404, detail="Conversation not found")
            elif not metadata:
                metadata = ConversationMetadata(
                    metadata_id=conversation_id,
                    user_id=user_id,
                    session_id=str(uuid4()),
                    title="Graph Chat",
                    message_count=0,
                    total_tokens=0
                )
                db.add(metadata)
                db.commit()
                db.refresh(metadata)
                logger.info(f"Created new conversation metadata: {conversation_id}")
            return metadata
        except Exception as e:
            logger.error(f"Error fetching/creating metadata: {str(e)}")
            raise

    try:
        metadata = await asyncio.to_thread(get_metadata_sync)
    except Exception as e:
        logger.error(f"Failed to fetch metadata: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to fetch conversation metadata: {str(e)}")

    async def stream_response():
        try:
            yield f"data: {json.dumps({'debug': 'Graph chat response started', 'conversation_id': conversation_id})}\n\n"

            # Save user message
            next_order = db.query(func.max(ConversationHistory.message_order)).filter(
                ConversationHistory.conversation_id == conversation_id
            ).scalar() or 0
            next_order += 1

            user_msg = ConversationHistory(
                conversation_id=conversation_id,
                user_id=user_id,
                session_id=metadata.session_id,
                message_text=request.query,
                message_role="user",
                message_order=next_order,
                message_type="chat",
                upf_data={"stage": "query", "thread_id": request.thread_id},
                write_status="written",
                is_streaming=False
            )

            def save_user_msg_sync():
                try:
                    logger.info(f"Saving user message for conversation_id: {conversation_id}")
                    db.add(user_msg)
                    db.commit()
                except Exception as e:
                    logger.error(f"Error saving user message: {str(e)}")
                    raise

            await asyncio.to_thread(save_user_msg_sync)
            logger.info(f"User message saved for conversation_id: {conversation_id}")
            buffer_memory.update_buffer(conversation_id, {"role": "user", "content": request.query})
            history = buffer_memory.get_current_chat_context(conversation_id)
            logger.info(f"Retrieved chat history for conversation_id {conversation_id}: {json.dumps(history, default=str)}")

            # Perform RAG search
            conversation_messages = []
            for msg in history:
                role = msg.get("role") or msg.get("message_role") or "user"
                content = msg.get("content") or msg.get("message_text") or ""
                conversation_messages.append({"role": role, "content": content})
            logger.info(f"Formatted conversation messages for prompt: {json.dumps(conversation_messages, default=str)}")
            try:
                rag_result = await upf_rag_search.ainvoke({
                    "query": request.query,
                    "k": 5,
                    "conversation_id": conversation_id,
                    "thread_id": request.thread_id
                })
            except Exception as e:
                logger.error(f"RAG search error: {str(e)}")
                await broadcast_progress({
                    "message": f"Graph chat: RAG search error: {str(e)}",
                    "conversation_id": conversation_id,
                    "message_type": "graph_error",
                    "stage": "rag_search",
                    "is_streaming": True
                })
                yield f"data: {json.dumps({'error': f'RAG search error: {str(e)}', 'conversation_id': conversation_id})}\n\n"
                return

            rag_context = rag_result if not rag_result.startswith("ERROR") else ""

            # Format graph data for prompt
            

            # Select prompt for graph data analysis
            llm = UPFChatGPTLLM(model=model_name)
            prompt = f"""You are a graph expert based on the provided data. Respond to the user query and perform data analysis on the provided graph data to provide insights or recommendations. Provide a clear, concise response.

Query: {request.query}
Graph Data: {request.graph_data}
additional Context: {rag_context}
Conversation History: {conversation_messages}"""

            full_message = ""
            chunk_buffer = ""
            chunk_count = 0
            BATCH_CHUNKS = 8
            BATCH_CHARS = 200
            message_id = str(uuid4())

            try:
                async for chunk in llm.stream(
                    [
                        SystemMessage(content="You are a graph expert. Provide clear, concise responses with data analysis based on the provided graph data."),
                        HumanMessage(content=prompt)
                    ],
                    conversation_id=conversation_id
                ):
                    content = chunk.content if hasattr(chunk, 'content') else ""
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
                                "conversation_id": conversation_id
                            })
                            yield f"data: {json_data}\n\n"
                            chunk_buffer, chunk_count = "", 0
            except asyncio.CancelledError:
                logger.info(f"Graph chat stream cancelled by user for conversation_id: {conversation_id}")
                if full_message.strip():
                    asyncio.create_task(
                        save_assistant_message_async(
                            db, conversation_id, user_id, metadata.session_id, full_message, next_order + 1, metadata, request.query
                        )
                    )
                yield f"data: {json.dumps({'stopped': True, 'message': 'Response stopped by user', 'conversation_id': conversation_id})}\n\n"
                return
            except Exception as e:
                logger.error(f"LLM stream error: {str(e)}")
                yield f"data: {json.dumps({'error': f'LLM stream error: {str(e)}', 'conversation_id': conversation_id})}\n\n"
                return

            if chunk_buffer:
                json_data = await asyncio.to_thread(json.dumps, {
                    "message_id": message_id,
                    "message_text": chunk_buffer,
                    "message_role": "assistant",
                    "conversation_id": conversation_id
                })
                yield f"data: {json_data}\n\n"
                logger.info(f"Flushed residual chunk for message_id: {message_id}")

            # Save assistant message
            if full_message.strip():
                await save_assistant_message_async(
                    db, conversation_id, user_id, metadata.session_id, full_message, next_order + 1, metadata, request.query
                )
                await broadcast_progress({
                    "message": f"Graph chat: Response generated: {full_message[:50]}...",
                    "conversation_id": conversation_id,
                    "message_type": "chat",
                    "stage": "generate_response",
                    "is_streaming": True
                })

            yield "data: [DONE]\n\n"
            logger.info(f"Graph chat response completed for conversation_id: {conversation_id}")

        except Exception as e:
            logger.error(f"Error in graph chat stream_response: {str(e)}")
            json_data = await asyncio.to_thread(json.dumps, {'error': {'message': str(e), 'type': type(e).__name__}, 'conversation_id': conversation_id})
            yield f"data: {json_data}\n\n"

    headers = {
        "Cache-Control": "no-cache, no-transform",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no",
        "Access-Control-Allow-Origin": request_context.headers.get("origin", os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")),
        "Access-Control-Allow-Credentials": os.getenv("CORS_ALLOW_CREDENTIALS", "true"),
        "Access-Control-Allow-Methods": os.getenv("CORS_ALLOW_METHODS", "*"),
        "Access-Control-Allow-Headers": os.getenv("CORS_ALLOW_HEADERS", "*")
    }
    return StreamingResponse(stream_response(), media_type="text/event-stream", headers=headers)