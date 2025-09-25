import os
import logging
import json
from uuid import uuid4, UUID  # Added UUID for validation
from fastapi import APIRouter, Request, HTTPException, Query  # Added Query
from fastapi.responses import StreamingResponse, JSONResponse  # Added for SSE and exception handler
from sqlalchemy.orm import sessionmaker
from backend.models.base import engine
from backend.models.conversation_metadata import ConversationMetadata
from backend.models.conversation_history import ConversationHistory
from backend.config.llm_config import upf_config
from backend.services.upf_service import broadcast_progress
from backend.services.upf_graph import upf_app_graph
from backend.models.upf_models import StartRequest, ResumeRequest, GraphResponse, UPFGenerationState
from sqlalchemy import func
import asyncio
import redis.asyncio as aioredis  # Added for SSE Redis integration
from typing import AsyncGenerator  # Added for SSE generator typing
from backend.services.upf_service import upf_rag_search
from pydantic import BaseModel
router = APIRouter(prefix="/upf", tags=["upf"])

# Configure logging
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# DB session maker
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Custom exception handler
async def custom_exception_handler(request: Request, exc: Exception):
    logger.error(f"UPF endpoint error: {request.method} {request.url} - {str(exc)}")
    return JSONResponse(
        status_code=500,
        content={"detail": f"UPF Generation Error: {str(exc)}"},
        headers={
            "Access-Control-Allow-Origin": request.headers.get("origin", os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")),
            "Access-Control-Allow-Credentials": os.getenv("CORS_ALLOW_CREDENTIALS", "True").lower() == "true",
            "Access-Control-Allow-Methods": os.getenv("CORS_ALLOW_METHODS", "*"),
            "Access-Control-Allow-Headers": os.getenv("CORS_ALLOW_HEADERS", "*"),
        },
    )

async def run_upf_graph(input_state: dict, config: dict) -> GraphResponse:
    """Execute the UPF generation graph and return the response."""
    logger.info(f"Running UPF generation graph with config: {json.dumps(config, default=str)}")
    try:
        result = await upf_app_graph.ainvoke(input_state, config)
        state = upf_app_graph.get_state(config)
        thread_id = config["configurable"]["thread_id"]
        conversation_id = input_state["conversation_id"]
        
        run_status = state.values.get("run_status", "finished")
        
        await broadcast_progress({
            "message": f"UPF generation graph state updated: run_status={run_status}",
            "conversation_id": conversation_id,
            "thread_id": thread_id,
            "run_status": run_status,
            "message_type": "upf_agent"
        })
        response = GraphResponse(
            thread_id=thread_id,
            conversation_id=conversation_id,
            run_status=run_status,
            current_stage=state.values.get("current_stage"),
            extracted_text=state.values.get("extracted_text"),
            summary=state.values.get("summary"),
            generated_upf=state.values.get("generated_upf"),
            issues=state.values.get("issues"),
            timings=state.values.get("timings"),
            progress_log=state.values.get("progress_log")
        )
        logger.info(f"GraphResponse: {json.dumps(response.dict(), default=str)}")
        return response
    except Exception as e:
        logger.error(f"UPF generation graph execution error: {str(e)}")
        await broadcast_progress({
            "message": f"UPF generation graph error: {str(e)}",
            "conversation_id": input_state["conversation_id"],
            "thread_id": config["configurable"]["thread_id"],
            "run_status": "error",
            "message_type": "upf_error"
        })
        raise

@router.post("/generate", response_model=GraphResponse, response_description="Start UPF generation from an image")
async def generate_upf(request: StartRequest):
    logger.info(f"Starting UPF generation for image: {request.image_source}, conversation_id: {request.conversation_id}")
    
    # Validate conversation_id
    def validate_conversation():
        with SessionLocal() as db:
            metadata = db.query(ConversationMetadata).filter(
                ConversationMetadata.metadata_id == str(request.conversation_id)  # Convert to string
            ).first()
            if not metadata:
                logger.error(f"Conversation ID {request.conversation_id} not found")
                raise HTTPException(status_code=404, detail="Conversation not found")
    await asyncio.to_thread(validate_conversation)
    
    thread_id = str(uuid4())
    config = {"configurable": {"thread_id": thread_id}}
    initial_state = {
        "messages": [],
        "image_source": request.image_source,
        "extracted_text": "",
        "summary": "",
        "rag_context": "",
        "generated_upf": "",
        "issues": "",
        "needs_fix": False,
        "current_stage": "starting",
        "model_name": request.model_name or upf_config.DEFAULT_MODEL_NAME,
        "selected_version": None,
        "timings": {},
        "run_status": "starting",
        "progress_log": [],
        "thread_id": thread_id,
        "conversation_id": str(request.conversation_id)  # Convert to string
    }
    
    await broadcast_progress({
        "message": f"Starting UPF generation for image: {request.image_source}",
        "conversation_id": str(request.conversation_id),  # Convert to string
        "thread_id": thread_id,
        "run_status": "starting",
        "message_type": "upf_agent"
    })
    
    # Run the graph
    response = await run_upf_graph(initial_state, config)
    
    # Store thread_id in ConversationHistory
    try:
        with SessionLocal() as db:
            # Get conversation metadata to fetch user_id and session_id
            metadata = db.query(ConversationMetadata).filter(
                ConversationMetadata.metadata_id == str(request.conversation_id)
            ).first()
            if not metadata:
                raise ValueError(f"Conversation metadata not found for ID: {request.conversation_id}")
            
            # Calculate next message_order
            max_order = db.query(func.max(ConversationHistory.message_order)).filter(
                ConversationHistory.conversation_id == str(request.conversation_id)
            ).scalar() or 0
            next_order = max_order + 1
            
            upf_data = {
                "thread_id": thread_id,
                "run_status": response.run_status,
                "stage": response.current_stage or "starting"
            }
            
            history_entry = ConversationHistory(
                conversation_id=str(request.conversation_id),
                user_id=metadata.user_id,
                session_id=metadata.session_id,
                message_text=f"Started UPF generation for thread_id: {thread_id}",
                message_role="system",
                message_order=next_order,
                message_type="upf_agent",
                upf_stage="starting",
                upf_data=upf_data,
                is_streaming=True
            )
            db.add(history_entry)
            db.commit()
            db.refresh(history_entry)
            logger.info(
                f"Saved thread_id {thread_id} to ConversationHistory for conversation_id {request.conversation_id}. "
                f"Stored upf_data: {json.dumps(upf_data, default=str)}"
            )
    except Exception as e:
        logger.error(f"Failed to save to ConversationHistory: {str(e)}")
        await broadcast_progress({
            "message": f"Error saving to ConversationHistory: {str(e)}",
            "conversation_id": str(request.conversation_id),  # Convert to string
            "thread_id": thread_id,
            "run_status": "error",
            "message_type": "upf_error"
        })
        raise HTTPException(status_code=500, detail=f"Failed to save thread data: {str(e)}")
    
    return response

@router.post("/resume", response_model=GraphResponse, response_description="Resume UPF generation with version or fix choice")
async def resume_upf(request: ResumeRequest):
    # Validate conversation_id and thread_id (moved comment here)
    """Resume a paused UPF generation process with a version selection or fix decision."""
    logger.info(f"Resume request received: {request.dict()}")
    logger.info(f"Request field types - thread_id: {type(request.thread_id)}, "
                f"conversation_id: {type(request.conversation_id)}, "
                f"selected_version: {type(request.selected_version)}, "
                f"fix_choice: {type(request.fix_choice)}")
    
    logger.info(f"Resuming UPF generation for thread_id: {request.thread_id}, conversation_id: {request.conversation_id}")
    
    async def validate_conversation_and_thread():
        with SessionLocal() as db:
            metadata = db.query(ConversationMetadata).filter(
                ConversationMetadata.metadata_id == str(request.conversation_id)  # Convert to string
            ).first()
            if not metadata:
                logger.error(f"Conversation ID {request.conversation_id} not found")
                raise HTTPException(status_code=404, detail="Conversation not found")

            # Primary: Query thread_id in upf_data JSONB field
            message = db.query(ConversationHistory).filter(
                ConversationHistory.conversation_id == str(request.conversation_id),  # Convert to string
                ConversationHistory.message_type == 'upf_agent',  # Filter for UPF messages
                ConversationHistory.upf_data['thread_id'].astext == str(request.thread_id)  # JSON query
            ).first()

            # Fallback: Search in message_text if JSON query fails
            if not message:
                message = db.query(ConversationHistory).filter(
                    ConversationHistory.conversation_id == str(request.conversation_id),  # Convert to string
                    ConversationHistory.message_type == 'upf_agent',  # Filter for UPF messages
                    ConversationHistory.message_text.contains(str(request.thread_id))  # Text search fallback
                ).first()

            if not message:
                # Log available UPF messages for debugging
                all_upf_messages = db.query(ConversationHistory).filter(
                    ConversationHistory.conversation_id == str(request.conversation_id),  # Convert to string
                    ConversationHistory.message_type == 'upf_agent'
                ).all()
                upf_details = [(str(m.message_id), m.upf_data, m.message_text[:50] + '...' if m.message_text else '') for m in all_upf_messages]
                logger.error(
                    f"Thread ID {request.thread_id} not found for conversation ID {request.conversation_id}. "
                    f"Available UPF messages: {upf_details}"
                )
                raise HTTPException(status_code=404, detail="Thread not found in conversation")
            
            logger.info(f"Found thread ID {request.thread_id} in conversation ID {request.conversation_id} via message {message.message_id}")
            return message
    
    # Await the validation function
    await validate_conversation_and_thread()
    
    config = {"configurable": {"thread_id": str(request.thread_id)}}  # Convert to string
    
    try:
        current_state = upf_app_graph.get_state(config)
        if not current_state or not current_state.values:
            logger.warning(f"Invalid or expired thread_id: {request.thread_id}")
            new_thread_id = str(uuid4())
            await broadcast_progress({
                "message": f"Session expired for thread_id {request.thread_id}. Restarting with new thread_id {new_thread_id}.",
                "conversation_id": str(request.conversation_id),  # Convert to string
                "thread_id": new_thread_id,
                "run_status": "restarted",
                "old_thread_id": str(request.thread_id),  # Convert to string
                "message_type": "upf_error"
            })
            return GraphResponse(
                thread_id=new_thread_id,
                conversation_id=str(request.conversation_id),  # Convert to string
                run_status="restarted",
                current_stage="restarted",  # Add for consistency
                extracted_text="",
                summary="",
                generated_upf="",
                issues="Session expired. Process restarted.",
                timings={},
                progress_log=[f"Restarted with new thread_id: {new_thread_id}"]
            )
        
        update_values = {}
        if request.selected_version:
            update_values["selected_version"] = request.selected_version or "2.1"
            await broadcast_progress({
                "message": f"Resuming UPF generation with version: {update_values['selected_version']}",
                "conversation_id": str(request.conversation_id),  # Convert to string
                "thread_id": str(request.thread_id),  # Convert to string
                "run_status": "resumed",
                "message_type": "upf_agent"
            })
        elif request.fix_choice:
            update_values["needs_fix"] = (request.fix_choice == "fix")
            update_values["fix_choice"] = request.fix_choice
            await broadcast_progress({
                "message": f"Resuming UPF generation with fix choice: {request.fix_choice}",
                "conversation_id": str(request.conversation_id),  # Convert to string
                "thread_id": str(request.thread_id),  # Convert to string
                "run_status": "resumed",
                "message_type": "upf_agent"
            })
        
        if update_values:
            upf_app_graph.update_state(config, update_values)
        
        if request.fix_choice == "fix":
            await broadcast_progress({
                "message": "Starting UPF code fixes...",
                "conversation_id": str(request.conversation_id),  # Convert to string
                "thread_id": str(request.thread_id),  # Convert to string
                "run_status": "fixing",
                "message_type": "upf_agent"
            })
        
        result = await upf_app_graph.ainvoke(None, config)
        final_state = upf_app_graph.get_state(config)
        combined_result = {**final_state.values, **(result or {})}
        
        response = GraphResponse(
            thread_id=str(request.thread_id),  # Convert to string
            conversation_id=str(request.conversation_id),  # Convert to string
            run_status=combined_result.get("run_status", "finished"),
            current_stage=combined_result.get("current_stage"),  # From combined state
            extracted_text=combined_result.get("extracted_text"),
            summary=combined_result.get("summary"),
            generated_upf=combined_result.get("generated_upf"),
            issues=combined_result.get("issues"),
            timings=combined_result.get("timings"),
            progress_log=combined_result.get("progress_log", [])
        )
        logger.info(f"Resume response: {json.dumps(response.dict(), default=str)}")
        return response
    except Exception as e:
        logger.error(f"UPF resume error: {str(e)}")
        await broadcast_progress({
            "message": f"UPF resume error: {str(e)}",
            "conversation_id": str(request.conversation_id),  # Convert to string
            "thread_id": str(request.thread_id),  # Convert to string
            "run_status": "error",
            "message_type": "upf_error"
        })
        raise


@router.get("/", response_description="UPF Generator API root endpoint")
async def upf_root():
    """Root endpoint for the UPF Generator API."""
    logger.debug("UPF root endpoint accessed")
    return {
        "message": "UPF Generator API is running. Use /docs for Swagger UI.",
        "status": "healthy",
        "version": os.getenv("APP_VERSION", "1.0.0"),
        "environment": os.getenv("ENVIRONMENT", "development")
    }


@router.get("/progress")
async def upf_progress_stream(
    conversation_id: str = Query(..., description="Conversation ID to subscribe to progress updates"),
    request: Request = None
):
    """Server-sent events endpoint for UPF progress updates.
    
    Subscribes to the Redis channel for the specific conversation_id.
    Broadcasts real-time progress from UPF generation (via broadcast_progress).
    """
    logger.info(f"SSE connection requested for conversation_id: {conversation_id}")
    
    # Validate conversation_id (optional, but good practice)
    try:
        UUID(conversation_id)  # Ensures it's a valid UUID string
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid conversation_id format (must be UUID)")
    
    async def event_generator() -> AsyncGenerator[str, None]:
        redis_client = None
        pubsub = None
        try:
            # Connect to Redis using your config
            redis_client = aioredis.from_url(upf_config.REDIS_URL)
            channel = f"chat_progress_{conversation_id}"  # Matches your broadcast_progress channel naming
            
            pubsub = redis_client.pubsub()
            await pubsub.subscribe(channel)
            logger.info(f"SSE subscribed to Redis channel: {channel}")
            
            # Send initial connection message
            yield f"data: {json.dumps({'type': 'connected', 'channel': channel})}\n\n"
            
            async for message in pubsub.listen():
                if message['type'] == 'message':
                    try:
                        # Parse the JSON message from broadcast_progress
                        data = json.loads(message['data'])
                        # Ensure it includes conversation_id for filtering (already in your broadcasts)
                        if data.get('conversation_id') == conversation_id:
                            yield f"data: {json.dumps(data)}\n\n"
                            logger.debug(f"SSE sent progress: {data.get('message', 'Unnamed event')[:50]}...")
                    except json.JSONDecodeError:
                        logger.warning(f"Non-JSON message received: {message['data']}")
                        yield f"data: {json.dumps({'type': 'raw_message', 'content': message['data']})}\n\n"
                elif message['type'] == 'disconnect':
                    logger.info(f"SSE disconnected from channel: {channel}")
                    break
                
                # Heartbeat every 30 seconds (non-blocking, via timeout in listen())
                # Note: listen() has built-in timeout handling; adjust if needed
                
        except asyncio.CancelledError:
            logger.info(f"SSE connection cancelled for conversation_id: {conversation_id}")
        except Exception as e:
            logger.error(f"SSE error for conversation_id {conversation_id}: {str(e)}")
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"
        finally:
            if pubsub:
                await pubsub.unsubscribe(channel)
            if redis_client:
                await redis_client.close()
            logger.info(f"SSE connection closed for conversation_id: {conversation_id}")
    
    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "Cache-Control",
            "X-Accel-Buffering": "no",  # Disable nginx buffering if used
        }
    )


@router.get("/result", response_description="Get UPF generation result by thread ID")
async def get_upf_result(thread_id: str, conversation_id: str):
    """Fetch the latest UPF generation result from ConversationHistory."""
    logger.info(f"Fetching UPF result for thread_id: {thread_id}, conversation_id: {conversation_id}")
    
    try:
        with SessionLocal() as db:
            # Query the latest UPF message for this thread/conversation
            message = db.query(ConversationHistory).filter(
                ConversationHistory.conversation_id == conversation_id,
                ConversationHistory.message_type == 'upf_agent',
                ConversationHistory.upf_data['thread_id'].astext == thread_id
            ).order_by(ConversationHistory.message_order.desc()).first()
            
            if not message:
                logger.error(f"No UPF result found for thread_id: {thread_id}, conversation_id: {conversation_id}")
                raise HTTPException(status_code=404, detail="UPF result not found")
            
            # Extract upf_data
            upf_data = message.upf_data
            result = {
                "upf_code": upf_data.get("generated_upf", ""),
                "summary": upf_data.get("summary", ""),
                "issues": upf_data.get("issues", ""),
                "stage": upf_data.get("stage", "completed"),
                "run_status": upf_data.get("run_status", "finished"),
                "message_text": message.message_text,
            }
            
            logger.info(f"UPF result fetched: {json.dumps(result, default=str)}")
            return result
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching UPF result: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to fetch UPF result: {str(e)}")

class RAGTestRequest(BaseModel):
    query: str
    k: int = 15
    conversation_id: str = None
    thread_id: str = None

@router.post("/test/rag")
async def test_rag(request: RAGTestRequest):
    logger.info(f"Testing RAG with query: {request.query}, k={request.k}, conversation_id={request.conversation_id}, thread_id={request.thread_id}")
    try:
        # Invoke upf_rag_search as a LangChain Tool with a dictionary input
        result = await upf_rag_search.ainvoke({
            "query": request.query,
            "k": request.k,
            "conversation_id": request.conversation_id,
            "thread_id": request.thread_id
        })
        return {"status": "success", "context": result}
    except Exception as e:
        logger.error(f"RAG test error: {str(e)}")
        raise HTTPException(status_code=500, detail=f"RAG test failed: {str(e)}")