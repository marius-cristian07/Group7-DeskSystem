import logging

import httpx
import psycopg
from fastapi import FastAPI

from DeskSystemPROJECT.config import Settings
from DeskSystemPROJECT.UI.routes.health import HealthChecks, create_health_router

logger = logging.getLogger(__name__)

# httpx logs every request URL at INFO, and the simulator URL contains the API key.
logging.getLogger("httpx").setLevel(logging.WARNING)

SIMULATOR_TIMEOUT_SECONDS = 2


def check_database(database_url: str) -> bool:
    # DATABASE_URL uses the SQLAlchemy form; psycopg wants a plain libpq URL.
    conninfo = database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    try:
        with psycopg.connect(conninfo, connect_timeout=2) as connection:
            connection.execute("SELECT 1")
        return True
    except Exception as error:
        # Only the type: the message can contain the host and user.
        logger.warning("Database health check failed: %s", type(error).__name__)
        return False


def check_simulator(simulator_url: str, api_key: str) -> bool:
    url = f"{simulator_url.rstrip('/')}/api/v2/{api_key}/desks"
    try:
        response = httpx.get(url, timeout=SIMULATOR_TIMEOUT_SECONDS)
        return response.status_code == 200 and isinstance(response.json(), list)
    except Exception as error:
        # Only the type: httpx error messages contain the URL, and the URL contains the key.
        logger.warning("Simulator health check failed: %s", type(error).__name__)
        return False


def create_app(settings: Settings | None = None, checks: HealthChecks | None = None) -> FastAPI:
    if checks is None:
        settings = settings or Settings()
        database_url = settings.database_url.get_secret_value()
        simulator_url = settings.simulator_url
        api_key = settings.simulator_api_key.get_secret_value()
        checks = HealthChecks(
            database=lambda: check_database(database_url),
            simulator=lambda: check_simulator(simulator_url, api_key),
        )

    app = FastAPI(title="Smart Office Desk Coordination")
    app.include_router(create_health_router(checks), prefix="/api")
    return app


app = create_app()
