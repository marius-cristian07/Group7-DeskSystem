from collections.abc import Callable
from dataclasses import dataclass

from fastapi import APIRouter
from fastapi.responses import JSONResponse


@dataclass(frozen=True)
class HealthChecks:
    """Each callable returns True when its dependency answers."""

    database: Callable[[], bool]
    simulator: Callable[[], bool]


def create_health_router(checks: HealthChecks) -> APIRouter:
    router = APIRouter()

    # A plain def runs in the thread pool, so the blocking checks do not stall the server.
    @router.get("/health")
    def health() -> JSONResponse:
        database_ok = checks.database()
        simulator_ok = checks.simulator()
        body = {
            "status": "ok" if database_ok else "unavailable",
            "database": "ok" if database_ok else "unreachable",
            # The backend still serves its own data while the simulator is away.
            "simulator": "ok" if simulator_ok else "unreachable",
        }
        return JSONResponse(body, status_code=200 if database_ok else 503)

    return router
