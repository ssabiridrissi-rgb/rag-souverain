"""API configuration, read from environment variables (see .env.example)."""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    qdrant_url: str = "http://qdrant:6333"
    qdrant_collection: str = "chunks"

    ollama_url: str = "http://host.docker.internal:11434"
    embed_model: str = "bge-m3"
    llm_model: str = "qwen2.5:7b"
    llm_temperature: float = 0.1
    ollama_timeout_s: float = 180.0

    top_k: int = Field(default=5, ge=1, le=20)
    prefetch_limit: int = Field(default=20, ge=1, le=100)
    score_threshold: float = Field(default=0.55, ge=0.0, le=1.0)
    retrieval_mode: Literal["hybrid", "dense"] = "hybrid"

    api_keys_file: str = "/config/api_keys.json"

    minio_endpoint: str = "minio:9000"
    minio_access_key: str = "ragadmin"
    minio_secret_key: str = "change-me-please"
    minio_bucket: str = "documents"
    minio_secure: bool = False
    max_upload_mb: int = 50

    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
