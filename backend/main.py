import os
import sys
import logging
import logging.config
from datetime import datetime
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.config.env_loader import load_environment
from backend.models.base import create_all_tables, test_database_connection
from backend.routes.auth_routes import router as auth_router

# Load environment variables first
load_environment()

# Setup logging directory and file
def setup_logging():
    """Setup logging with time and date-based naming convention"""
    log_dir = os.path.expanduser(os.getenv('LOG_DIR', '~/.co-pilot_logs'))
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

# Log application startup
logger.info("Starting Copilot Authentication API...")
logger.info(f"Log file created at: {log_file_path}")

# Create FastAPI app
app = FastAPI(
    title=os.getenv("APP_NAME", "Copilot Auth API"),
    version=os.getenv("APP_VERSION", "1.0.0"),
    description=os.getenv("APP_DESCRIPTION", "Copilot Authentication and Session Management API"),
    debug=None,
    docs_url=None,
    redoc_url=None
)

# Add CORS middleware
cors_origins = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")
cors_credentials = os.getenv("CORS_ALLOW_CREDENTIALS", "True").lower() == "true"
cors_methods = os.getenv("CORS_ALLOW_METHODS", "*").split(",")
cors_headers = os.getenv("CORS_ALLOW_HEADERS", "*").split(",")

logger.info(f"CORS configuration - Origins: {cors_origins}, Credentials: {cors_credentials}")

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=cors_credentials,
    allow_methods=cors_methods,
    allow_headers=cors_headers,
)

# Include routes
logger.info("Including authentication routes...")
app.include_router(auth_router)

@app.on_event("startup")
async def startup_event():
    """Application startup event"""
    logger.info("Application startup sequence initiated")
    
    # Test database connection
    logger.info("Testing database connection...")
    if not test_database_connection():
        logger.error("Database connection failed - shutting down")
        raise HTTPException(status_code=500, detail="Database connection failed")
    
    # Create database tables
    logger.info("Creating database tables...")
    try:
        create_all_tables()
    except Exception as e:
        logger.error(f"Failed to create database tables: {e}")
        raise HTTPException(status_code=500, detail="Database setup failed")
    
    logger.info("Application startup completed successfully")
    logger.info(f"{os.getenv('APP_NAME', 'Copilot Auth API')} is ready!")

@app.on_event("shutdown")
async def shutdown_event():
    """Application shutdown event"""
    logger.info("Application shutdown initiated")

@app.get("/")
async def root():
    """Root endpoint"""
    logger.debug("Root endpoint accessed")
    return {
        "message": f"{os.getenv('APP_NAME', 'Copilot Auth API')} is running",
        "status": "healthy",
        "version": os.getenv('APP_VERSION', '1.0.0'),
        "environment": os.getenv('ENVIRONMENT', 'development'),
        "timestamp": datetime.utcnow().isoformat()
    }

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    logger.debug("Health check accessed")
    return {
        "status": "healthy",
        "app": os.getenv('APP_NAME', 'Copilot Auth API'),
        "version": os.getenv('APP_VERSION', '1.0.0'),
        "environment": os.getenv('ENVIRONMENT', 'development'),
        "database": "connected" if test_database_connection() else "disconnected",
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