"""Application configuration from environment variables."""

from functools import lru_cache
from typing import Optional

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # App
    app_name: str = "CRDT Agents API"
    debug: bool = False
    api_prefix: str = "/api"

    # Supabase
    supabase_url: str
    supabase_key: str
    supabase_service_key: Optional[str] = None

    # Clerk
    clerk_secret_key: str
    clerk_webhook_secret: str
    clerk_issuer: str = "https://clerk.com"

    # Encryption
    encryption_key: str  # 32-byte Fernet key

    # LLM
    anthropic_api_key: Optional[str] = None

    # Redis (optional, for distributed CRDT store)
    redis_url: Optional[str] = None

    # CORS
    cors_origins: list[str] = ["http://localhost:3000"]

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()
