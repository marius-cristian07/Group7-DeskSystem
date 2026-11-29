# Shared PostgreSQL access for the reading and command repositories.
# Use 'with transaction() as cursor' to run related queries together: either all
# queries commit or they roll back on failure, and the connection is always closed.

"""Connection and transaction handling shared by the repositories."""

from contextlib import contextmanager
import os

import psycopg2


class DatabaseError(Exception):
    """The database could not be reached or a query failed."""


def get_database_connection():
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise DatabaseError("DATABASE_URL is not set. Add it before saving desk data.")
    try:
        return psycopg2.connect(database_url, connect_timeout=5)
    except psycopg2.Error as error:
        raise DatabaseError(f"Failed to connect to PostgreSQL: {error}") from None


@contextmanager
def transaction():
    connection = get_database_connection()
    try:
        # psycopg commits on success and rolls back on an exception. Closing the
        # connection is separate; its context manager does not do that for us.
        with connection, connection.cursor() as cursor:
            # The repository runs its queries here, inside this transaction.
            cursor.execute("SET LOCAL statement_timeout = '10s'")
            cursor.execute("SET LOCAL lock_timeout = '5s'")
            yield cursor
    except psycopg2.Error as error:
        raise DatabaseError(f"Database operation failed: {error}") from None
    finally:
        connection.close()


class BackendAlreadyRunning(RuntimeError):
    """A second process must never run recovery against a live owner."""


def acquire_backend_owner():
    """Hold one session-level lock for the lifetime of this backend process."""
    connection = get_database_connection()
    try:
        connection.autocommit = True
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_lock(52002, 3)")
            if not cursor.fetchone()[0]:
                raise BackendAlreadyRunning("This database already has an active desk backend.")
        return connection
    except BaseException:
        connection.close()
        raise
