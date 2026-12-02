"""PostgreSQL storage for S5-2 cleaning schedules and runs."""

import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from ..Domain.cleaning_schedule_validation import schedules_overlap
from ..Domain.cleaning_schedule_timing import get_window_utc
from .database import transaction
from .review_repository import describe_blockers, find_start_blockers, lock_review_state

logger = logging.getLogger(__name__)


class ScheduleConflictError(Exception):
    """Two enabled schedules would control a desk at overlapping times."""


class ScheduleBusyError(Exception):
    """A schedule cannot be edited while its run needs attention."""


def _lock_schedule_changes(cursor):
    """Serialize schedule edits so simultaneous HTTP requests cannot bypass conflict checks."""
    cursor.execute("SELECT pg_advisory_xact_lock(52002, 1)")


def _check_conflicts(cursor, desk_ids, start_time, end_time, ignore_id=None):
    cursor.execute(
        """
        SELECT DISTINCT s.schedule_id, s.start_time, s.end_time, s.timezone
        FROM cleaning_schedules AS s
        JOIN cleaning_schedule_desks AS sd ON sd.schedule_id = s.schedule_id
        WHERE s.is_enabled = TRUE
          AND sd.desk_id = ANY(%s)
          AND (%s IS NULL OR s.schedule_id <> %s)
        """,
        (desk_ids, ignore_id, ignore_id),
    )
    for schedule_id, existing_start, existing_end, existing_zone in cursor.fetchall():
        if existing_zone != "Europe/Copenhagen" or schedules_overlap(
            start_time, end_time, existing_start, existing_end
        ):
            raise ScheduleConflictError(f"Conflicts with schedule {schedule_id}")


def create_schedule(
    name, cleaning_height_mm, return_height_mm, start_time, end_time, timezone, desk_ids,
    is_enabled=True, kind="cleaning",
):
    """Create a schedule together with its desks in one transaction."""
    with transaction() as cursor:
        _lock_schedule_changes(cursor)
        if is_enabled:
            _check_conflicts(cursor, desk_ids, start_time, end_time)
        cursor.execute(
            """
            INSERT INTO cleaning_schedules (
                name, cleaning_height_mm, return_height_mm,
                start_time, end_time, timezone, is_enabled, kind
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING schedule_id
            """,
            (name, cleaning_height_mm, return_height_mm, start_time, end_time, timezone, is_enabled, kind),
        )
        schedule_id = cursor.fetchone()[0]
        for desk_id in desk_ids:
            cursor.execute(
                "INSERT INTO cleaning_schedule_desks (schedule_id, desk_id) VALUES (%s, %s)",
                (schedule_id, desk_id),
            )
    return schedule_id


def _read_schedule(cursor, schedule_id):
    cursor.execute("SELECT * FROM cleaning_schedules WHERE schedule_id = %s", (schedule_id,))
    row = cursor.fetchone()
    if row is None:
        return None
    columns = [column[0] for column in cursor.description]
    result = dict(zip(columns, row))
    cursor.execute(
        "SELECT desk_id FROM cleaning_schedule_desks WHERE schedule_id = %s ORDER BY desk_id",
        (schedule_id,),
    )
    result["desk_ids"] = [item[0] for item in cursor.fetchall()]
    return result


def get_schedule(schedule_id):
    with transaction() as cursor:
        return _read_schedule(cursor, schedule_id)


def list_schedules():
    with transaction() as cursor:
        cursor.execute("SELECT schedule_id FROM cleaning_schedules ORDER BY schedule_id")
        ids = [row[0] for row in cursor.fetchall()]
        return [_read_schedule(cursor, schedule_id) for schedule_id in ids]


def _has_active_run(cursor, schedule_id):
    cursor.execute(
        """
        SELECT EXISTS (
            SELECT 1 FROM cleaning_runs
            WHERE schedule_id = %s
              AND status IN ('raising', 'cleaning', 'returning', 'needs_review')
        )
        """,
        (schedule_id,),
    )
    return cursor.fetchone()[0]


def schedule_has_active_run(schedule_id):
    with transaction() as cursor:
        return _has_active_run(cursor, schedule_id)


def update_schedule(
    schedule_id, name, cleaning_height_mm, return_height_mm,
    start_time, end_time, timezone, desk_ids,
    is_enabled=None, kind="cleaning",
):
    """Update safely: lock the schedule and reject edits while a run is active."""
    with transaction() as cursor:
        _lock_schedule_changes(cursor)
        cursor.execute(
            "SELECT is_enabled FROM cleaning_schedules WHERE schedule_id = %s FOR UPDATE",
            (schedule_id,),
        )
        row = cursor.fetchone()
        if row is None:
            return False
        if _has_active_run(cursor, schedule_id):
            raise ScheduleBusyError("Cannot edit a schedule with an active or uncertain cleaning run")
        enabled = row[0] if is_enabled is None else is_enabled
        if enabled:
            _check_conflicts(cursor, desk_ids, start_time, end_time, ignore_id=schedule_id)

        cursor.execute(
            """
            UPDATE cleaning_schedules
            SET name = %s, cleaning_height_mm = %s, return_height_mm = %s,
                start_time = %s, end_time = %s, timezone = %s, is_enabled = %s, kind = %s
            WHERE schedule_id = %s
            """,
            (name, cleaning_height_mm, return_height_mm,
             start_time, end_time, timezone, enabled, kind, schedule_id),
        )
        cursor.execute(
            "DELETE FROM cleaning_schedule_desks WHERE schedule_id = %s", (schedule_id,)
        )
        for desk_id in desk_ids:
            cursor.execute(
                "INSERT INTO cleaning_schedule_desks (schedule_id, desk_id) VALUES (%s, %s)",
                (schedule_id, desk_id),
            )
    return True


def disable_schedule(schedule_id):
    """Disable future starts, without stopping the currently active run."""
    with transaction() as cursor:
        cursor.execute(
            """
            UPDATE cleaning_schedules SET is_enabled = FALSE
            WHERE schedule_id = %s RETURNING schedule_id
            """,
            (schedule_id,),
        )
        return cursor.fetchone() is not None


def list_cleaning_runs(limit=30, offset=0):
    with transaction() as cursor:
        cursor.execute(
            """
            SELECT r.*, s.name AS schedule_name, s.timezone
            FROM cleaning_runs r JOIN cleaning_schedules s USING (schedule_id)
            ORDER BY r.occurrence_date DESC, r.run_id DESC LIMIT %s OFFSET %s
            """, (limit, offset),
        )
        names = [column[0] for column in cursor.description]
        return [dict(zip(names, row)) for row in cursor.fetchall()]


def claimed_occurrence_dates(schedule_id, since):
    with transaction() as cursor:
        cursor.execute(
            "SELECT occurrence_date FROM cleaning_runs WHERE schedule_id = %s AND occurrence_date >= %s",
            (schedule_id, since),
        )
        return {row[0] for row in cursor.fetchall()}


def claim_cleaning_start(schedule_id, occurrence_date, scheduled_start_utc, expected_schedule):
    """Claim one daily start. Lock schedule to serialize with edits and disable.

    A start is refused, and recorded as a blocked run, while any desk of the schedule has an
    unresolved cleaning run, group operation or desk incident (S6-3). That includes problems
    that came from other schedules sharing the desk."""
    with transaction() as cursor:
        # Same lock as resolutions and group-operation writes. It is taken first, so every
        # transaction takes the locks in the same order.
        lock_review_state(cursor)
        cursor.execute(
            """
            SELECT is_enabled, created_at, kind, start_time, timezone FROM cleaning_schedules
            WHERE schedule_id = %s FOR UPDATE
            """,
            (schedule_id,),
        )
        schedule = cursor.fetchone()
        if schedule is None or not schedule[0]:
            return None
        # A schedule created after today's start must not move immediately.
        if scheduled_start_utc is not None and schedule[1] > scheduled_start_utc:
            return None
        # Editing the clock, targets or desk list between polling and claiming
        # invalidates the action. Active runs then hold the schedule immutable.
        current = _read_schedule(cursor, schedule_id)
        if current != expected_schedule:
            return None
        cursor.execute("SELECT 1 FROM cleaning_runs WHERE schedule_id=%s AND occurrence_date=%s",
                       (schedule_id, occurrence_date))
        if cursor.fetchone():
            return None
        start_at, end_at = get_window_utc(current, occurrence_date)
        if start_at != scheduled_start_utc:
            return None
        snapshot = (schedule_id, occurrence_date, current["kind"], current["desk_ids"],
                    start_at, end_at, current["cleaning_height_mm"], current["return_height_mm"])
        blockers = find_start_blockers(cursor, current["desk_ids"])
        if blockers:
            # The occurrence is used up. Resolving later never starts it, so no catch-up movement.
            reason = describe_blockers(blockers)
            cursor.execute(
                """
                INSERT INTO cleaning_runs (schedule_id, occurrence_date, kind, desk_ids, start_at, end_at, cleaning_height_mm, return_height_mm, status, blocked_reason)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'blocked', %s)
                ON CONFLICT (schedule_id, occurrence_date) DO NOTHING
                RETURNING run_id
                """,
                (*snapshot, reason),
            )
            if cursor.fetchone():
                logger.warning("Cleaning schedule %s on %s: %s", schedule_id, occurrence_date, reason)
            return None
        cursor.execute(
            """
            INSERT INTO cleaning_runs (schedule_id, occurrence_date, kind, desk_ids, start_at, end_at, cleaning_height_mm, return_height_mm, status)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'raising')
            ON CONFLICT (schedule_id, occurrence_date) DO NOTHING
            RETURNING run_id
            """,
            snapshot,
        )
        row = cursor.fetchone()
        return row[0] if row else None


def claim_missed_start(schedule_id, occurrence_date, scheduled_start_utc):
    """Record a missed start for review, never perform a catch-up movement."""
    with transaction() as cursor:
        cursor.execute(
            """
            SELECT is_enabled, created_at, kind, start_time, timezone FROM cleaning_schedules
            WHERE schedule_id = %s FOR UPDATE
            """,
            (schedule_id,),
        )
        schedule = cursor.fetchone()
        if schedule is None or not schedule[0] or schedule[1] > scheduled_start_utc:
            return None
        expected = datetime.combine(occurrence_date, schedule[3], ZoneInfo(schedule[4]))
        if expected.astimezone(timezone.utc) != scheduled_start_utc:
            return None
        cursor.execute(
            """
            INSERT INTO cleaning_runs (schedule_id, occurrence_date, kind, status)
            VALUES (%s, %s, %s, 'skipped')
            ON CONFLICT (schedule_id, occurrence_date) DO NOTHING
            RETURNING run_id
            """,
            (schedule_id, occurrence_date, schedule[2]),
        )
        row = cursor.fetchone()
        return row[0] if row else None


def due_returns(now):
    with transaction() as cursor:
        cursor.execute(
            """SELECT schedule_id, occurrence_date FROM cleaning_runs
               WHERE status='cleaning' AND end_at <= %s AND end_at > %s - interval '1 minute'""",
            (now, now),
        )
        return cursor.fetchall()


def claim_cleaning_return(schedule_id, occurrence_date, now):
    """Claim the confirmed raise's immutable return targets inside its due minute."""
    with transaction() as cursor:
        cursor.execute(
            """UPDATE cleaning_runs SET status='returning', updated_at=now()
               WHERE schedule_id=%s AND occurrence_date=%s AND status='cleaning'
                 AND end_at <= %s AND end_at > %s - interval '1 minute'
               RETURNING run_id, desk_ids, return_height_mm""",
            (schedule_id, occurrence_date, now, now),
        )
        return cursor.fetchone()


def save_raise_operation(run_id, operation_id):
    with transaction() as cursor:
        cursor.execute(
            """
            UPDATE cleaning_runs
            SET raise_operation_id = %s, raise_requested_at = CURRENT_TIMESTAMP,
                updated_at = CURRENT_TIMESTAMP
            WHERE run_id = %s AND status = 'raising'
              AND raise_operation_id IS NULL RETURNING run_id
            """,
            (operation_id, run_id),
        )
        return cursor.fetchone() is not None


def save_return_operation(run_id, operation_id):
    with transaction() as cursor:
        cursor.execute(
            """
            UPDATE cleaning_runs
            SET return_operation_id = %s, return_requested_at = CURRENT_TIMESTAMP,
                updated_at = CURRENT_TIMESTAMP
            WHERE run_id = %s AND status = 'returning'
              AND return_operation_id IS NULL RETURNING run_id
            """,
            (operation_id, run_id),
        )
        return cursor.fetchone() is not None


def set_run_status(run_id, old_status, new_status):
    """Compare-and-set prevents stale workers from overwriting another action."""
    with transaction() as cursor:
        cursor.execute(
            """
            UPDATE cleaning_runs SET status = %s, updated_at = CURRENT_TIMESTAMP
            WHERE run_id = %s AND status = %s RETURNING run_id
            """,
            (new_status, run_id, old_status),
        )
        return cursor.fetchone() is not None


def get_cleaning_run(run_id):
    with transaction() as cursor:
        cursor.execute(
            """
            SELECT r.*, s.name AS schedule_name, s.timezone
            FROM cleaning_runs r JOIN cleaning_schedules s USING (schedule_id)
            WHERE r.run_id = %s
            """, (run_id,),
        )
        row = cursor.fetchone()
        return dict(zip([col[0] for col in cursor.description], row)) if row else None


def get_active_movement_runs():
    with transaction() as cursor:
        cursor.execute(
            """
            SELECT run_id, status, raise_operation_id, return_operation_id, kind
            FROM cleaning_runs WHERE status IN ('raising', 'returning')
            ORDER BY run_id
            """
        )
        names = ("run_id", "status", "raise_operation_id", "return_operation_id", "kind")
        return [dict(zip(names, row)) for row in cursor.fetchall()]


def get_unfinished_runs():
    """Include 'cleaning' so overdue returns can be reviewed safely."""
    with transaction() as cursor:
        cursor.execute(
            """
            SELECT run_id, status, end_at FROM cleaning_runs
            WHERE kind='cleaning' AND status IN ('raising', 'cleaning', 'returning')
            """
        )
        names = ("run_id", "status", "end_at")
        return [dict(zip(names, row)) for row in cursor.fetchall()]


def mark_interrupted_runs():
    """Recover orphaned in-flight attempts. Linked outcomes reconcile on the first tick."""
    with transaction() as cursor:
        cursor.execute(
            """
            UPDATE cleaning_runs SET status = 'needs_review', updated_at = CURRENT_TIMESTAMP
            WHERE (status = 'raising' AND raise_operation_id IS NULL)
               OR (status = 'returning' AND return_operation_id IS NULL)
            """
        )
        return cursor.rowcount
