from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from DeskSystemPROJECT.config import Settings
from DeskSystemPROJECT.Data.clock import SystemClock
from DeskSystemPROJECT.Data.database import Database
from DeskSystemPROJECT.Data.unit_of_work import SqlUnitOfWork
from DeskSystemPROJECT.Data.wifi2ble_client import Wifi2BleClient
from DeskSystemPROJECT.Domain.monitoring_service import MonitoringService
from DeskSystemPROJECT.UI.routes.health import HealthChecks, create_health_router
from DeskSystemPROJECT.workers import Workers


def create_app(
    settings: Settings | None = None,
    checks: HealthChecks | None = None,
    start_workers: bool = True,
) -> FastAPI:
    workers: Workers | None = None
    if checks is None or start_workers:
        settings = settings or Settings()
        database = Database(settings.database_url.get_secret_value())
        gateway = Wifi2BleClient(settings.simulator_url, settings.simulator_api_key.get_secret_value())
        if checks is None:
            checks = HealthChecks(database=database.ping, simulator=gateway.ping)
        if start_workers:
            monitoring = MonitoringService(
                gateway=gateway,
                uow_factory=lambda: SqlUnitOfWork(database.session_factory),
                clock=SystemClock(),
                heartbeat_s=settings.reading_heartbeat_seconds,
            )
            workers = Workers(monitoring, settings.poll_interval_seconds)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if workers is not None:
            workers.start()
        try:
            yield
        finally:
            if workers is not None:
                workers.stop()

    app = FastAPI(title="Smart Office Desk Coordination", lifespan=lifespan)
    app.include_router(create_health_router(checks), prefix="/api")
    return app


app = create_app()
