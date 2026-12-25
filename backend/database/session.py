"""SQLite engine configuration, session factory, and FTS5 schema initializer."""

from collections.abc import Generator
import logging
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from backend.core.config import get_settings
from backend.database.models import Base


logger = logging.getLogger(__name__)


def _ensure_sqlite_parent_dir(database_url: str) -> None:
    url = make_url(database_url)
    if url.drivername.startswith("sqlite") and url.database and url.database != ":memory:":
        Path(url.database).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)


def create_sqlite_engine(database_url: str) -> Engine:
    """Create SQLAlchemy engine tuned for low-memory SQLite usage."""
    _ensure_sqlite_parent_dir(database_url)
    connect_args: dict[str, Any] = {}
    if database_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False

    engine = create_engine(
        database_url,
        connect_args=connect_args,
        future=True,
    )

    if database_url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _set_sqlite_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA synchronous=NORMAL;")
            cursor.execute("PRAGMA busy_timeout=5000;")
            cursor.execute("PRAGMA cache_size=-8000;")  # ~8 MB cap
            cursor.close()

    return engine


def init_fts5_schema(engine: Engine) -> bool:
    """Create SQLite FTS5 virtual table if supported by the current SQLite build."""
    if not engine.dialect.name == "sqlite":
        return False

    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS document_chunks_fts
                    USING fts5(
                        chunk_id UNINDEXED,
                        doc_id UNINDEXED,
                        title,
                        content,
                        tokenize='porter unicode61'
                    );
                    """
                )
            )
        return True
    except Exception as exc:  # pragma: no cover - depends on SQLite compile flags
        logger.warning("SQLite FTS5 unavailable in this build: %s", exc)
        return False


def check_fts5_available(session: Session) -> bool:
    """Return True if the document_chunks_fts virtual table is queryable."""
    try:
        session.execute(text("SELECT count(*) FROM document_chunks_fts;")).scalar()
        return True
    except Exception:
        return False


def init_db(target_engine: Engine | None = None) -> bool:
    """Create ORM tables and initialize SQLite FTS5 virtual table."""
    active_engine = target_engine or engine
    Base.metadata.create_all(bind=active_engine)
    return init_fts5_schema(active_engine)


_settings = get_settings()
engine = create_sqlite_engine(_settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
