"""Shared pytest setup for the Sprint 2 tests."""
import os
from urllib.parse import urlsplit

import psycopg2
import pytest

from DeskSystemPROJECT.Data.migrations import migrate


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


@pytest.fixture(scope="session")
def create_test_schema(test_database_url):
    """Run the same migrations as the launcher in the disposable test database."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("DATABASE_URL", test_database_url)
        migrate()


@pytest.fixture
def postgres_test_db(monkeypatch, test_database_url, create_test_schema):
    """Use the test database and clear rows before each test."""

    monkeypatch.setenv("DATABASE_URL", test_database_url)

    with psycopg2.connect(test_database_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "TRUNCATE office_accounts, cleaning_schedules, review_records, desk_incidents, group_operation_desks, "
                "group_operations, desk_commands, desk_errors, "
                "desk_readings, desk RESTART IDENTITY CASCADE;"
            )


@pytest.fixture
def query_test_db(test_database_url, postgres_test_db):
    """Small helper for inspecting persisted rows in assertions."""
    def query(sql, params=None):
        with psycopg2.connect(test_database_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute(sql, params)
                return cursor.fetchall()
    return query
