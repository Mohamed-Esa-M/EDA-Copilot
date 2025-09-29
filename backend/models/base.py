from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from sqlalchemy import create_engine  # For synchronous fallback
import os
import logging
from backend.config.env_loader import load_environment

logger = logging.getLogger(__name__)

load_environment()

Base = declarative_base()

# Async database URL
DATABASE_URL_ASYNC = f"postgresql+asyncpg://{os.getenv('DB_USER')}:{os.getenv('DB_PASSWORD').replace('@', '%40')}@localhost:5432/{os.getenv('DB_NAME')}?sslmode=disable"
async_engine = create_async_engine(
    DATABASE_URL_ASYNC,
    echo=os.getenv("DB_ECHO", "False").lower() == "true",
    pool_pre_ping=True,
    pool_recycle=3600
)

# Async session factory
async_session = sessionmaker(
    async_engine,
    class_=AsyncSession,
    expire_on_commit=False
)

async def get_async_db():
    """Async database dependency for FastAPI"""
    async with async_session() as db:
        try:
            yield db
        finally:
            await db.close()

# Synchronous database URL and engine (for backward compatibility)
DATABASE_URL_SYNC = f"postgresql://{os.getenv('DB_USER')}:{os.getenv('DB_PASSWORD').replace('@', '%40')}@localhost:5432/{os.getenv('DB_NAME')}?sslmode=disable"
sync_engine = create_engine(
    DATABASE_URL_SYNC,
    echo=os.getenv("DB_ECHO", "False").lower() == "true",
    pool_pre_ping=True,
    pool_recycle=3600
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=sync_engine)

def get_db():
    """Synchronous database dependency for FastAPI"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# Optional: Reintroduce 'engine' as an alias for sync_engine for backward compatibility
engine = sync_engine  # This maintains compatibility with existing imports

async def create_all_tables():
    """Create all tables asynchronously"""
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        logger.info("Database tables created successfully")

async def test_database_connection():
    """Test async database connection"""
    try:
        async with async_engine.connect() as connection:
            await connection.execute("SELECT 1")
            logger.info("Database connection successful")
            return True
    except Exception as e:
        logger.error(f"Database connection failed: {e}")
        return False

def test_sync_database_connection():
    """Test synchronous database connection"""
    try:
        with sync_engine.connect() as connection:
            logger.info("Synchronous database connection successful")
            return True
    except Exception as e:
        logger.error(f"Synchronous database connection failed: {e}")
        return False