from sqlalchemy import Column, String, DateTime, Boolean, Integer, ForeignKey, Index
from sqlalchemy.dialects.postgresql import UUID, TEXT, JSONB, ARRAY
from sqlalchemy.sql import func
from .base import Base
import uuid
import logging

logger = logging.getLogger(__name__)

class ConversationMetadata(Base):
    __tablename__ = "conversation_metadata"
    
    metadata_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id = Column(UUID(as_uuid=True), ForeignKey('sessions.session_id', ondelete='CASCADE'), nullable=False)
    user_id = Column(UUID(as_uuid=True), ForeignKey('users.user_id', ondelete='CASCADE'), nullable=False)
    title = Column(String(200))
    description = Column(TEXT)
    is_shared = Column(Boolean, default=False)
    share_token = Column(String(100), unique=True)
    shared_at = Column(DateTime(timezone=True))
    message_count = Column(Integer, default=0)
    total_tokens = Column(Integer, default=0)
    last_summary = Column(TEXT)
    created_at = Column(DateTime(timezone=True), server_default=func.current_timestamp())
    updated_at = Column(DateTime(timezone=True), server_default=func.current_timestamp(), onupdate=func.current_timestamp())
    upf_message_count = Column(Integer, default=0)
    __table_args__ = (
        Index('idx_conversation_meta_user', 'user_id', 'updated_at', postgresql_ops={'updated_at': 'DESC'}),
        Index('idx_conversation_meta_shared', 'is_shared', postgresql_where=(is_shared == True)),
    )

    def __repr__(self):
        return f"<ConversationMetadata(metadata_id={self.metadata_id}, title={self.title})>"

logger.info("ConversationMetadata model loaded successfully")