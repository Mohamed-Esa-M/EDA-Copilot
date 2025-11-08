# backend/routes/notification_routes.py
from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect, Query
from sqlalchemy.orm import Session
from uuid import UUID
from datetime import datetime
import pytz
import logging
from backend.models.users import User
from backend.models.sessions import Session as DBSession
from backend.services.auth_service import get_current_user, get_current_session
from backend.services.notification_service import notification_service
from backend.models.notifications import Notification
from backend.models.base import get_db
from jose import JWTError, jwt
from backend.config.env_loader import load_environment

logger = logging.getLogger(__name__)

load_environment()

notification_router = APIRouter(
    prefix="/{session_id}/notifications",
    tags=["notifications"],
    responses={404: {"description": "Not found"}},
)

async def verify_websocket_token(token: str, db: Session) -> User:
    """Verify JWT token for WebSocket and return the user."""
    credentials_exception = HTTPException(
        status_code=401,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        from backend.services.auth_service import AuthService
        payload = AuthService.verify_access_token(token)
        if payload is None:
            raise credentials_exception
        user_id = payload.get("sub")
        if user_id is None:
            raise credentials_exception
        user = db.query(User).filter(User.user_id == UUID(user_id)).first()
        if user is None or not user.is_active:
            raise credentials_exception
        return user
    except JWTError as e:
        logger.error(f"JWT verification failed: {e}")
        raise credentials_exception

async def verify_websocket_session(token: str, session_id: UUID, db: Session) -> DBSession:
    """Verify session for WebSocket."""
    credentials_exception = HTTPException(
        status_code=401,
        detail="Could not validate session",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        session = db.query(DBSession).filter(
            DBSession.token == token,
            DBSession.session_id == session_id,
            DBSession.is_active == True,
            DBSession.expires_at > datetime.now(pytz.UTC)
        ).first()
        if session is None:
            raise credentials_exception
        return session
    except Exception as e:
        logger.error(f"Session verification failed: {e}")
        raise credentials_exception

@notification_router.websocket("/ws")
async def notification_websocket(
    session_id: UUID,
    websocket: WebSocket,
    token: str = Query(None),  # Accept token as query parameter
    db: Session = Depends(get_db),
):
    """WebSocket endpoint for real-time notifications."""
    try:
        # Check for Authorization header first
        headers = dict(websocket.scope.get("headers", []))
        auth_header = headers.get(b"authorization", b"").decode("utf-8")
        if auth_header.startswith("Bearer "):
            token = auth_header[len("Bearer "):]
            logger.info(f"Using Authorization header token for session {session_id}")
        elif token:
            logger.info(f"Using query parameter token for session {session_id}")
        else:
            logger.error("Missing or invalid Authorization header or token query parameter")
            await websocket.close(code=1008, reason="Missing or invalid Authorization header or token")
            return
        
        # Verify user and session
        try:
            user = await verify_websocket_token(token, db)
            session = await verify_websocket_session(token, session_id, db)
        except HTTPException as e:
            logger.error(f"WebSocket authentication failed for session {session_id}: {e.detail}")
            await websocket.close(code=1008, reason=e.detail)
            return
            
        if str(session.session_id) != str(session_id):
            logger.error("Session ID mismatch")
            await websocket.close(code=1008, reason="Session ID mismatch")
            return
            
        if not session.is_active or session.expires_at < datetime.now(pytz.UTC):
            logger.error("Session is inactive or expired")
            await websocket.close(code=1008, reason="Session is inactive or expired")
            return
            
        # Accept the WebSocket connection
        await websocket.accept()
        logger.info(f"WebSocket connection established for session_id: {session_id}, user: {user.user_id}")
        
        # Register the connection
        await notification_service.connect(websocket, str(session_id), db)
       
        try:
            while True:
                data = await websocket.receive_json()
                logger.debug(f"Received WebSocket message for session {session_id}: {data}")
                # Validate and publish file-type messages with the new format
                if data.get("type") == "file" and isinstance(data.get("download_link"), list):
                    # Validate that download_link contains valid objects
                    valid = all(
                        isinstance(item, dict) and "link" in item and "name" in item
                        for item in data.get("download_link", [])
                    )
                    if valid:
                        data.setdefault("session_id", str(session_id))
                        notification_service.publish_raw(data)
                    else:
                        logger.warning(f"Invalid download_link format for session {session_id}: {data}")
                        await websocket.send_json({"error": "Invalid download_link format"})
        except WebSocketDisconnect:
            logger.info(f"WebSocket disconnected for session_id: {session_id}")
        except Exception as e:
            logger.error(f"Error in WebSocket for session {session_id}: {e}")
        finally:
            await notification_service.disconnect(websocket, str(session_id))
    except Exception as e:
        logger.error(f"Error establishing WebSocket for session {session_id}: {e}")
        try:
            await websocket.close(code=1011, reason=str(e))
        except Exception:
            pass

@notification_router.post("/publish")
async def publish_notification(
    session_id: UUID,
    notification: Notification,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    session: DBSession = Depends(get_current_session),
):
    """HTTP endpoint to publish a notification."""
    try:
        logger.info(f"Publish notification attempt for session_id: {session_id}, user: {user.user_id}")
        if str(session.session_id) != str(session_id):
            raise HTTPException(status_code=403, detail="Session ID mismatch")
        await notification_service.publish_notification(notification)
        return {"message": "Notification published successfully", "success": True}
    except Exception as e:
        logger.error(f"Error publishing notification for session {session_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@notification_router.get("/health")
async def notification_health():
    return {
        "redis_connected": notification_service.running,
        "active_connections": len(notification_service.clients),
        "subscribed_channel": notification_service.CHANNEL
    }