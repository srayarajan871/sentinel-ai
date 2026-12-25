"""Shared pytest fixtures using an isolated temporary SQLite database."""

from collections.abc import Generator
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session, sessionmaker

from backend.database.session import create_sqlite_engine, get_db, init_db
from backend.main import create_app


@pytest.fixture()
def temp_db_session(tmp_path: Path) -> Generator[Session, None, None]:
    """Provide an isolated SQLite session with WAL + FTS5 initialized."""
    db_file = tmp_path / "test_sentinel.db"
    engine = create_sqlite_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    testing_session = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    session = testing_session()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def api_client(temp_db_session: Session) -> Generator[TestClient, None, None]:
    """FastAPI TestClient wired to the isolated test SQLite database."""
    app = create_app()

    def _override_get_db() -> Generator[Session, None, None]:
        yield temp_db_session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()
