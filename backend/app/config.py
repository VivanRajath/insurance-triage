from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

LYZR_PROD_URL = "https://agent-prod.studio.lyzr.ai"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=Path(__file__).parents[1] / ".env", extra="ignore")

    database_url: str = "postgresql+psycopg://tarnfield@127.0.0.1:5433/tarnfield"
    jwt_secret: str = ""
    session_hours: int = 10
    cookie_secure: bool = False
    demo_password: str = ""

    lyzr_api_key: str = ""
    lyzr_agent_api_url: str = LYZR_PROD_URL
    lyzr_model: str = "openai/gpt-4.1"
    lyzr_llm_credential_id: str = "lyzr_openai"
    lyzr_timeout_seconds: int = 180
    lyzr_max_attempts: int = 3

    max_upload_mb: int = 20
    tesseract_cmd: str = ""

    @property
    def lyzr_is_live(self) -> bool:
        """True only when agents run on Lyzr's own production service."""
        return self.lyzr_agent_api_url.rstrip("/") == LYZR_PROD_URL

    @property
    def sqlalchemy_url(self) -> str:
        # Hosted providers hand out postgres:// URLs; SQLAlchemy needs the driver name.
        url = self.database_url
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url[len(prefix):]
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()
