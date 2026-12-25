"""Health and system resource monitoring endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.core.resource_monitor import capture_memory_snapshot
from backend.database.session import check_fts5_available, get_db
from backend.schemas.common import HealthResponse, SystemResourcesResponse


router = APIRouter(tags=["system"])


@router.get("/health", response_model=HealthResponse)
def health_check(db: Session = Depends(get_db)) -> HealthResponse:
    """Verify service health, SQLite connectivity, and FTS5 availability."""
    settings = get_settings()
    db_ok = False
    fts5_ok = False
    try:
        db.execute(text("SELECT 1;"))
        db_ok = True
        fts5_ok = check_fts5_available(db)
    except Exception:
        db_ok = False

    return HealthResponse(
        status="ok" if db_ok else "degraded",
        app_name=settings.app_name,
        environment=settings.app_env,
        low_memory_mode=settings.low_memory_mode,
        database_connected=db_ok,
        fts5_available=fts5_ok,
    )


@router.get("/system/resources", response_model=SystemResourcesResponse)
def system_resources() -> SystemResourcesResponse:
    """Report current process RSS and system memory metrics."""
    settings = get_settings()
    snap = capture_memory_snapshot()
    return SystemResourcesResponse(
        low_memory_mode=settings.low_memory_mode,
        psutil_available=snap.psutil_available,
        process_rss_mb=snap.process_rss_mb,
        process_vms_mb=snap.process_vms_mb,
        system_total_mb=snap.system_total_mb,
        system_available_mb=snap.system_available_mb,
        system_percent=snap.system_percent,
    )
