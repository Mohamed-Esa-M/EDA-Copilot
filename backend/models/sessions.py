from sqlalchemy import Column, String, DateTime, Boolean, ForeignKey, CheckConstraint, Index
from sqlalchemy.dialects.postgresql import UUID, JSONB, INET
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from .base import Base
import uuid
import logging

logger = logging.getLogger(__name__)

class Session(Base):
    __tablename__ = "sessions"
    
    session_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False)
    token = Column(String(500), nullable=False, unique=True)  # Increased length for JWT
    created_at = Column(DateTime(timezone=True), server_default=func.current_timestamp())
    expires_at = Column(DateTime(timezone=True), nullable=False)
    last_activity = Column(DateTime(timezone=True), server_default=func.current_timestamp())
    is_active = Column(Boolean, default=True)
    device_info = Column(JSONB, nullable=True)
    ip_address = Column(INET, nullable=True)
    session_type = Column(String(20), default='web', nullable=False)
    
    __table_args__ = (
        CheckConstraint("session_type IN ('web', 'cli', 'mobile')", name='check_session_type'),
        CheckConstraint("expires_at > created_at", name='valid_expires'),
    )
    
    # Relationships
    user = relationship("User", back_populates="sessions")

    def __repr__(self):
        return f"<Session(session_id={self.session_id}, user_id={self.user_id}, type={self.session_type})>"

# Create indexes as per schema
Index('idx_sessions_user_active', Session.user_id, Session.is_active,
      postgresql_where=(Session.is_active == True))
Index('idx_sessions_cleanup', Session.expires_at,
      postgresql_where=(Session.is_active == True))
Index('idx_sessions_activity', Session.last_activity)

logger.info("Session model loaded successfully")