from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from backend.models.users import User
from backend.models.sessions import Session as DBSession
from backend.models.base import get_async_db
from backend.services.auth_service import get_current_user, get_current_session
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
    db: AsyncSession = Depends(get_async_db),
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
    db: AsyncSession = Depends(get_async_db),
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
):
    await websocket.accept()
    try:
        # Skip auth for now - direct connection
        logger.info(f"Terminal WebSocket connected for session_id: {session_id}")
        await terminal_service.ws_terminal(websocket)
        
    except WebSocketDisconnect:
        logger.info(f"WebSocket disconnected for session_id: {session_id}")
    except Exception as e:
        logger.error(f"Error in terminal WebSocket: {str(e)}")
        try:
            await websocket.close(code=1011, reason=str(e))
        except Exception:
            pass

@terminal_router.websocket("/test")
async def test_websocket(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            msg = await websocket.receive_text()
            await websocket.send_text(f"Echo: {msg}")
    except WebSocketDisconnect:
        pass