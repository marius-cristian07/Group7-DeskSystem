"""Install or upgrade the schema selected by DATABASE_URL."""
import hashlib
import os
from contextlib import closing
from pathlib import Path

import psycopg2

DIRECTORY = Path(__file__).resolve().parent

# The first five migrations predate the version ledger. Recognize complete
# installations, and fail atomically if only some objects of a migration exist.
LEGACY = {
    1: ("desk", "desk_readings", "desk_errors", "desk_commands"),
    2: ("idx_desk_readings_history", "idx_desk_commands_history"),
    3: ("cleaning_schedules", "cleaning_schedule_desks", "cleaning_runs"),
    4: ("group_operations", "group_operation_desks", "desk_incidents",
        "idx_group_operations_history", "uq_desk_incidents_open", "idx_desk_incidents_history"),
    5: ("review_records", "idx_review_records_subject", "cleaning_runs.blocked_reason",
        "cleaning_runs.reviewed_at", "desk_incidents.acknowledged_at"),
}


def _exists(cursor, name):
    table, sep, column = name.partition(".")
    if sep:
        cursor.execute("""SELECT EXISTS (SELECT FROM information_schema.columns
            WHERE table_schema = current_schema() AND table_name = %s AND column_name = %s)""",
                       (table, column))
    else:
        cursor.execute("""SELECT EXISTS (SELECT FROM pg_class c JOIN pg_namespace n
            ON n.oid = c.relnamespace WHERE n.nspname = current_schema() AND c.relname = %s)""", (table,))
    return cursor.fetchone()[0]


def migrate(dsn):
    applied = []
    with closing(psycopg2.connect(dsn)) as conn, conn, conn.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(52002, 0)")
        cursor.execute("""CREATE TABLE IF NOT EXISTS desk_schema_versions
                          (version integer PRIMARY KEY, checksum text NOT NULL)""")
        cursor.execute("SELECT version, checksum FROM desk_schema_versions")
        known = dict(cursor.fetchall())
        for path in sorted(DIRECTORY.glob("[0-9][0-9][0-9]_*.sql")):
            version = int(path.name[:3])
            script = path.read_text(encoding="utf-8")
            digest = hashlib.sha256(script.encode("utf-8")).hexdigest()
            if version in known:
                if known[version] != digest:
                    raise ValueError(f"Previously applied migration {path.name} has changed")
                continue
            objects = [_exists(cursor, name) for name in LEGACY.get(version, ())]
            if any(objects) and not all(objects) and version != 2:
                raise ValueError(f"Partial legacy migration {path.name}. Inspect the schema before upgrading.")
            if not objects or not all(objects):
                cursor.execute(script)
            cursor.execute("INSERT INTO desk_schema_versions VALUES (%s, %s)", (version, digest))
            applied.append(version)
    return applied


if __name__ == "__main__":
    versions = migrate(os.environ["DATABASE_URL"])
    print("Schema ready.", "Recorded versions:", versions or "already current")
