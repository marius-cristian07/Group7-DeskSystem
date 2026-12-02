from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import make_url, text

from DeskSystemPROJECT.config import Settings
from DeskSystemPROJECT.Data.database import Database
from DeskSystemPROJECT.Tests.fakes import FakeClock, FakeGateway, FakeUowFactory

ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def uow_factory() -> FakeUowFactory:
    return FakeUowFactory()


@pytest.fixture
def gateway(uow_factory: FakeUowFactory) -> FakeGateway:
    fake = FakeGateway()
    fake.transaction_open = lambda: uow_factory.active
    return fake


@pytest.fixture(scope="session")
def database_url() -> str:
    secret = Settings().test_database_url
    if secret is None:
        pytest.skip("TEST_DATABASE_URL is not set")
    url = secret.get_secret_value()
    name = make_url(url).database or ""
    # The tests truncate every table; never let them near a real database.
    if not name.endswith("_test"):
        pytest.fail(f"Refusing to use database {name!r}: the name must end in _test")
    config = Config(str(ALEMBIC_INI))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")
    return url


@pytest.fixture(scope="session")
def database(database_url: str):
    db = Database(database_url)
    yield db
    db.engine.dispose()


@pytest.fixture
def db(database: Database) -> Database:
    with database.engine.begin() as connection:
        connection.execute(text("TRUNCATE desk_errors, desk_readings, desks RESTART IDENTITY CASCADE"))
    return database
