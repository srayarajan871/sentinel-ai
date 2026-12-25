"""Lightweight process memory monitoring helper."""

from dataclasses import dataclass
import os

try:
    import psutil  # type: ignore[import-untyped]
except ImportError:  # pragma: no cover - optional fallback
    psutil = None


@dataclass(frozen=True)
class MemorySnapshot:
    """Point-in-time memory usage snapshot in megabytes."""

    process_rss_mb: float | None
    process_vms_mb: float | None
    system_total_mb: float | None
    system_available_mb: float | None
    system_percent: float | None
    psutil_available: bool


def capture_memory_snapshot() -> MemorySnapshot:
    """Capture current process and system RAM metrics if psutil is installed."""
    if psutil is None:
        return MemorySnapshot(
            process_rss_mb=None,
            process_vms_mb=None,
            system_total_mb=None,
            system_available_mb=None,
            system_percent=None,
            psutil_available=False,
        )

    proc = psutil.Process(os.getpid())
    mem = proc.memory_info()
    vm = psutil.virtual_memory()
    return MemorySnapshot(
        process_rss_mb=round(mem.rss / (1024 * 1024), 2),
        process_vms_mb=round(mem.vms / (1024 * 1024), 2),
        system_total_mb=round(vm.total / (1024 * 1024), 2),
        system_available_mb=round(vm.available / (1024 * 1024), 2),
        system_percent=round(vm.percent, 1),
        psutil_available=True,
    )
