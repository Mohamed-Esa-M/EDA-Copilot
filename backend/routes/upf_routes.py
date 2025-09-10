import os
import logging
import json
from uuid import uuid4
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse
import redis.asyncio as aioredis
from backend.config.llm_config import upf_config
from backend.services.upf_service import broadcast_progress
from backend.services.upf_graph import upf_app_graph
from backend.models.upf_models import StartRequest, ResumeRequest, GraphResponse, UPFGenerationState

router = APIRouter(prefix="/upf", tags=["upf"])

# Configure logging
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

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

@router.get("/progress", response_description="Stream UPF generation progress via SSE")
async def upf_progress():
    """Stream real-time progress updates for UPF generation via Server-Sent Events."""
    logger.info("Handling /upf/progress SSE request")
    async def event_generator():
        redis_client = aioredis.from_url(upf_config.REDIS_URL)
        pubsub = redis_client.pubsub()
        await pubsub.subscribe(upf_config.PROGRESS_CHANNEL)
        try:
            async for message in pubsub.listen():
                if message["type"] == "message":
                    data = message["data"].decode("utf-8")
                    logger.info(f"Sending UPF SSE message: {data}")
                    yield f"data: {data}\n\n"
        except Exception as e:
            logger.error(f"UPF SSE error: {str(e)}")
            yield f"data: {{'error': 'UPF SSE error: {str(e)}'}}\n\n"
        finally:
            logger.info("Closing UPF SSE pubsub connection")
            await pubsub.unsubscribe(upf_config.PROGRESS_CHANNEL)
            await redis_client.close()
    return StreamingResponse(event_generator(), media_type="text/event-stream")

async def run_upf_graph(input_state: dict, config: dict) -> GraphResponse:
    """Execute the UPF generation graph and return the response."""
    logger.info(f"Running UPF generation graph with config: {json.dumps(config, default=str)}")
    try:
        result = await upf_app_graph.ainvoke(input_state, config)
        state = upf_app_graph.get_state(config)
        thread_id = config["configurable"]["thread_id"]
        
        run_status = state.values.get("run_status", "finished")
        
        await broadcast_progress({
            "message": f"UPF generation graph state updated: run_status={run_status}",
            "thread_id": thread_id,
            "run_status": run_status
        })
        response = GraphResponse(
            thread_id=thread_id,
            run_status=run_status,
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
            "thread_id": config["configurable"]["thread_id"],
            "run_status": "error"
        })
        raise

@router.post("/generate", response_model=GraphResponse, response_description="Start UPF generation from an image")
async def generate_upf(request: StartRequest):
    """Start the UPF generation process from an image (URL or local path)."""
    logger.info(f"Starting UPF generation for image: {request.image_source}")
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
        "selected_version": "4.0",
        "timings": {},
        "run_status": "starting",
        "progress_log": [],
        "thread_id": thread_id
    }
    
    await broadcast_progress({
        "message": f"Starting UPF generation for image: {request.image_source}",
        "thread_id": thread_id,
        "run_status": "starting"
    })
    return await run_upf_graph(initial_state, config)

@router.post("/resume", response_model=GraphResponse, response_description="Resume UPF generation with version or fix choice")
async def resume_upf(request: ResumeRequest):
    """Resume a paused UPF generation process with a version selection or fix decision."""
    logger.info(f"Resuming UPF generation for thread_id: {request.thread_id}")
    config = {"configurable": {"thread_id": request.thread_id}}
    
    try:
        logger.info(f"Checking state for thread_id: {request.thread_id}")
        current_state = upf_app_graph.get_state(config)
        logger.info(f"Current state: {current_state}")
        logger.info(f"State values: {current_state.values if current_state else 'None'}")
        logger.info(f"State keys: {list(current_state.values.keys()) if current_state and current_state.values else 'None'}")
        
        if not current_state or not current_state.values:
            logger.warning(f"Invalid or expired thread_id: {request.thread_id}")
            new_thread_id = str(uuid4())
            logger.info(f"Generating new thread_id: {new_thread_id}")
            await broadcast_progress({
                "message": f"Session expired for thread_id {request.thread_id}. Restarting with new thread_id {new_thread_id}.",
                "thread_id": new_thread_id,
                "run_status": "restarted",
                "old_thread_id": request.thread_id
            })
            response = GraphResponse(
                thread_id=new_thread_id,
                run_status="restarted",
                extracted_text="",
                summary="",
                generated_upf="",
                issues="Session expired. Process restarted.",
                timings={},
                progress_log=[f"Restarted with new thread_id: {new_thread_id}"]
            )
            logger.info(f"Restart response: {json.dumps(response.dict(), default=str)}")
            return response
        
        update_values = {}
        if request.selected_version:
            update_values["selected_version"] = request.selected_version or "4.0"
            await broadcast_progress({
                "message": f"Resuming UPF generation with version: {update_values['selected_version']}",
                "thread_id": request.thread_id,
                "run_status": "resumed"
            })
        elif request.fix_choice:
            update_values["needs_fix"] = (request.fix_choice == "fix")
            update_values["fix_choice"] = request.fix_choice
            await broadcast_progress({
                "message": f"Resuming UPF generation with fix choice: {request.fix_choice}",
                "thread_id": request.thread_id,
                "run_status": "resumed"
            })
        
        if update_values:
            upf_app_graph.update_state(config, update_values)
        
        if request.fix_choice == "fix":
            await broadcast_progress({
                "message": "Starting UPF code fixes...",
                "thread_id": request.thread_id,
                "run_status": "fixing"
            })
        
        result = await upf_app_graph.ainvoke(None, config)
        
        final_state = upf_app_graph.get_state(config)
        combined_result = {**final_state.values, **(result or {})}
        
        response = GraphResponse(
            thread_id=request.thread_id,
            run_status=combined_result.get("run_status", "finished"),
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
            "thread_id": request.thread_id,
            "run_status": "error"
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