from sqlalchemy.orm import Session
from sqlalchemy import and_
from backend.models.users import User
from backend.models.sessions import Session as DBSession
from passlib.context import CryptContext
from jose import JWTError, jwt
from typing import Optional, List
from datetime import datetime, timedelta
from uuid import UUID
import secrets
import logging
import os
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from backend.models.base import get_db

logger = logging.getLogger(__name__)

# Password hashing context
pwd_context = CryptContext(schemes=["bcrypt"], bcrypt__ident="2b", deprecated="auto")

# JWT settings
SECRET_KEY = os.getenv("JWT_SECRET_KEY", secrets.token_urlsafe(32))
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", 60))
REFRESH_TOKEN_EXPIRE_DAYS = int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", 7))

# Security scheme for JWT tokens
security = HTTPBearer()

class AuthService:
    @staticmethod
    def hash_password(password: str) -> str:
        """Hash a password using bcrypt"""
        return pwd_context.hash(password)
    
    @staticmethod
    def verify_password(plain_password: str, hashed_password: str) -> bool:
        """Verify a password against its hash"""
        return pwd_context.verify(plain_password, hashed_password)
    
    @staticmethod
    def create_access_token(data: dict, expires_delta: timedelta = None) -> str:
        """Create a JWT access token"""
        to_encode = data.copy()
        if expires_delta:
            expire = datetime.utcnow() + expires_delta
        else:
            expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
        to_encode.update({"exp": expire})
        encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
        return encoded_jwt
    
    @staticmethod
    def create_refresh_token(data: dict) -> str:
        """Create a JWT refresh token"""
        to_encode = data.copy()
        expire = datetime.utcnow() + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)
        to_encode.update({"exp": expire})
        encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
        return encoded_jwt
    
    @staticmethod
    def verify_access_token(token: str) -> Optional[dict]:
        """Verify a JWT access token (used for both access and refresh tokens)"""
        try:
            payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
            return payload
        except JWTError as e:
            logger.warning(f"Invalid JWT token: {e}")
            return None
    
    @staticmethod
    async def create_user(db: Session, email: str, username: str, password: str) -> User:
        """Create a new user with hashed password"""
        try:
            hashed_password = AuthService.hash_password(password)
            user = User(
                username=username,
                email=email,
                password_hash=hashed_password,
                is_active=True
            )
            db.add(user)
            db.commit()
            db.refresh(user)
            logger.info(f"User created successfully: {user.email}")
            return user
        except Exception as e:
            logger.error(f"Error creating user {email}: {e}")
            db.rollback()
            raise
    
    @staticmethod
    async def authenticate_user(db: Session, email: str, password: str) -> Optional[User]:
        """Authenticate user by email and password"""
        try:
            user = await AuthService.get_user_by_email(db, email)
            if user and AuthService.verify_password(password, user.password_hash):
                logger.info(f"User authenticated: {email}")
                return user
            logger.warning(f"Authentication failed for email: {email}")
            return None
        except Exception as e:
            logger.error(f"Error authenticating user {email}: {e}")
            return None
    
    @staticmethod
    async def get_user_by_email(db: Session, email: str) -> Optional[User]:
        """Get user by email"""
        try:
            user = db.query(User).filter(User.email == email).first()
            if user:
                logger.debug(f"User found by email: {email}")
            else:
                logger.debug(f"No user found with email: {email}")
            return user
        except Exception as e:
            logger.error(f"Error getting user by email {email}: {e}")
            return None
    
    @staticmethod
    async def get_user_by_username(db: Session, username: str) -> Optional[User]:
        """Get user by username"""
        try:
            user = db.query(User).filter(User.username == username).first()
            if user:
                logger.debug(f"User found by username: {username}")
            else:
                logger.debug(f"No user found with username: {username}")
            return user
        except Exception as e:
            logger.error(f"Error getting user by username {username}: {e}")
            return None
    
    @staticmethod
    async def get_user_by_id(db: Session, user_id: UUID) -> Optional[User]:
        """Get user by ID"""
        try:
            user = db.query(User).filter(User.user_id == user_id).first()
            if user:
                logger.debug(f"User found by ID: {user_id}")
            else:
                logger.debug(f"No user found with ID: {user_id}")
            return user
        except Exception as e:
            logger.error(f"Error getting user by ID {user_id}: {e}")
            return None
    
    @staticmethod
    async def create_session_record(db: Session, user_id: UUID, device_info: dict = None, 
                                   ip_address: str = None, session_type: str = 'web', 
                                   access_token: str = None, refresh_token: str = None) -> DBSession:
        """Create session record in database"""
        try:
            if not access_token:
                access_token = AuthService.create_access_token({"sub": str(user_id)})
            if not refresh_token:
                refresh_token = AuthService.create_refresh_token({"sub": str(user_id)})
            session = DBSession(
                user_id=user_id,
                token=access_token,
                refresh_token=refresh_token,
                device_info=device_info,
                ip_address=ip_address,
                session_type=session_type,
                expires_at=datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
            )
            db.add(session)
            db.commit()
            db.refresh(session)
            logger.info(f"Session created for user {user_id}: {session.session_id}")
            return session
        except Exception as e:
            logger.error(f"Error creating session for user {user_id}: {e}")
            db.rollback()
            raise
    
    @staticmethod
    async def get_user_sessions(db: Session, user_id: UUID, active_only: bool = True) -> List[DBSession]:
        """Get all sessions for a user"""
        try:
            query = db.query(DBSession).filter(DBSession.user_id == user_id)
            if active_only:
                query = query.filter(DBSession.is_active == True)
            sessions = query.order_by(DBSession.created_at.desc()).all()
            logger.debug(f"Found {len(sessions)} sessions for user {user_id}")
            return sessions
        except Exception as e:
            logger.error(f"Error getting sessions for user {user_id}: {e}")
            return []
    
    @staticmethod
    async def deactivate_session(db: Session, session_handle: str) -> bool:
        """Deactivate a session"""
        try:
            session = db.query(DBSession).filter(DBSession.token == session_handle).first()
            if session:
                session.is_active = False
                db.commit()
                logger.info(f"Session deactivated: {session.session_id}")
                return True
            logger.warning(f"Session not found for handle: {session_handle}")
            return False
        except Exception as e:
            logger.error(f"Error deactivating session with handle {session_handle}: {e}")
            return False
    
    @staticmethod
    async def update_last_activity(db: Session, session_handle: str):
        """Update session's last activity timestamp"""
        try:
            session = db.query(DBSession).filter(DBSession.token == session_handle).first()
            if session:
                session.last_activity = datetime.utcnow()
                db.commit()
                logger.debug(f"Updated last activity for session: {session.session_id}")
        except Exception as e:
            logger.error(f"Error updating last activity for handle {session_handle}: {e}")
    
    @staticmethod
    async def create_password_reset_token(db: Session, user_id: UUID) -> str:
        """Create password reset token for user"""
        try:
            reset_token = secrets.token_urlsafe(32)
            expires_at = datetime.utcnow() + timedelta(hours=1)
            
            user = db.query(User).filter(User.user_id == user_id).first()
            if user:
                if not user.provider_metadata:
                    user.provider_metadata = {}
                
                user.provider_metadata['password_reset'] = {
                    'token': reset_token,
                    'expires_at': expires_at.isoformat(),
                    'used': False
                }
                
                from sqlalchemy.orm.attributes import flag_modified
                flag_modified(user, 'provider_metadata')
                db.commit()
                logger.info(f"Password reset token created for user: {user_id}")
                
            return reset_token
        except Exception as e:
            logger.error(f"Error creating password reset token for user {user_id}: {e}")
            raise
    
    @staticmethod
    async def validate_password_reset_token(db: Session, token: str) -> Optional[User]:
        """Validate password reset token and return user if valid"""
        try:
            users = db.query(User).filter(
                User.provider_metadata.isnot(None)
            ).all()
            
            for user in users:
                reset_data = user.provider_metadata.get('password_reset', {})
                if (reset_data.get('token') == token and 
                    not reset_data.get('used', True) and
                    datetime.fromisoformat(reset_data.get('expires_at', '')) > datetime.utcnow()):
                    logger.info(f"Valid password reset token for user: {user.user_id}")
                    return user
            
            logger.warning(f"Invalid or expired password reset token: {token}")
            return None
        except Exception as e:
            logger.error(f"Error validating password reset token: {e}")
            return None
    
    @staticmethod
    async def mark_reset_token_used(db: Session, user: User):
        """Mark password reset token as used"""
        try:
            if user.provider_metadata and 'password_reset' in user.provider_metadata:
                user.provider_metadata['password_reset']['used'] = True
                from sqlalchemy.orm.attributes import flag_modified
                flag_modified(user, 'provider_metadata')
                db.commit()
                logger.info(f"Password reset token marked as used for user: {user.user_id}")
        except Exception as e:
            logger.error(f"Error marking reset token as used for user {user.user_id}: {e}")
    
    @staticmethod
    async def update_password(db: Session, user: User, new_password: str):
        """Update user's password"""
        try:
            user.password_hash = AuthService.hash_password(new_password)
            db.commit()
            logger.info(f"Password updated for user: {user.user_id}")
        except Exception as e:
            logger.error(f"Error updating password for user {user.user_id}: {e}")
            db.rollback()
            raise

# Dependency functions for FastAPI
async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
) -> User:
    """Dependency to get current authenticated user"""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    
    try:
        payload = AuthService.verify_access_token(credentials.credentials)
        if payload is None:
            raise credentials_exception
        
        user_id: str = payload.get("sub")
        if user_id is None:
            raise credentials_exception
            
        user = await AuthService.get_user_by_id(db, UUID(user_id))
        if user is None:
            raise credentials_exception
            
        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Inactive user"
            )
            
        return user
        
    except Exception as e:
        logger.error(f"Error in get_current_user: {e}")
        raise credentials_exception

async def get_current_session(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
) -> DBSession:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate session",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        session = db.query(DBSession).filter(
            and_(
                DBSession.token == credentials.credentials,
                DBSession.is_active == True,
                DBSession.expires_at > datetime.utcnow()
            )
        ).first()
        if session is None:
            raise credentials_exception
        await AuthService.update_last_activity(db, credentials.credentials)
        return session
    except Exception as e:
        logger.error(f"Error in get_current_session: {e}")
        raise credentials_exception

auth_service = AuthService()
logger.info("AuthService initialized successfully")