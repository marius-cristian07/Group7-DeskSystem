import sys
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager

from fastapi import FastAPI

from DeskSystemPROJECT.config import Settings
from DeskSystemPROJECT.Data.clock import SystemClock
from DeskSystemPROJECT.Data.database import Database
from DeskSystemPROJECT.Data.unit_of_work import SqlUnitOfWork
from DeskSystemPROJECT.Data.wifi2ble_client import Wifi2BleClient
from DeskSystemPROJECT.Domain.auth_service import AuthService
from DeskSystemPROJECT.Domain.desk_service import DeskService
from DeskSystemPROJECT.Domain.monitoring_service import MonitoringService
from DeskSystemPROJECT.Domain.ports import Clock, UowFactory
from DeskSystemPROJECT.UI import cli
from DeskSystemPROJECT.UI.errors import register_error_handlers
from DeskSystemPROJECT.UI.routes import auth, desks, errors, users
from DeskSystemPROJECT.UI.routes.health import HealthChecks, create_health_router
from DeskSystemPROJECT.workers import Workers


def create_app(
    settings: Settings | None = None,
    checks: HealthChecks | None = None,
    start_workers: bool = True,
    uow_factory: UowFactory | None = None,
    clock: Clock | None = None,
) -> FastAPI:
    settings = settings or Settings()
    clock = clock or SystemClock()
    # Neither object connects until it is used.
    database = Database(settings.database_url.get_secret_value())
    gateway = Wifi2BleClient(settings.simulator_url, settings.simulator_api_key.get_secret_value())
    if uow_factory is None:
        uow_factory = lambda: SqlUnitOfWork(database.session_factory)  # noqa: E731
    if checks is None:
        checks = HealthChecks(database=database.ping, simulator=gateway.ping)

    workers: Workers | None = None
    if start_workers:
        monitoring = MonitoringService(
            gateway=gateway,
            uow_factory=uow_factory,
            clock=clock,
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
    app.state.auth_service = AuthService(uow_factory, clock, settings.session_hours)
    app.state.desk_service = DeskService(uow_factory, clock, settings.stale_after_seconds)
    app.state.session_seconds = settings.session_hours * 3600
    register_error_handlers(app)
    app.include_router(create_health_router(checks), prefix="/api")
    for module in (auth, users, desks, errors):
        app.include_router(module.router, prefix="/api")
    return app


def run_cli(argv: Sequence[str]) -> int:
    settings = Settings()
    database = Database(settings.database_url.get_secret_value())
    service = AuthService(
        lambda: SqlUnitOfWork(database.session_factory), SystemClock(), settings.session_hours
    )
    try:
        return cli.run(argv, service)
    finally:
        database.engine.dispose()


# Command-line mode exits before the app exists, so no worker or simulator client is created.
if __name__ == "__main__":
    sys.exit(run_cli(sys.argv[1:]))

app = create_app()
