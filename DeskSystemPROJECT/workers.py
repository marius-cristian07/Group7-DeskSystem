import logging
import threading

from DeskSystemPROJECT.Domain.monitoring_service import MonitoringService

logger = logging.getLogger(__name__)


class Workers:
    """Runs the monitor loop in one daemon thread. Services do one step per call; this loops."""

    def __init__(self, monitoring: MonitoringService, interval: float) -> None:
        self._monitoring = monitoring
        self._interval = interval
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._stopping.clear()
        self._thread = threading.Thread(target=self._run_monitor, name="monitor", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stopping.set()
        if self._thread is not None:
            self._thread.join(timeout=10)
            self._thread = None

    def _run_monitor(self) -> None:
        while not self._stopping.is_set():
            try:
                self._monitoring.poll_once()
            except Exception:
                # One bad poll (database restart, unexpected data) must not end monitoring.
                logger.exception("Monitor poll failed")
            self._stopping.wait(self._interval)
