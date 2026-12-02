import pytest

from DeskSystemPROJECT.Data.database import DatabaseError
from DeskSystemPROJECT.Data.desk_repository import save_desk


@pytest.fixture
def desk_record():
    return {
        "desk_id": "test-desk-001",
        "config": {"name": "Test desk", "manufacturer": "LINAK"},
        "state": {
            "position_mm": 720,
            "speed_mms": 0,
            "status": "Normal",
            "isPositionLost": False,
            "isOverloadProtectionUp": False,
            "isOverloadProtectionDown": False,
            "isAntiCollision": False,
        },
        "usage": {"activationsCounter": 12, "sitStandCounter": 4},
        "lastErrors": [{"time_s": 123, "errorCode": 93}],
    }


def test_new_desk_and_second_reading_do_not_duplicate_desk(
    desk_record, query_test_db
):
    first_reading_id = save_desk(desk_record)

    # Same desk, but updated metadata and a different observation.
    second_record = {
        **desk_record,
        "config": {"name": "Updated desk name", "manufacturer": "LINAK"},
        "state": {**desk_record["state"], "position_mm": 900},
        "lastErrors": [],
    }
    second_reading_id = save_desk(second_record)

    assert second_reading_id != first_reading_id
    assert query_test_db("SELECT COUNT(*) FROM desk;") == [(1,)]
    assert query_test_db(
        "SELECT name, manufacturer FROM desk WHERE desk_id = %s;",
        (desk_record["desk_id"],),
    ) == [("Updated desk name", "LINAK")]
    assert query_test_db(
        "SELECT position_mm FROM desk_readings "
        "WHERE desk_id = %s ORDER BY reading_id;",
        (desk_record["desk_id"],),
    ) == [(720,), (900,)]

    # Errors belong to the reading that contained them, not just to the desk.
    assert query_test_db(
        "SELECT e.time_s, e.error_code FROM desk_reading_errors e "
        "WHERE e.reading_id = %s;",
        (first_reading_id,),
    ) == [(123, 93)]
    assert query_test_db(
        "SELECT COUNT(*) FROM desk_reading_errors WHERE reading_id = %s;",
        (second_reading_id,),
    ) == [(0,)]


def test_failed_error_insert_rolls_back_desk_and_reading(desk_record, query_test_db):
    # errorCode is an integer column. This invalid value makes PostgreSQL reject
    # the error event, inside the same transaction as the desk and reading.
    broken_record = {
        **desk_record,
        "lastErrors": [{"time_s": 123, "errorCode": "not-an-integer"}],
    }

    with pytest.raises(DatabaseError):
        save_desk(broken_record)

    assert query_test_db("SELECT COUNT(*) FROM desk;") == [(0,)]
    assert query_test_db("SELECT COUNT(*) FROM desk_readings;") == [(0,)]
    assert query_test_db("SELECT COUNT(*) FROM desk_errors;") == [(0,)]
def test_overlapping_error_windows_share_events_and_preserve_order(desk_record, query_test_db):
    from DeskSystemPROJECT.Data.desk_history_repository import get_desk_readings
    first = save_desk(desk_record)
    second = save_desk(desk_record)
    new = {"time_s": 200, "errorCode": 93}
    third = save_desk({**desk_record, "lastErrors": [new, *desk_record["lastErrors"]]})
    assert query_test_db("SELECT count(*) FROM desk_error_events") == [(2,)]
    rows = get_desk_readings(desk_record["desk_id"])
    grouped = {r["reading_id"]: [(error["error_index"], error["time_s"]) for error in r["errors"]] for r in rows}
    assert grouped == {first: [(0, 123)], second: [(0, 123)], third: [(0, 200), (1, 123)]}

def test_event_migration_preserves_legacy_error_indices(test_database_url):
    from pathlib import Path
    import psycopg2
    from psycopg2 import sql
    from uuid import uuid4

    scripts = Path(__file__).resolve().parents[2] / "database"
    connection = psycopg2.connect(test_database_url)
    try:
        with connection.cursor() as cur:
            schema = sql.Identifier("legacy_" + uuid4().hex)
            cur.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
            cur.execute(sql.SQL("SET LOCAL search_path TO {}").format(schema))
            cur.execute((scripts / "001_initial_schema.sql").read_text())
            cur.execute("INSERT INTO desk VALUES ('old','Desk','LINAK')")
            cur.execute("""INSERT INTO desk_readings
                (desk_id,position_mm,speed_mms,status,activations_counter,sit_stand_counter,
                 is_position_lost,is_overload_protection_up,is_overload_protection_down,is_anti_collision)
                VALUES ('old',720,0,'Normal',0,0,false,false,false,false) RETURNING reading_id""")
            reading_id, = cur.fetchone()
            cur.execute("INSERT INTO desk_errors(reading_id,error_index,time_s,error_code) VALUES (%s,3,200,93)",
                        (reading_id,))
            cur.execute((scripts / "008_error_events.sql").read_text())
            cur.execute("SELECT reading_id,error_index,time_s,error_code FROM desk_reading_errors")
            assert cur.fetchall() == [(reading_id,3,200,93)]
            cur.execute("SELECT desk_id,time_s,error_code FROM desk_error_events")
            assert cur.fetchall() == [('old',200,93)]
    finally:
        connection.rollback()
        connection.close()
