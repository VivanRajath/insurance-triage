from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

LYZR_PROD_URL = "https://agent-prod.studio.lyzr.ai"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=Path(__file__).parents[1] / ".env", extra="ignore")

    database_url: str = "postgresql+psycopg://tarnfield@127.0.0.1:5433/tarnfield"
    jwt_secret: str = ""
    session_hours: int = 10
    cookie_secure: bool = False
    demo_password: str = ""
    demo_mode: bool = False  # public demonstration: one-click sign-in, and a daily limit on new assessments
    demo_max_runs_per_day: int = 3  # 0 switches new assessments off

    agent_platform: Literal["lyzr", "openai", "google", "claude"] = "lyzr"  # which platform runs the six agents

    lyzr_api_key: str = ""
    lyzr_agent_api_url: str = LYZR_PROD_URL
    lyzr_model: str = "openai/gpt-5.2"
    lyzr_llm_credential_id: str = "lyzr_openai"
    lyzr_timeout_seconds: int = 180  # this and the next one apply to every platform
    lyzr_max_attempts: int = 3
    lyzr_parallel_calls: int = 1  # Lyzr can refuse simultaneous calls with "402: Credits exhausted"; see docs/LYZR.md

    openai_api_key: str = ""
    openai_model: str = "gpt-6.2-sol"
    google_api_key: str = ""
    google_model: str = "gemini-3.5-flash-lite"
    anthropic_api_key: str = ""
    claude_model: str = "claude-opus-5-6"
    # Test addresses only. Anything other than the platform's own address is labelled as not live.
    openai_base_url: str = ""
    google_base_url: str = ""
    claude_base_url: str = ""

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
