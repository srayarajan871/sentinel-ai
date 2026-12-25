"""Application configuration via pydantic-settings."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    """Runtime settings tuned for 8 GB RAM compatibility by default."""

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Sentinel AI"
    app_env: str = "development"
    low_memory_mode: bool = True

    # Storage (SQLite + FTS5)
    database_url: str = f"sqlite:///{(BASE_DIR / 'datasets' / 'sentinel.db').as_posix()}"

    # Reproducibility & pagination
    dataset_seed: int = 42
    default_page_size: int = Field(default=50, ge=1, le=200)
    max_page_size: int = Field(default=200, ge=1, le=500)
    max_ingestion_error_samples: int = Field(default=50, ge=1, le=500)

    # Future Phase 3 RAG configuration (not loaded in Phase 1)
    embedding_backend: str = "onnx"
    embedding_model: str = "all-MiniLM-L6-v2"
    vector_backend: str = "numpy"

    # Future Phase 4 LLM configuration (not loaded in Phase 1)
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b"
    ollama_num_ctx: int = Field(default=2048, ge=512, le=4096)
    ollama_keep_alive: str = "0"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
