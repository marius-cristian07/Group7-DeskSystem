"""Shared pytest setup for the Sprint 2 tests."""
import os
from contextlib import closing
from uuid import uuid4
from pathlib import Path
from urllib.parse import urlsplit

import psycopg2
from psycopg2 import sql
from psycopg2.extensions import make_dsn
import pytest

PROJECT_DIR = Path(__file__).resolve().parents[1]
REPOSITORY_DIR = PROJECT_DIR.parent



@pytest.fixture(autouse=True)
def isolate_developer_settings(monkeypatch):
    for key in tuple(os.environ):
        if key == "DATABASE_URL" or key.startswith(("CLEANING_", "GROUP_", "DESK_PICO_")):
            monkeypatch.delenv(key)


@pytest.fixture(scope="session")
def test_database_url():
    """Require a dedicated database so tests cannot erase real project data."""
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL tests")

    database_name = urlsplit(url).path.lstrip("/")
    if not database_name.endswith("_test"):
        pytest.fail(
            "Safety check: TEST_DATABASE_URL must point to a database whose "
            "name ends in '_test' (for example group7_desksystem_test)."
        )
    return url


@pytest.fixture
def isolated_schema_url(test_database_url):
    """Every test owns its namespace, even on a previously used disposable DB."""
    schema = "desk_test_" + uuid4().hex
    namespace = sql.Identifier(schema)
    with closing(psycopg2.connect(test_database_url)) as admin:
        with admin, admin.cursor() as cursor:
            cursor.execute(sql.SQL("CREATE SCHEMA {}").format(namespace))
        try:
            yield make_dsn(test_database_url, options=f"-csearch_path={schema}")
        finally:
            with admin, admin.cursor() as cursor:
                cursor.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(namespace))


@pytest.fixture
def postgres_test_db(monkeypatch, isolated_schema_url):
    from database.migrate import migrate

    monkeypatch.setenv("DATABASE_URL", isolated_schema_url)
    migrate(isolated_schema_url)


@pytest.fixture
def query_test_db(isolated_schema_url, postgres_test_db):
    def query(statement, params=None):
        with closing(psycopg2.connect(isolated_schema_url)) as connection, connection.cursor() as cursor:
            cursor.execute(statement, params)
            return cursor.fetchall()
    return query
