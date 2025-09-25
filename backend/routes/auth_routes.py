from fastapi import APIRouter, Depends, HTTPException, status, Request, Response
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from backend.models.users import User
from backend.models.base import get_db
from backend.schemas.auth_schemas import *
from backend.services.auth_service import auth_service
from backend.services.email_service import email_service
from typing import List
import logging
import os
from datetime import datetime, timedelta
from backend.models.sessions import Session as DBSession
from backend.config.env_loader import load_environment
from backend.services.auth_service import ACCESS_TOKEN_EXPIRE_MINUTES

logger = logging.getLogger(__name__)
load_environment()

router = APIRouter(prefix="/auth", tags=["Authentication"])

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")

def get_client_ip(request: Request) -> str:
    """Extract client IP address"""
    x_forwarded_for = request.headers.get('x-forwarded-for')
    if x_forwarded_for:
        ip = x_forwarded_for.split(',')[0]
        logger.debug(f"Client IP from X-Forwarded-For: {ip}")
        return ip
    ip = request.client.host
    logger.debug(f"Client IP from request.client.host: {ip}")
    return ip

async def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):
    """Get current authenticated user from JWT"""
    payload = auth_service.verify_access_token(token)
    if not payload:
        logger.warning("Invalid or expired access token")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"}
        )
    user_id = payload.get("sub")
    
    # SOLUTION 1: Fresh query in the current session
    user = db.query(User).filter(User.user_id == user_id).first()
    if not user:
        logger.error(f"User not found for ID: {user_id}")
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )
    if not user.is_active:
        logger.warning(f"Inactive user attempt: {user_id}")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated"
        )
    
    # SOLUTION 2: Ensure user is bound to current session
    db.expunge(user)  # Remove from session
    db.merge(user)    # Re-attach to current session
    
    return user

@router.post("/login", response_model=LoginResponse)
async def login_user(
    request: Request,
    user_data: LoginRequest,
    db: Session = Depends(get_db)
):
    """Login user"""
    client_ip = get_client_ip(request)
    logger.info(f"Login attempt for email: {user_data.email} from IP: {client_ip}")

    try:
        # Authenticate user
        user = await auth_service.authenticate_user(db, user_data.email, user_data.password)
        if not user:
            logger.warning(f"Invalid credentials for: {user_data.email}")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password"
            )
        
        if not user.is_active:
            logger.warning(f"Inactive user login attempt: {user_data.email}")
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Account is deactivated"
            )
        
        # Create tokens
        access_token = auth_service.create_access_token({"sub": str(user.user_id)})
        refresh_token = auth_service.create_refresh_token({"sub": str(user.user_id)})
        
        # Create session with tokens
        device_info = {
            'user_agent': request.headers.get('user-agent'),
            'accept_language': request.headers.get('accept-language')
        }
        session = await auth_service.create_session_record(
            db, user.user_id, device_info, client_ip, 'web', access_token, refresh_token
        )
        
        logger.info(f"Login successful for user: {user.email}")
        return LoginResponse(
            access_token=session.token,
            refresh_token=session.refresh_token,
            token_type="bearer",
            session_id=session.session_id,
            expires_at=session.expires_at,
            user=UserResponse.model_validate(user)
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Login error for {user_data.email}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error during login"
        )

@router.post("/refresh", response_model=RefreshTokenResponse)
async def refresh_token(
    request: RefreshTokenRequest,
    db: Session = Depends(get_db)
):
    """Refresh session token"""
    logger.info("Token refresh attempt")

    try:
        # Verify refresh token
        payload = auth_service.verify_access_token(request.refresh_token)
        if not payload:
            logger.warning("Invalid or expired refresh token")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired refresh token"
            )
        
        user_id = payload.get("sub")
        user = await auth_service.get_user_by_id(db, user_id)
        if not user:
            logger.error(f"User not found for ID: {user_id}")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found"
            )
        
        # Verify refresh token exists in session
        session = db.query(DBSession).filter(DBSession.refresh_token == request.refresh_token).first()
        if not session or not session.is_active:
            logger.warning(f"Refresh token not found or inactive")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid refresh token"
            )
        
        # Create new access token
        access_token = auth_service.create_access_token({"sub": str(user.user_id)})
        expires_at = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
        
        # Update session record
        session.token = access_token
        session.expires_at = expires_at
        db.commit()
        
        logger.info(f"Token refreshed for user: {user_id}")
        return RefreshTokenResponse(
            access_token=access_token,
            token_type="bearer",
            expires_at=expires_at
        )
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Refresh token error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error during token refresh"
        )

@router.post("/register", response_model=UserResponse)
async def register_user(user_data: RegisterRequest, db: Session = Depends(get_db)):
    """Register a new user"""
    logger.info(f"Registration attempt for email: {user_data.email}")
    
    try:
        # Check if email or username already exists
        existing_user = await auth_service.get_user_by_email(db, user_data.email)
        if existing_user:
            logger.warning(f"Email already registered: {user_data.email}")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Email already registered"
            )
        
        existing_username = await auth_service.get_user_by_username(db, user_data.username)
        if existing_username:
            logger.warning(f"Username already taken: {user_data.username}")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Username already taken"
            )
        
        # Create user
        user = await auth_service.create_user(
            db, user_data.email, user_data.username, user_data.password
        )
        
        # Send welcome email (if configured)
        try:
            await email_service.send_welcome_email(user.email, user.username)
        except Exception as e:
            logger.error(f"Failed to send welcome email to {user.email}: {e}")
        
        logger.info(f"User registered successfully: {user.email}")
        return UserResponse.model_validate(user)
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Registration error for {user_data.email}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error during registration"
        )

@router.post("/forgot-password", response_model=APIResponse)
async def forgot_password(request: ForgotPasswordRequest, db: Session = Depends(get_db)):
    """Initiate password reset"""
    logger.info(f"Password reset request for email: {request.email}")
    
    try:
        user = await auth_service.get_user_by_email(db, request.email)
        if not user:
            logger.warning(f"No user found for password reset: {request.email}")
            return APIResponse(
                message="If an account exists, a password reset link will be sent",
                success=True
            )
        
        reset_token = await auth_service.create_password_reset_token(db, user.user_id)
        reset_link = f"{os.getenv('FRONTEND_URL', 'http://localhost:3000')}/reset-password?token={reset_token}"
        
        try:
            await email_service.send_password_reset_email(user.email, reset_link)
            logger.info(f"Password reset email sent to: {user.email}")
        except Exception as e:
            logger.error(f"Failed to send password reset email to {user.email}: {e}")
        
        return APIResponse(
            message="If an account exists, a password reset link will be sent",
            success=True
        )
        
    except Exception as e:
        logger.error(f"Password reset error for {request.email}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error during password reset"
        )

@router.post("/reset-password", response_model=APIResponse)
async def reset_password(request: ResetPasswordRequest, db: Session = Depends(get_db)):
    """Reset user password"""
    logger.info("Password reset attempt")
    
    try:
        user = await auth_service.validate_password_reset_token(db, request.token)
        if not user:
            logger.warning("Invalid or expired password reset token")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid or expired reset token"
            )
        
        await auth_service.update_password(db, user, request.new_password)
        await auth_service.mark_reset_token_used(db, user)
        
        # Invalidate all sessions for security
        sessions = await auth_service.get_user_sessions(db, user.user_id, active_only=True)
        for session in sessions:
            await auth_service.deactivate_session(db, session.token)
        
        logger.info(f"Password reset successful for user: {user.email}")
        return APIResponse(
            message="Password reset successfully",
            success=True
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Password reset error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error during password reset"
        )

@router.get("/me", response_model=UserResponse)
async def get_current_user_details(current_user: User = Depends(get_current_user)):
    """Get current user details"""
    logger.info(f"Fetching details for user: {current_user.email}")
    return UserResponse.model_validate(current_user)

@router.get("/sessions", response_model=List[SessionResponse])
async def get_user_sessions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get all active sessions for the current user"""
    logger.info(f"Fetching sessions for user: {current_user.email}")
    try:
        sessions = await auth_service.get_user_sessions(db, current_user.user_id, active_only=True)
        return [SessionResponse.model_validate(session) for session in sessions]
    except Exception as e:
        logger.error(f"Error fetching sessions for user {current_user.email}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error while fetching sessions"
        )

@router.delete("/sessions/{session_id}", response_model=APIResponse)
async def delete_session(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Delete a specific session"""
    logger.info(f"Delete session attempt for session_id: {session_id} by user: {current_user.email}")
    
    try:
        session = db.query(DBSession).filter(
            DBSession.session_id == session_id,
            DBSession.user_id == current_user.user_id
        ).first()
        
        if not session:
            logger.warning(f"Session not found or not owned by user: {session_id}")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Session not found"
            )
        
        success = await auth_service.deactivate_session(db, session.token)
        if not success:
            logger.error(f"Failed to deactivate session: {session_id}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to delete session"
            )
        
        logger.info(f"Session deleted successfully: {session_id}")
        return APIResponse(
            message="Session deleted successfully",
            success=True
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting session {session_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error while deleting session"
        )


@router.post("/logout", response_model=APIResponse)
async def logout(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Log out the current user by deactivating their session"""
    logger.info(f"Logout attempt for user: {current_user.email}")
    
    try:
        # Get the access token from the Authorization header
        auth_header = request.headers.get("Authorization")
        if not auth_header or not auth_header.startswith("Bearer "):
            logger.warning("No valid Bearer token provided for logout")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or missing token"
            )
        
        access_token = auth_header.split(" ")[1]
        
        # Deactivate the session associated with the access token
        success = await auth_service.deactivate_session(db, access_token)
        if not success:
            logger.warning(f"No active session found for token for user: {current_user.email}")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Session not found"
            )
        
        logger.info(f"Logout successful for user: {current_user.email}")
        return APIResponse(
            message="Logout successful",
            success=True
        )
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Logout error for user {current_user.email}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error during logout"
        )

@router.post("/logout-all", response_model=APIResponse)
async def logout_all(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Log out all active sessions for the current user"""
    logger.info(f"Logout all sessions attempt for user: {current_user.email}")
    
    try:
        # Fetch all active sessions for the user
        sessions = await auth_service.get_user_sessions(db, current_user.user_id, active_only=True)
        
        # Deactivate each session
        deactivated_count = 0
        for session in sessions:
            success = await auth_service.deactivate_session(db, session.token)
            if success:
                deactivated_count += 1
        
        # Optionally deactivate the current session as well (if not already included)
        # This ensures the token used for this request is also invalidated
        current_auth_header = request.headers.get("Authorization")
        if current_auth_header and current_auth_header.startswith("Bearer "):
            current_token = current_auth_header.split(" ")[1]
            await auth_service.deactivate_session(db, current_token)
            deactivated_count += 1 if any(s.token == current_token for s in sessions) else 0
        
        logger.info(f"All sessions logged out for user: {current_user.email} (deactivated {deactivated_count} sessions)")
        return APIResponse(
            message="All sessions logged out successfully",
            success=True
        )
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Logout all sessions error for user {current_user.email}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error during logout all sessions"
        )

logger.info("Authentication routes loaded successfully")