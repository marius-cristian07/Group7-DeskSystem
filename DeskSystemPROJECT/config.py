from datetime import time

from pydantic import SecretStr
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # SecretStr keeps the password and the key out of reprs, tracebacks and logs.
    database_url: SecretStr
    test_database_url: SecretStr | None = None
    simulator_url: str = "http://simulator:8000"
    simulator_api_key: SecretStr
    poll_interval_seconds: float = 1
    stale_after_seconds: float = 5
    reading_heartbeat_seconds: float = 60
    office_timezone: str = "Europe/Copenhagen"
    session_hours: float = 12
    claim_release_time: time = time(18, 0)
    engine_tick_seconds: float = 0.5
    command_timeout_seconds: float = 45
