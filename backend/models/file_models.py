from pydantic import BaseModel

class FileUploadResponse(BaseModel):
    """Response model for file upload, containing the download link."""
    download_link: str