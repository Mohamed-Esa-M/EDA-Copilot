from pydantic import BaseModel
from typing import Optional, Dict
from datetime import datetime

class NotificationStats(BaseModel):
    count: int
    mean_nW: float

class Notification(BaseModel):
    command: str
    generated_at: int
    stats: Optional[NotificationStats] = None
    raw: Optional[Dict] = None

    class Config:
        json_encoders = {
            datetime: lambda v: v.isoformat()
        }