from pydantic import SecretStr
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # SecretStr keeps the password and the key out of reprs, tracebacks and logs.
    database_url: SecretStr
    simulator_url: str = "http://simulator:8000"
    simulator_api_key: SecretStr
