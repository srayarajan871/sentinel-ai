"""FastAPI entrypoint for Sentinel AI (Phase 1 Foundation)."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.api import documents, evaluation, health, incidents, ingestion, investigations, logs, transactions
from backend.core.config import get_settings
from backend.core.logging import configure_logging
from backend.database.session import init_db


logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Initialize SQLite schema and FTS5 table on startup."""
    configure_logging()
    settings = get_settings()
    fts5_ready = init_db()
    logger.info(
        "Started %s (env=%s, low_memory_mode=%s, fts5=%s)",
        settings.app_name,
        settings.app_env,
        settings.low_memory_mode,
        fts5_ready,
    )
    yield


def create_app() -> FastAPI:
    """Build and configure the FastAPI application instance."""
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description="Hardware-optimized enterprise incident investigation platform (Phase 6).",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:4173",
            "http://127.0.0.1:4173",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    api_prefix = "/api/v1"
    app.include_router(health.router, prefix=api_prefix)
    app.include_router(ingestion.router, prefix=api_prefix)
    app.include_router(transactions.router, prefix=api_prefix)
    app.include_router(logs.router, prefix=api_prefix)
    app.include_router(documents.router, prefix=api_prefix)
    app.include_router(incidents.router, prefix=api_prefix)
    app.include_router(investigations.router, prefix=api_prefix)
    app.include_router(evaluation.router, prefix=api_prefix)
    return app


app = create_app()
