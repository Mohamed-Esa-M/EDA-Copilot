from fastapi import APIRouter, UploadFile, File, HTTPException
from services.file_service import upload_file_to_minio
from models.file_models import FileUploadResponse
import logging

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/files", tags=["files"])

@router.post("/upload/{user_id}", response_model=FileUploadResponse)
async def upload_file(user_id: str, file: UploadFile = File(...)):
    """Upload a file for a specific user and return a downloadable link."""
    
    # These checks are mostly redundant since File(...) ensures file exists
    if not file.filename:
        raise HTTPException(status_code=400, detail="Filename is required")
    
    if file.size == 0:  # Better check for empty files
        raise HTTPException(status_code=400, detail="File is empty")
    
    try:
        logger.info(f"Processing file upload for user {user_id}: {file.filename}")
        file_metadata = await upload_file_to_minio(user_id, file)
        return FileUploadResponse(**file_metadata)
    except Exception as e:
        logger.error(f"Failed to upload file for user {user_id}: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to upload file: {str(e)}")

@router.get("/health")
async def file_service_health():
    """Health check for file service."""
    return {
        "status": "healthy",
        "service": "file_service",
        "message": "File upload service is operational"
    }