"""
Single source of truth for all environment-derived configuration.

Every other module should import `get_settings()` from here instead of
calling `load_dotenv()` / `os.getenv()` / `genai.configure()` itself.
"""
import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import List

from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _flag(value: str) -> bool:
    return value.strip().lower() in ("1", "true", "yes")


def _split_csv(value: str) -> List[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    environment: str = "development"

    # LLM provider (only providers with a real adapter are accepted; see src/llm/factory.py)
    llm_provider: str = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    # Per-request timeout for LLM calls. Without one, a hung provider call
    # would hold a Boom stage (and its lease heartbeat) forever.
    llm_request_timeout_seconds: float = 60.0
    # Total attempts per LLM request for transient failures (429/5xx/timeouts).
    llm_max_attempts: int = 3
    # Opt-in native JSON-schema enforcement by Gemini (responses are always validated locally).
    gemini_native_json_schema: bool = False

    # BuildSphere Intelligence: LLM generations allowed per project per rolling hour.
    intelligence_max_generations_per_hour: int = 30

    # API auth
    api_key: str = ""

    # CORS
    cors_allowed_origins: List[str] = field(default_factory=lambda: ["http://localhost:3000"])

    # Filesystem containment for generated / healed projects
    workspace_root: Path = PROJECT_ROOT / "outputs"

    # Input validation limits
    max_description_length: int = 2000
    max_tag_length: int = 200
    max_tags_count: int = 50

    # Self-healer / build runner
    build_timeout_seconds: int = 60

    # Platform database (SQLAlchemy connection URL, e.g. postgresql+psycopg2://...)
    database_url: str = ""

    # The X-User-Id header is a development identity stub, NOT authentication
    # (see src/platform/services/auth.py). It is honored by default only
    # outside production; in production it is refused unless explicitly
    # re-enabled, so the stub can't be deployed by accident.
    allow_dev_identity_header: bool = True

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    workspace_root = Path(
        os.getenv("WORKSPACE_ROOT", str(PROJECT_ROOT / "outputs"))
    ).resolve()
    workspace_root.mkdir(parents=True, exist_ok=True)

    environment = os.getenv("ENVIRONMENT", "development")
    dev_header_default = "false" if environment.lower() == "production" else "true"

    return Settings(
        environment=environment,
        gemini_api_key=os.getenv("GEMINI_API_KEY", ""),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
        llm_request_timeout_seconds=float(os.getenv("LLM_REQUEST_TIMEOUT_SECONDS", "60")),
        llm_provider=os.getenv("LLM_PROVIDER", "gemini"),
        llm_max_attempts=max(1, int(os.getenv("LLM_MAX_ATTEMPTS", "3"))),
        gemini_native_json_schema=_flag(os.getenv("GEMINI_NATIVE_JSON_SCHEMA", "false")),
        intelligence_max_generations_per_hour=int(os.getenv("INTELLIGENCE_MAX_GENERATIONS_PER_HOUR", "30")),
        api_key=os.getenv("API_KEY", ""),
        cors_allowed_origins=_split_csv(
            os.getenv("CORS_ALLOWED_ORIGINS", "http://localhost:3000")
        ),
        workspace_root=workspace_root,
        max_description_length=int(os.getenv("MAX_DESCRIPTION_LENGTH", "2000")),
        max_tag_length=int(os.getenv("MAX_TAG_LENGTH", "200")),
        max_tags_count=int(os.getenv("MAX_TAGS_COUNT", "50")),
        build_timeout_seconds=int(os.getenv("BUILD_TIMEOUT_SECONDS", "60")),
        database_url=os.getenv("DATABASE_URL", ""),
        allow_dev_identity_header=os.getenv(
            "ALLOW_DEV_IDENTITY_HEADER", dev_header_default
        ).strip().lower() in ("1", "true", "yes"),
    )
