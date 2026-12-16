"""Application settings.

All configuration comes from environment variables / `.env` (see `.env.example`).
No secrets are hard-coded. `SECRET_KEY` must come from the environment in production.
"""
from __future__ import annotations

import os
import secrets
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Project root = parent of the `backend` package
PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = PROJECT_ROOT / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # App
    app_name: str = "Smart University Quality Assistant"
    environment: str = "development"  # development | production
    api_prefix: str = ""

    # Database. SQLite default for zero-config; PostgreSQL for production:
    #   postgresql+psycopg://user:password@localhost:5432/smart_university
    database_url: str = "sqlite:///./smart_university.db"

    # Security. Empty in code; provided via environment. A random ephemeral key is
    # generated in development only; production refuses to start without it.
    secret_key: str = ""
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 14
    jwt_algorithm: str = "HS256"

    # Passwordless one-time codes
    otp_length: int = 6
    otp_expire_minutes: int = 10
    otp_max_attempts: int = 5
    otp_max_requests_per_10_min: int = 3
    otp_dev_echo: bool = False
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "no-reply@university.example"

    # Demo quick-login (development convenience). When enabled, the login screen
    # can sign in as seeded demo users (student/doctor/ta/quality/admin) with
    # one click. Disabled by default and always blocked in production.
    demo_quick_login: bool = False

    # When true, a verified OTP for an unknown email auto-creates a student
    # account (development convenience). Keep false in production.
    otp_auto_provision: bool = False

    # First admin (seed)
    admin_email: str = "admin@university.example"
    admin_name: str = "System Admin"

    # Embeddings
    embedding_provider: str = "bge-m3"  # bge-m3 | hashing
    embedding_model: str = "BAAI/bge-m3"

    # Vector store
    vector_store: str = "chroma"  # chroma | memory
    chroma_dir: str = "./chroma_db"
    chroma_collection: str = "university_chunks"

    # LLM (any OpenAI-compatible API; Groq + gpt-oss-120b by default)
    llm_provider: str = "openai"  # openai | extractive
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_model: str = "openai/gpt-oss-120b"
    llm_api_key: str = ""
    llm_temperature: float = 0.1
    llm_max_tokens: int = 1500
    llm_timeout_seconds: float = 60.0

    # Retrieval / chunking
    chunk_size: int = 800
    chunk_overlap: int = 120
    top_k: int = 5
    # BGE-M3 measured: relevant 0.57-0.74, out-of-scope <=0.36. Use ~0.35 for
    # the NON-SEMANTIC hashing fallback.
    min_relevance: float = 0.45
    history_limit: int = 10
    history_char_budget: int = 4000

    # Hybrid retrieval: semantic (ChromaDB) + keyword (PostgreSQL) fused with
    # Reciprocal Rank Fusion, then reranked. Each stage can be disabled so a
    # regression can be isolated during evaluation.
    hybrid_search_enabled: bool = True
    rerank_enabled: bool = True
    lexical_candidates: int = 200
    rrf_k: int = 60
    max_context_chars: int = 6000
    followup_context_chars: int = 1200

    # Streaming answers (Server-Sent Events). The non-streaming endpoint stays
    # available for older clients.
    streaming_enabled: bool = True
    ocr_lang: str = "ara+eng"
    ocr_min_chars: int = 40
    ocr_dpi: int = 300

    # Documents
    upload_dir: str = "./uploads"
    max_upload_mb: int = 50
    docx_page_chars: int = 3000  # logical Word "pages" in the absence of fixed pagination

    # Compliance / predictive model
    compliance_model_path: str = "./models/compliance_model.joblib"
    compliance_model_auto_train: bool = True
    compliance_min_training_samples: int = 200

    @property
    def is_production(self) -> bool:
        return self.environment.lower() in ("production", "prod")

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    def resolve(self, path: str) -> Path:
        p = Path(path)
        return p if p.is_absolute() else PROJECT_ROOT / p


def _load_dotenv() -> None:
    """Load .env into the process env without overriding existing variables."""
    try:
        from dotenv import load_dotenv

        load_dotenv(ENV_FILE, override=False)
    except Exception:
        pass


_load_dotenv()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def get_secret_key(settings: Settings | None = None) -> str:
    """Return SECRET_KEY. Refuses to run in production without one."""
    settings = settings or get_settings()
    key = settings.secret_key or os.environ.get("SECRET_KEY", "")
    if key:
        return key
    if settings.is_production:
        raise RuntimeError("SECRET_KEY must be set in production (no secrets in code).")
    # Development convenience: ephemeral random key; tokens die on restart.
    return _ephemeral_key()


@lru_cache(maxsize=1)
def _ephemeral_key() -> str:
    return secrets.token_urlsafe(48)
