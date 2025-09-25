from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session
from backend.models.users import User
from backend.models.sessions import Session as DBSession
from backend.models.base import get_db
from backend.services.auth_service import get_current_user, get_current_session  # Add imports
from backend.services.terminal_service import TerminalService
from uuid import UUID
import logging
import json
import asyncio

logger = logging.getLogger(__name__)

terminal_service = TerminalService()

terminal_router = APIRouter(
    prefix="/{session_id}/terminal",
    tags=["terminal"],
    responses={404: {"description": "Not found"}},
)

@terminal_router.get("")
async def get_terminal_page(
    session_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    session: DBSession = Depends(get_current_session),
):
    try:
        logger.info(f"Serving terminal page for session_id: {session_id}, user: {user.user_id}")
        if session.session_id != session_id:
            raise HTTPException(status_code=403, detail="Session ID mismatch")
        
        return await terminal_service.homepage(None)
    except Exception as e:
        logger.error(f"Error serving terminal page: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@terminal_router.get("/health", response_model=str)
async def terminal_health(
    session_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    session: DBSession = Depends(get_current_session),
):
    try:
        logger.info(f"Health check for terminal, session_id: {session_id}")
        if session.session_id != session_id:
            raise HTTPException(status_code=403, detail="Session ID mismatch")
        
        return await terminal_service.health(None)
    except Exception as e:
        logger.error(f"Error in terminal health check: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@terminal_router.websocket("/ws")
async def terminal_websocket(
    session_id: UUID,
    websocket: WebSocket,
    db: Session = Depends(get_db),
):
    await websocket.accept()
    try:
        # Wait for auth message
        auth_data = await websocket.receive_json()
        if auth_data.get("type") != "auth" or not auth_data.get("sessionId"):
            logger.error("Invalid auth message")
            await websocket.close(code=1008, reason="Invalid auth message")
            return

        # Validate sessionId
        session_id_str = str(session_id)
        if auth_data["sessionId"] != session_id_str:
            logger.error("Session ID mismatch")
            await websocket.close(code=1008, reason="Session ID mismatch")
            return

        # Verify session exists in database
        session = db.query(DBSession).filter(DBSession.session_id == session_id).first()
        if not session:
            logger.error("Session not found")
            await websocket.close(code=1008, reason="Session not found")
            return

        # Verify user associated with session
        user = db.query(User).filter(User.user_id == session.user_id).first()
        if not user:
            logger.error("User not found for session")
            await websocket.close(code=1008, reason="User not found")
            return

        logger.info(f"WebSocket authenticated for session_id: {session_id}, user: {user.user_id}")
        await terminal_service.ws_terminal(websocket)
    except WebSocketDisconnect:
        logger.info(f"WebSocket disconnected for session_id: {session_id}")
    except Exception as e:
        logger.error(f"Error in terminal WebSocket: {str(e)}")
        try:
            await websocket.send_text(f"\r\n\033[31mServer error:\033[0m {str(e)}\r\n")
            await websocket.close(code=1011, reason=str(e))
        except Exception:
            pass