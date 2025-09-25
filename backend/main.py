# main.py
import os
import sys
import logging
import logging.config
from datetime import datetime
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
import redis
import asyncio
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from backend.config.env_loader import load_environment
from backend.models.base import create_all_tables, test_database_connection
from backend.routes.auth_routes import router as auth_router
from backend.routes.chat_routes import chat_router, shared_chat_router
from backend.routes.upf_routes import router as upf_router
from backend.routes.file_routes import router as file_router
from backend.routes.terminal_routes import terminal_router
from backend.routes.notification_routes import notification_router
from backend.routes.graph_routes import router as graph_router
from backend.services.rag_processor import RAGProcessor
from backend.config.llm_config import upf_config
from backend.services.notification_service import notification_service

# Setup logging
def setup_logging():
    log_dir = os.getenv('LOG_DIR', os.path.expanduser('~/.co-pilot_logs'))
    Path(log_dir).mkdir(parents=True, exist_ok=True)
    log_file_name = f"{os.getenv('LOG_FILE_PREFIX', 'co-pilot_backend')}_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}.log"
    log_file_path = os.path.join(log_dir, log_file_name)
    logging_config = {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "standard": {
                "format": os.getenv('LOG_FORMAT', '%(asctime)s - %(name)s - %(levelname)s - %(message)s')
            },
        },
        "handlers": {
            "file": {
                "class": "logging.FileHandler",
                "formatter": "standard",
                "filename": log_file_path,
                "level": os.getenv('LOG_LEVEL', 'INFO').upper(),
                "encoding": "utf-8"
            },
            "console": {
                "class": "logging.StreamHandler",
                "formatter": "standard",
                "level": os.getenv('CONSOLE_LOG_LEVEL', 'INFO').upper()
            }
        },
        "root": {
            "handlers": ["file", "console"],
            "level": os.getenv('ROOT_LOG_LEVEL', 'INFO').upper(),
        },
    }
    logging.config.dictConfig(logging_config)
    return log_file_path

# Initialize logging
log_file_path = setup_logging()
logger = logging.getLogger(__name__)

# Explicitly set project root and adjust sys.path
project_root = str(Path(__file__).resolve().parent)
if project_root not in sys.path:
    sys.path.insert(0, project_root)
logger.info(f"Adjusted sys.path: {sys.path}")

# Load environment variables
load_environment()

# Log application startup
logger.info("Starting Copilot Authentication, Chat, and UPF API...")
logger.info(f"Log file created at: {log_file_path}")

# Create FastAPI app
app = FastAPI(
    title=os.getenv("APP_NAME", "Copilot API"),
    version=os.getenv("APP_VERSION", "1.0.0"),
    description=os.getenv("APP_DESCRIPTION", "Copilot Authentication, Session Management, Chat, and UPF Generation API"),
    docs_url="/docs",
    redoc_url="/redoc"
)

# Add CORS middleware
cors_origins = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
cors_credentials = os.getenv("CORS_ALLOW_CREDENTIALS", "True").lower() == "true"
cors_methods = os.getenv("CORS_ALLOW_METHODS", "GET,POST,PUT,DELETE,OPTIONS").split(",")
cors_headers = os.getenv("CORS_ALLOW_HEADERS", "*").split(",")
logger.info(f"CORS configuration - Origins: {cors_origins}, Credentials: {cors_credentials}, Methods: {cors_methods}, Headers: {cors_headers}")
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=cors_credentials,
    allow_methods=cors_methods,
    allow_headers=cors_headers,
)

# Add global OPTIONS handler
@app.options("/{path:path}")
async def handle_options():
    return JSONResponse(
        status_code=200,
        content={"message": "OK"},
        headers={
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "GET,POST,PUT,DELETE,OPTIONS",
            "Access-Control-Allow-Headers": "*",
            "Access-Control-Allow-Credentials": "true"
        }
    )

# Include routes
logger.info("Including authentication routes...")
app.include_router(auth_router)
logger.info("Including UPF routes...")
app.include_router(upf_router)
logger.info("Including chat routes...")
app.include_router(chat_router)
app.include_router(shared_chat_router)
logger.info("Including file routes...")
app.include_router(file_router)
logger.info("Including terminal routes...")
app.include_router(terminal_router)
logger.info("Including notification routes...")
app.include_router(notification_router)
logger.info("Including notification routes...")
app.include_router(graph_router)

# Initialize RAG processor
rag_processor = RAGProcessor()

# Test UPF Redis connection
def test_upf_redis_connection():
    try:
        client = redis.Redis.from_url(upf_config.REDIS_URL, decode_responses=True)
        client.ping()
        logger.info("UPF Redis connection successful")
        return True
    except redis.ConnectionError as e:
        logger.error(f"UPF Redis connection failed: {e}")
        return False

@app.on_event("startup")
async def startup_event():
    logger.info("Application startup sequence initiated")
    logger.info("Testing database connection...")
    if not test_database_connection():
        logger.error("Database connection failed - shutting down")
        raise HTTPException(status_code=500, detail="Database connection failed")
    logger.info("Creating database tables...")
    try:
        create_all_tables()
    except Exception as e:
        logger.error(f"Failed to create database tables: {e}")
        raise HTTPException(status_code=500, detail="Database setup failed")
    logger.info("Testing UPF Redis connection...")
    if not test_upf_redis_connection():
        logger.warning("UPF Redis connection failed. UPF features may be limited.")
    if not rag_processor.vector_store:
        logger.warning("RAG processor initialized without a valid vector store. Some features may be limited.")
    # Start notification service
    logger.info("Starting notification service...")
    await notification_service.start()
    logger.info("Application startup completed successfully")
    logger.info(f"{os.getenv('APP_NAME', 'Copilot API')} is ready!")

@app.on_event("shutdown")
async def shutdown_event():
    logger.info("Application shutdown initiated")
    # Stop notification service
    logger.info("Stopping notification service...")
    await notification_service.stop()
    logger.info("Application shutdown completed")

@app.get("/")
async def root():
    logger.debug("Root endpoint accessed")
    return {
        "message": f"{os.getenv('APP_NAME', 'Copilot API')} is running",
        "status": "healthy",
        "version": os.getenv("APP_VERSION", "1.0.0"),
        "environment": os.getenv("ENVIRONMENT", "development"),
        "timestamp": datetime.utcnow().isoformat()
    }

@app.get("/health")
async def health_check():
    logger.debug("Health check accessed")
    return {
        "status": "healthy",
        "app": os.getenv('APP_NAME', 'Copilot API'),
        "version": os.getenv('APP_VERSION', '1.0.1'),
        "environment": os.getenv('ENVIRONMENT', 'development'),
        "database": "connected" if test_database_connection() else "disconnected",
        "redis_vector_store": "connected" if rag_processor.vector_store else "disconnected",
        "upf_redis": "connected" if test_upf_redis_connection() else "disconnected",
        "notification_service": "running" if notification_service.running else "stopped",
        "timestamp": datetime.utcnow().isoformat(),
        "log_file": log_file_path
    }

if __name__ == "__main__":
    import uvicorn
    host = os.getenv("APP_HOST", "0.0.0.0")
    port = int(os.getenv("APP_PORT", 8000))
    debug = os.getenv("DEBUG", "False").lower() == "true"
    reload = os.getenv("RELOAD", str(debug)).lower() == "true"
    workers = int(os.getenv("WORKERS", 1))
    log_level = os.getenv("UVICORN_LOG_LEVEL", "info").lower()
    logger.info(f"Starting server on {host}:{port} (debug={debug}, reload={reload}, workers={workers})")
    uvicorn.run(
        "main:app" if reload else app,
        host=host,
        port=port,
        reload=reload,
        workers=workers if not reload else 1,
        log_level=log_level,
        access_log=os.getenv("ACCESS_LOG", "True").lower() == "true"
    )