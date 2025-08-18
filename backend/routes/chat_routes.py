from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from backend.models.users import User
from backend.models.sessions import Session as DBSession
from backend.services.chat_service import ChatService
from backend.schemas.chat_schemas import (
    StartChatRequest,
    ChatResponse,
    SendMessageRequest,
    MessageResponse,
    GetChatMessagesResponse,
    ConversationSummary,
    ShareChatResponse,
    SharedChatResponse,
    APIResponse
)
from backend.models.base import get_db
from backend.services.auth_service import get_current_user, get_current_session
from uuid import UUID
from typing import List
import logging

logger = logging.getLogger(__name__)

chat_router = APIRouter(
    prefix="/{session_id}/chat",
    tags=["chat"],
    responses={404: {"description": "Not found"}},
)

shared_chat_router = APIRouter(
    prefix="/chat",
    tags=["chat"],
    responses={404: {"description": "Not found"}},
)

# Define /history route first (specific route)
@chat_router.get("/history", response_model=List[ConversationSummary])
async def list_chat_history(
    session_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    session: DBSession = Depends(get_current_session)
):
    logger.info(f"Fetching chat history for user {user.user_id}, session {session_id}")
    if session.session_id != session_id:
        logger.error(f"Session ID mismatch: expected {session.session_id}, got {session_id}")
        raise HTTPException(status_code=403, detail="Session ID mismatch")
    history = ChatService.list_chat_history(db, user)
    logger.info(f"Retrieved {len(history)} chats")
    return history

# Define other routes after /history
@chat_router.post("", response_model=ChatResponse)
async def start_chat(
    session_id: UUID,
    request: StartChatRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    session: DBSession = Depends(get_current_session)
):
    logger.info(f"Starting chat for session_id: {session_id}, user: {user.email}")
    if session.session_id != session_id:
        logger.error(f"Session ID mismatch: expected {session.session_id}, got {session_id}")
        raise HTTPException(status_code=403, detail="Session ID mismatch")
    metadata = await ChatService.create_chat(db, session_id, user, request.dict(exclude_unset=True))
    logger.info(f"Chat created with ID: {metadata.metadata_id}")
    return ChatResponse(
        chat_id=metadata.metadata_id,
        session_id=session_id,
        title=metadata.title,
        created_at=metadata.created_at
    )

@chat_router.post("/{chat_id}", response_model=MessageResponse)
async def send_message(
    session_id: UUID,
    chat_id: UUID,
    request: SendMessageRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    session: DBSession = Depends(get_current_session)
):
    if session.session_id != session_id:
        raise HTTPException(status_code=403, detail="Session ID mismatch")
    message = await ChatService.send_message(db, chat_id, session_id, user, request.dict(exclude_unset=True))
    return MessageResponse(
        message_id=message.message_id,
        message_text=message.message_text,
        message_role=message.message_role,
        created_at=message.created_at,
        chat_id=chat_id
    )

@chat_router.get("/{chat_id}", response_model=GetChatMessagesResponse)
async def get_chat_messages(
    session_id: UUID,
    chat_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    session: DBSession = Depends(get_current_session)
):
    if session.session_id != session_id:
        raise HTTPException(status_code=403, detail="Session ID mismatch")
    response = ChatService.get_chat_messages(db, chat_id, session_id, user)
    return response

@chat_router.post("/{chat_id}/share", response_model=ShareChatResponse)
async def share_chat(
    session_id: UUID,
    chat_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    session: DBSession = Depends(get_current_session)
):
    if session.session_id != session_id:
        raise HTTPException(status_code=403, detail="Session ID mismatch")
    response = await ChatService.share_chat(db, chat_id, user)
    return response

@shared_chat_router.get("/shared/{share_token}", response_model=SharedChatResponse)
async def access_shared_chat(
    share_token: str,
    db: Session = Depends(get_db)
):
    return ChatService.access_shared_chat(db, share_token)

@chat_router.post("/health", response_model=APIResponse)
async def health_check(
    session_id: UUID,
    db: Session = Depends(get_db),
    session: DBSession = Depends(get_current_session)
):
    if session.session_id != session_id:
        raise HTTPException(status_code=403, detail="Session ID mismatch")
    return APIResponse(message="Chat service is healthy")