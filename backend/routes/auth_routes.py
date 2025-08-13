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

logger = logging.getLogger(__name__)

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
    user = await auth_service.get_user_by_id(db, user_id)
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
    return user

@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register_user(
    request: Request,
    user_data: RegisterRequest,
    db: Session = Depends(get_db)
):
    """Register a new user"""
    client_ip = get_client_ip(request)
    logger.info(f"Registration attempt for email: {user_data.email} from IP: {client_ip}")

    try:
        # Check if user already exists
        existing_user = await auth_service.get_user_by_email(db, user_data.email)
        if existing_user:
            logger.warning(f"Registration failed - email already exists: {user_data.email}")
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="User with this email already exists"
            )
    
        existing_username = await auth_service.get_user_by_username(db, user_data.username)
        if existing_username:
            logger.warning(f"Registration failed - username already taken: {user_data.username}")
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Username already taken"
            )
    
        # Create user in database
        user = await auth_service.create_user(db, user_data.email, user_data.username, user_data.password)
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
        
        # Create session
        device_info = {
            'user_agent': request.headers.get('user-agent'),
            'accept_language': request.headers.get('accept-language')
        }
        
        session = await auth_service.create_session_record(
            db, user.user_id, device_info, client_ip
        )
        
        logger.info(f"Login successful for user: {user.email}")
        return LoginResponse(
            access_token=session.token,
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
        # Verify existing token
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
        
        # Create new access token
        access_token = auth_service.create_access_token({"sub": str(user.user_id)})
        expires_at = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
        
        # Update session record
        session = db.query(DBSession).filter(DBSession.token == request.refresh_token).first()
        if session:
            session.token = access_token
            session.expires_at = expires_at
            db.commit()
        
        logger.info(f"Token refreshed for user: {user_id}")
        return RefreshTokenResponse(
            access_token=access_token,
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

@router.post("/forgot-password", response_model=APIResponse)
async def forgot_password(
    request: ForgotPasswordRequest,
    db: Session = Depends(get_db)
):
    """Send password reset email"""
    logger.info(f"Password reset request for: {request.email}")

    try:
        # Check if user exists
        user = await auth_service.get_user_by_email(db, request.email)
        if not user:
            # Return success even if user doesn't exist for security
            logger.info(f"Password reset requested for non-existent user: {request.email}")
            return APIResponse(message="Password reset instructions sent to your email")
    
        # Generate reset token
        reset_token = await auth_service.create_password_reset_token(db, user.user_id)
    
        # Send password reset email
        await email_service.send_password_reset_email(user.email, reset_token)
    
        logger.info(f"Password reset token generated for user: {user.email}")
        logger.debug(f"Reset token: {reset_token}")
    
        return APIResponse(message="Password reset instructions sent to your email")
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Forgot password error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error"
        )

        
@router.post("/reset-password", response_model=APIResponse)  
async def reset_password(
    request: ResetPasswordRequest,
    db: Session = Depends(get_db)
):
    """Reset password with token"""
    logger.info("Password reset with token attempt")

    try:
        # Validate reset token
        user = await auth_service.validate_password_reset_token(db, request.token)
        if not user:
            logger.warning("Invalid or expired reset token")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Invalid or expired token"
            )
    
        # Update password
        await auth_service.update_password(db, user, request.new_password)
    
        # Mark token as used
        await auth_service.mark_reset_token_used(db, user)
    
        logger.info(f"Password reset successful for user: {user.email}")
        return APIResponse(message="Password reset successfully")
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Reset password error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error"
        )

@router.get("/user", response_model=UserResponse)
async def get_current_user(
    user: User = Depends(get_current_user)
):
    """Get current authenticated user"""
    logger.debug(f"Current user retrieved: {user.email}")
    return UserResponse.model_validate(user)

@router.get("/sessions", response_model=List[SessionResponse])
async def get_user_sessions(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get all user sessions"""
    logger.debug(f"Getting sessions for user: {user.user_id}")

    sessions = await auth_service.get_user_sessions(db, user.user_id)
    logger.info(f"Retrieved {len(sessions)} sessions for user: {user.email}")
    return [SessionResponse.model_validate(s) for s in sessions]

@router.post("/logout", response_model=APIResponse)
async def logout_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db)
):
    """Logout current session"""
    logger.info(f"Logout request for token: {token}")

    try:
        # Deactivate session in database
        success = await auth_service.deactivate_session(db, token)
        if not success:
            logger.warning(f"Session not found for token: {token}")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Session not found"
            )
    
        logger.info("Logout successful")
        return APIResponse(message="Logged out successfully")
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Logout error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error during logout"
        )

@router.post("/logout-all", response_model=APIResponse)
async def logout_all_sessions(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Logout from all sessions"""
    logger.info(f"Logout all sessions request for user: {user.user_id}")

    try:
        # Get all active sessions
        sessions = await auth_service.get_user_sessions(db, user.user_id, active_only=True)
        logger.info(f"Found {len(sessions)} active sessions to revoke")
    
        # Revoke all sessions
        revoked_count = 0
        for session in sessions:
            try:
                await auth_service.deactivate_session(db, session.token)
                revoked_count += 1
                logger.debug(f"Revoked session: {session.session_id}")
            except Exception as e:
                logger.warning(f"Failed to revoke session {session.session_id}: {e}")
                pass
    
        logger.info(f"Logout all successful - {revoked_count} sessions revoked")
        return APIResponse(message=f"Logged out from {revoked_count} sessions")
    
    except Exception as e:
        logger.error(f"Logout all error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error during logout all"
        )

logger.info("Authentication routes loaded successfully")