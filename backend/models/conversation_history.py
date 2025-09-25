from sqlalchemy import Column, String, DateTime, Boolean, Integer, ForeignKey, Index, CheckConstraint
from sqlalchemy.dialects.postgresql import UUID, JSONB, TEXT
from sqlalchemy.sql import func, text
from .base import Base
import uuid
import logging

logger = logging.getLogger(__name__)

class ConversationHistory(Base):
    __tablename__ = "conversation_history"
    
    message_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id = Column(UUID(as_uuid=True), ForeignKey('conversation_metadata.metadata_id', ondelete='CASCADE'), nullable=False)
    user_id = Column(UUID(as_uuid=True), ForeignKey('users.user_id', ondelete='CASCADE'), nullable=False)
    session_id = Column(UUID(as_uuid=True), ForeignKey('sessions.session_id', ondelete='CASCADE'), nullable=False)
    message_text = Column(TEXT, nullable=False)
    message_role = Column(String(20), nullable=False)
    message_order = Column(Integer, nullable=False)
    buffer_data = Column(JSONB)
    created_at = Column(DateTime(timezone=True), server_default=func.current_timestamp())
    last_active = Column(DateTime(timezone=True), server_default=func.current_timestamp())
    is_active = Column(Boolean, default=True)
    write_status = Column(String(20), default='pending')
    retry_count = Column(Integer, default=0)
    last_retry_at = Column(DateTime(timezone=True))
    partition_key = Column(Integer, nullable=False, server_default=text("EXTRACT(EPOCH FROM CURRENT_TIMESTAMP)::INTEGER / 86400"))
    # New UPF-specific columns
    message_type = Column(String(50), default='chat')  # e.g., 'chat', 'upf_agent'
    upf_stage = Column(String(50))  # e.g., 'extract_and_plan', 'code_generation'
    upf_data = Column(JSONB)  # JSON for stage-specific data (e.g., {'extracted_text': '...', 'summary': '...'})
    is_streaming = Column(Boolean, default=False)  # Flag for streaming messages
    # Optional: Dedicated field for generated UPF code (for easy querying)
    # upf_generated_code = Column(TEXT, nullable=True)  # Add via migration if needed

    __table_args__ = (
        CheckConstraint(message_role.in_(['user', 'assistant', 'system']), name='valid_message_role'),
        CheckConstraint(write_status.in_(['pending', 'written', 'failed']), name='valid_write_status'),
        CheckConstraint(message_type.in_(['chat', 'upf_agent', 'other']), name='valid_message_type'),  # Constraint for message_type
        Index('idx_conversation_session_active', 'session_id', 'is_active', 'message_order', postgresql_where=(is_active == True)),
        Index('idx_conversation_user_recent', 'user_id', 'last_active', postgresql_ops={'last_active': 'DESC'}, postgresql_where=(is_active == True)),
        Index('idx_conversation_retry', 'write_status', 'retry_count', 'created_at', postgresql_where=write_status.in_(['pending', 'failed'])),
        # Optional: Index for UPF queries
        Index('idx_conversation_upf', 'conversation_id', 'message_type', 'upf_stage', postgresql_where=(message_type == 'upf_agent')),
    )

    def __repr__(self):
        return f"<ConversationHistory(message_id={self.message_id}, conversation_id={self.conversation_id})>"

logger.info("ConversationHistory model loaded successfully")