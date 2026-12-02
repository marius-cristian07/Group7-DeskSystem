"""Apply the numbered SQL files atomically, including upgrades from manual setup."""

from pathlib import Path
from .database import DatabaseError, transaction

DIRECTORY = Path(__file__).resolve().parents[2] / "database"
MANUAL_TABLES = {
    1: {"desk", "desk_readings", "desk_commands", "desk_errors"},
    3: {"cleaning_schedules", "cleaning_schedule_desks", "cleaning_runs"},
    4: {"group_operations", "group_operation_desks", "desk_incidents"},
    5: {"review_records"},
}


def migrate():
    applied = []
    with transaction() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(7421062)")
        cursor.execute(
            "CREATE TABLE IF NOT EXISTS schema_versions (version integer PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
        )
        cursor.execute("SELECT version FROM schema_versions")
        known = {version for (version,) in cursor.fetchall()}
        cursor.execute("SELECT tablename FROM pg_tables WHERE schemaname=current_schema()")
        tables = {name for (name,) in cursor.fetchall()}
        for path in sorted(DIRECTORY.glob("[0-9][0-9][0-9]_*.sql")):
            version = int(path.name[:3])
            if version in known:
                continue
            expected = MANUAL_TABLES.get(version, set())
            if expected & tables and not expected <= tables:
                raise DatabaseError(
                    f"Partial legacy migration {version}: missing {', '.join(sorted(expected - tables))}"
                )
            if not expected or not expected <= tables:
                cursor.execute(path.read_text(encoding="utf-8-sig"))
            cursor.execute("INSERT INTO schema_versions(version) VALUES (%s)", (version,))
            applied.append(version)
    return applied


if __name__ == "__main__":
    print("Schema ready. Applied versions:", migrate())
