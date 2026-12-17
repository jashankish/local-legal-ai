# Configuration and environment management

import os
from typing import Optional
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings

from rag.ocr_settings import OcrSettings

KNOWN_PLACEHOLDER_SECRETS = {
    "your-secret-key-here-change-this-in-production",
    "your-secret-key",
    "changeme",
    "change-me",
    "secret",
}


class Settings(OcrSettings):
    """Application configuration with environment variable support."""
    
    # Application Settings
    app_name: str = "Local Legal AI"
    app_version: str = "1.0.0"
    debug: bool = Field(default=False)
    
    # Server Settings
    host: str = Field(default="0.0.0.0")
    port: int = Field(default=8000)
    
    # Security Settings
    secret_key: str = Field(description="JWT secret key")
    algorithm: str = Field(default="HS256", validation_alias="JWT_ALGORITHM", pattern="^HS(256|384|512)$")
    access_token_expire_minutes: int = Field(default=1440)  # 24 hours

    # Sign-in throttling: failures per (username, client address) within the window
    login_max_failures: int = Field(default=5)
    login_lockout_minutes: int = Field(default=15)

    @field_validator("secret_key")
    @classmethod
    def _reject_weak_secret(cls, value: str) -> str:
        # Anyone who knows a published placeholder could forge sign-in tokens.
        if value.strip() in KNOWN_PLACEHOLDER_SECRETS or len(value.strip()) < 16:
            raise ValueError(
                "SECRET_KEY is missing, a published placeholder, or shorter than 16 characters. "
                "Set a long random value in .env, e.g. "
                "python3 -c \"import secrets; print(secrets.token_urlsafe(48))\""
            )
        return value
    
    # Local testing environment (scripts/demo.py) only. Relaxes the password rules
    # so the demo can sign in as admin / admin: it holds nothing but fictional
    # sample agreements and listens on localhost alone. Refused on any other
    # address, so it cannot weaken a networked install by accident.
    demo_mode: bool = Field(default=False)

    @field_validator("demo_mode")
    @classmethod
    def _demo_mode_only_on_loopback(cls, value: bool, info) -> bool:
        host = (info.data.get("host") or "").strip()
        if value and host not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError(
                f"DEMO_MODE relaxes the password rules and is only allowed when HOST is "
                f"127.0.0.1 or localhost (got {host!r}). Unset DEMO_MODE for a real install."
            )
        return value

    # Database/Vector Store Settings
    chromadb_host: str = Field(default="localhost")
    chromadb_port: int = Field(default=8002)
    chromadb_collection_name: str = Field(default="legal_documents", validation_alias="CHROMADB_COLLECTION")
    
    # Model Settings — any OpenAI-compatible server: vLLM (model/vllm_launcher.sh,
    # port 8001), Ollama (http://localhost:11434), llama.cpp server, LM Studio.
    llm_enabled: bool = Field(default=True)
    model_endpoint: str = Field(default="http://localhost:8001")
    model_name: str = Field(default="legal-ai-model")
    llm_timeout_seconds: float = Field(default=120.0)
    max_tokens: int = Field(default=2048)
    temperature: float = Field(default=0.1)
    
    # Embedding Settings
    embedding_model: str = Field(default="sentence-transformers/all-MiniLM-L6-v2")
    embedding_dimension: int = Field(default=384)
    
    # Document Processing
    max_file_size_mb: int = Field(default=50)
    # Chunk sizes are in words; ~220 words fits the 256-token window of MiniLM.
    chunk_size: int = Field(default=220)
    chunk_overlap: int = Field(default=40)
    
    # Logging
    log_level: str = Field(default="INFO")
    log_file: str = Field(default="logs/app.log")
    
    # Security & Audit
    enable_audit_logging: bool = Field(default=True)
    allowed_ips: Optional[str] = Field(default=None)  # Comma-separated IPs or CIDRs
    cors_origins: str = Field(default="http://localhost:8501,http://127.0.0.1:8501")
    
    # Usage analytics older than this many days are deleted; 0 keeps everything.
    # The audit log and documents are never pruned.
    analytics_retention_days: int = Field(default=0, ge=0)

    # Operational SQLite store: document registry, matters, feedback, sign-in failures
    app_db_path: str = "data/app.db"

    # Automation & notifications (n8n, Slack)
    n8n_webhook_url: Optional[str] = Field(default=None)
    slack_webhook_url: Optional[str] = Field(default=None)
    webhook_secret: Optional[str] = Field(default=None)
    notify_events: str = Field(default="")  # comma-separated; empty = all

    # Watched-folder ingestion
    inbox_enabled: bool = Field(default=True)
    inbox_dir: str = Field(default="data/inbox")
    inbox_poll_seconds: float = Field(default=10.0)
    
    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "case_sensitive": False,
        "extra": "ignore"
    }

    def get_chromadb_url(self) -> str:
        """Get the complete ChromaDB URL."""
        return f"http://{self.chromadb_host}:{self.chromadb_port}"
    
    def get_allowed_ips_list(self) -> list:
        """Parse comma-separated allowed IPs into a list."""
        if self.allowed_ips:
            return [ip.strip() for ip in self.allowed_ips.split(",") if ip.strip()]
        return []

    def get_cors_origins_list(self) -> list:
        """Parse comma-separated CORS origins."""
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


# Global settings instance
settings = Settings()

# Create logs directory if it doesn't exist
os.makedirs(os.path.dirname(settings.log_file), exist_ok=True)
