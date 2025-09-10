import os
from minio import Minio
from minio.error import S3Error
from fastapi import UploadFile
import logging
from datetime import datetime, timedelta
from typing import Dict, Any
from backend.config.env_loader import load_environment

logger = logging.getLogger(__name__)

load_environment()
# Load MinIO configuration from environment
minio_endpoint = os.getenv("MINIO_ENDPOINT", "localhost:9000")
minio_access_key = os.getenv("MINIO_ACCESS_KEY")
minio_secret_key = os.getenv("MINIO_SECRET_KEY")
minio_secure = os.getenv("MINIO_SECURE", "False").lower() == "true"

logger.info(f"MinIO Config - Endpoint: {minio_endpoint}")
logger.info(f"MinIO Config - Access Key: {'SET' if minio_access_key else 'NOT SET'}")
logger.info(f"MinIO Config - Secret Key: {'SET' if minio_secret_key else 'NOT SET'}")
logger.info(f"MinIO Config - Secure: {minio_secure}")

if not minio_access_key or not minio_secret_key:
    raise ValueError("MinIO credentials not provided. Set MINIO_ACCESS_KEY and MINIO_SECRET_KEY environment variables.")


# Initialize MinIO client
minio_client = Minio(
    minio_endpoint,
    access_key=minio_access_key,
    secret_key=minio_secret_key,
    secure=minio_secure
)

async def upload_file_to_minio(user_id: str, file: UploadFile) -> Dict[str, Any]:
    """Upload a file to a user-specific MinIO bucket and return file metadata."""
    bucket_name = f"user-{user_id}"
    
    # Create bucket if it doesn't exist
    try:
        if not minio_client.bucket_exists(bucket_name):
            minio_client.make_bucket(bucket_name)
            logger.info(f"Created MinIO bucket: {bucket_name}")
        else:
            logger.info(f"MinIO bucket exists: {bucket_name}")
    except S3Error as e:
        logger.error(f"Failed to create bucket {bucket_name}: {e}")
        raise
    
    # Get file content and size
    file_content = await file.read()
    file_size = len(file_content)
    
    # Determine file type and generate a unique filename with timestamp
    file_extension = os.path.splitext(file.filename)[1]
    timestamp = datetime.now()
    unique_filename = f"{timestamp.strftime('%Y%m%d_%H%M%S')}_{file.filename}"
    logger.info(f"Uploading file: {unique_filename} (type: {file.content_type}, size: {file_size} bytes)")
    
    # Upload file to MinIO
    try:
        from io import BytesIO
        minio_client.put_object(
            bucket_name,
            unique_filename,
            BytesIO(file_content),
            length=file_size,
            content_type=file.content_type
        )
        logger.info(f"Successfully uploaded {unique_filename} to {bucket_name}")
    except S3Error as e:
        logger.error(f"Failed to upload file {unique_filename}: {e}")
        raise
    
    # Generate presigned URL for downloading (expires in 7 days)
    try:
        download_link = minio_client.presigned_get_object(
            bucket_name,
            unique_filename,
            expires=timedelta(days=7)  # 7 days
        )
        logger.info(f"Generated download link: {download_link}")
        
        return {
            "download_link": download_link,
            "filename": unique_filename,
            "original_filename": file.filename,
            "file_size": file_size,
            "content_type": file.content_type,
            "upload_timestamp": timestamp,
            "bucket_name": bucket_name
        }
    except S3Error as e:
        logger.error(f"Failed to generate download link for {unique_filename}: {e}")
        raise