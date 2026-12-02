# Save a validated simulator record as a historical snapshot in PostgreSQL.
# save_desk updates the desk identity, inserts a new reading, then attaches its errors.
# It returns the new reading ID. Repeated syncs add readings for the same desk.

"""Save desk readings and their errors in PostgreSQL."""

from .database import transaction
from .desk_identity import upsert_desk
from .desk_incident_repository import observe_reading

def save_desk(desk_record):
    """Save the desk, reading, and errors together, or roll back all of them."""
    with transaction() as cursor:
        upsert_desk(cursor, desk_record)
        state = desk_record["state"]
        usage = desk_record["usage"]
        errors = desk_record.get("lastErrors", [])
        seconds = [e["time_s"] for e in errors]
        codes = [e["errorCode"] for e in errors]
        if errors:
            cursor.execute(
                """INSERT INTO desk_error_events (desk_id, time_s, error_code)
                   SELECT DISTINCT %s, time_s, code FROM unnest(%s::integer[], %s::integer[]) AS e(time_s, code)
                   ON CONFLICT (desk_id, time_s, error_code) DO NOTHING""",
                (desk_record["desk_id"], seconds, codes),
            )
        cursor.execute(
            """
            INSERT INTO desk_readings (
                desk_id, position_mm, speed_mms, status,
                activations_counter, sit_stand_counter, is_position_lost,
                is_overload_protection_up, is_overload_protection_down,
                is_anti_collision, error_event_ids
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, ARRAY(
                SELECT e.event_id
                FROM unnest(%s::integer[], %s::integer[]) WITH ORDINALITY AS slot(time_s, code, num)
                JOIN desk_error_events e ON e.desk_id=%s AND e.time_s=slot.time_s AND e.error_code=slot.code
                ORDER BY slot.num
            ))
            RETURNING reading_id;
            """,
            (
                desk_record["desk_id"], state["position_mm"], state["speed_mms"],
                state["status"], usage["activationsCounter"], usage["sitStandCounter"],
                state["isPositionLost"], state["isOverloadProtectionUp"],
                state["isOverloadProtectionDown"], state["isAntiCollision"],
                seconds, codes, desk_record["desk_id"],
            ),
        )
        # RETURNING gives us the ID needed to link this snapshot to its errors.
        reading_id = cursor.fetchone()[0]

        observe_reading(cursor, desk_record["desk_id"], state, reading_id)
    return reading_id
