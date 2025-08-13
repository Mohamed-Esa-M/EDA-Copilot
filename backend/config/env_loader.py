import os
import pathlib
import logging
from dotenv import load_dotenv

logger = logging.getLogger(__name__)

def load_environment():
    """Load environment variables from backend.env file."""
    env_path = pathlib.Path(__file__).parent.parent / 'backend.env'
    
    if env_path.exists():
        load_dotenv(dotenv_path=env_path)
        logger.info(f"Environment variables loaded successfully from: {env_path}")
    else:
        logger.error(f"Environment file not found: {env_path}")
        raise FileNotFoundError(f"Environment file not found: {env_path}")
