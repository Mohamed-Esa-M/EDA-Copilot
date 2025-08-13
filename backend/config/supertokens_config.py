import os
import logging
import time
from urllib.parse import quote_plus

from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

from supertokens_python import init, SupertokensConfig, InputAppInfo
from supertokens_python.recipe import session, emailpassword, dashboard

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def get_database_url() -> str:
    """Build a safe PostgreSQL connection URL with proper password encoding."""
    password = quote_plus(os.getenv("DB_PASSWORD", ""))
    return (
        f"postgresql://{os.getenv('DB_USER')}:{password}"
        f"@{os.getenv('DB_HOST')}:{os.getenv('DB_PORT')}/{os.getenv('DB_NAME')}?sslmode=disable"
    )


def ensure_supertokens_schema():
    """Ensure that the SuperTokens schema exists in the PostgreSQL database."""
    database_url = get_database_url()
    engine = create_engine(database_url, echo=os.getenv("DB_ECHO", "False") == "True")

    with engine.begin() as connection:
        logger.info("Checking if 'supertokens' schema exists...")
        result = connection.execute(
            text("SELECT schema_name FROM information_schema.schemata WHERE schema_name='supertokens';")
        )
        if not result.first():
            logger.info("Schema 'supertokens' does not exist. Creating...")
            connection.execute(text("CREATE SCHEMA supertokens;"))
        else:
            logger.info("Schema 'supertokens' already exists.")


def wait_for_database(max_retries=10, retry_delay=5):
    """Wait for the PostgreSQL database to be ready before proceeding."""
    database_url = get_database_url()
    for attempt in range(1, max_retries + 1):
        try:
            logger.info(f"Attempt {attempt}/{max_retries} - Connecting to PostgreSQL...")
            engine = create_engine(database_url)
            with engine.connect():
                logger.info("PostgreSQL is ready.")
                return
        except OperationalError as e:
            logger.warning(f"Database not ready (attempt {attempt}): {e}")
            if attempt < max_retries:
                time.sleep(retry_delay)
            else:
                raise RuntimeError("Could not connect to PostgreSQL after multiple attempts.")


def init_supertokens():
    """Initialize SuperTokens with PostgreSQL session storage."""
    wait_for_database()
    ensure_supertokens_schema()

    api_key = os.getenv("SUPERTOKENS_API_KEY")
    supertokens_config_params = {
        "connection_uri": os.getenv("SUPERTOKENS_CONNECTION_URI"),
    }
    if api_key:
        supertokens_config_params["api_key"] = api_key

    init(
        supertokens_config=SupertokensConfig(**supertokens_config_params),
        app_info=InputAppInfo(
            app_name=os.getenv("APP_NAME"),
            api_domain=os.getenv("API_DOMAIN"),
            website_domain=os.getenv("WEBSITE_DOMAIN"),
            api_base_path=os.getenv("API_BASE_PATH", "/auth"),
            website_base_path=os.getenv("WEBSITE_BASE_PATH", "/auth"),
        ),
        framework="fastapi",
        recipe_list=[
            emailpassword.init(),
            session.init(),
            dashboard.init(),
        ],
    )
    logger.info("SuperTokens initialized successfully.")


if __name__ == "__main__":
    init_supertokens()
