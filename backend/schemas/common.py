"""Shared Pydantic response schemas."""

from typing import Generic, TypeVar

from pydantic import BaseModel, Field


T = TypeVar("T")


class PaginatedResponse(BaseModel, Generic[T]):
    """Standard paginated list envelope."""

    items: list[T]
    total: int = Field(ge=0)
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)


class HealthResponse(BaseModel):
    """Service health and capability status."""

    status: str
    app_name: str
    environment: str
    low_memory_mode: bool
    database_connected: bool
    fts5_available: bool
    phase: str = "phase_6_frontend_dashboard"


class SystemResourcesResponse(BaseModel):
    """Live process and host RAM metrics."""

    low_memory_mode: bool
    psutil_available: bool
    process_rss_mb: float | None = None
    process_vms_mb: float | None = None
    system_total_mb: float | None = None
    system_available_mb: float | None = None
    system_percent: float | None = None
