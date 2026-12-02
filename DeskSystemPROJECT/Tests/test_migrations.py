"""Upgrade the manually installed Sprint 2 schema without changing old history."""

import uuid
import psycopg2
from psycopg2 import sql
from psycopg2.extensions import make_dsn

from DeskSystemPROJECT.Data.database import transaction
from DeskSystemPROJECT.Data.migrations import DIRECTORY, migrate


def test_manual_schema_upgrade_preserves_and_adopts_history(test_database_url, monkeypatch):
    namespace = "legacy_" + uuid.uuid4().hex
    with psycopg2.connect(test_database_url) as connection:
        with connection.cursor() as cur:
            cur.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(namespace)))
    monkeypatch.setenv(
        "DATABASE_URL", make_dsn(test_database_url, options="-c search_path=" + namespace)
    )
    try:
        with transaction() as cur:
            cur.execute((DIRECTORY / "001_initial_schema.sql").read_text())
            cur.execute("INSERT INTO desk VALUES ('old','Original desk','LINAK')")
            cur.execute(
                "INSERT INTO desk_commands(desk_id,target_position_mm,status) VALUES ('old',800,'accepted')"
            )
            cur.execute("""INSERT INTO desk_readings(desk_id,position_mm,speed_mms,status,activations_counter,
                           sit_stand_counter,is_position_lost,is_overload_protection_up,is_overload_protection_down,is_anti_collision)
                           VALUES ('old',740,0,'Normal',10,3,false,false,false,false) RETURNING reading_id""")
            reading = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO desk_errors(reading_id,error_index,time_s,error_code) VALUES (%s,0,20,93)",
                (reading,),
            )
        assert migrate() and migrate() == []
        with transaction() as cur:
            cur.execute("SELECT target_position_mm,status FROM desk_commands")
            assert cur.fetchall() == [(800, "accepted")]
            cur.execute("SELECT reading_id,time_s,error_code FROM desk_reading_errors")
            assert cur.fetchall() == [(reading, 20, 93)]
            cur.execute("SELECT to_regclass('cleaning_runs'),to_regclass('office_accounts')")
            assert all(cur.fetchone())
    finally:
        with psycopg2.connect(test_database_url) as connection:
            with connection.cursor() as cur:
                cur.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(namespace)))
