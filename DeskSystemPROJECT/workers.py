import logging
import threading
from collections.abc import Callable

from DeskSystemPROJECT.Domain.claim_service import ClaimService
from DeskSystemPROJECT.Domain.monitoring_service import MonitoringService
from DeskSystemPROJECT.Domain.movement_engine import MovementEngine

logger = logging.getLogger(__name__)


class Workers:
    """Runs the monitor and the engine loops in daemon threads. Services do one step per call;
    this loops."""

    def __init__(
        self,
        monitoring: MonitoringService,
        poll_interval: float,
        engine: MovementEngine,
        claims: ClaimService,
        engine_interval: float,
    ) -> None:
        self._monitoring = monitoring
        self._poll_interval = poll_interval
        self._engine = engine
        self._claims = claims
        self._engine_interval = engine_interval
        self._stopping = threading.Event()
        self._threads: list[threading.Thread] = []

    def start(self) -> None:
        if self._threads:
            return
        self._stopping.clear()
        self._threads = [
            threading.Thread(target=self._run_monitor, name="monitor", daemon=True),
            threading.Thread(target=self._run_engine, name="engine", daemon=True),
        ]
        for thread in self._threads:
            thread.start()

    def stop(self) -> None:
        self._stopping.set()
        for thread in self._threads:
            thread.join(timeout=10)
        self._threads = []

    def _loop(self, steps: list[tuple[str, Callable[[], object]]], interval: float) -> None:
        while not self._stopping.is_set():
            for name, step in steps:
                try:
                    step()
                except Exception:
                    # One bad step (database restart, unexpected data) must not end the loop,
                    # and a failing step must not keep the other one from running.
                    logger.exception("%s failed", name)
            self._stopping.wait(interval)

    def _run_monitor(self) -> None:
        self._loop([("Monitor poll", self._monitoring.poll_once)], self._poll_interval)

    def _run_engine(self) -> None:
        self._loop(
            [
                ("Movement engine tick", self._engine.tick),
                ("Claim expiry", self._claims.release_expired),
            ],
            self._engine_interval,
        )
