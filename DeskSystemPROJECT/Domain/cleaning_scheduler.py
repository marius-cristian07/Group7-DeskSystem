"""
Edited by : Edris Fiazi
Edited on : 19.11.2026
Purpose   : KAN-30 Require a Pico warning for both the scheduled raise and return.
"""

import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from ..Data import cleaning_schedule_repository as repository
from .cleaning_schedule_timing import get_window_utc
from .group_states import ACTIVE_STATES
from .group_operations import GroupOperationError

logger = logging.getLogger(__name__)
ONE_MINUTE = timedelta(minutes=1)


class CleaningScheduler:
    def __init__(self, clock=None, storage=repository):
        self.storage = storage
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def get_due_actions(self, now=None, schedules=None):
        """Find start/return actions due right now, never overdue catch-up actions."""
        now = now or datetime.now(timezone.utc)
        if now.utcoffset() is None:
            raise ValueError("now must have a timezone")
        now = now.astimezone(timezone.utc)
        today = now.astimezone(ZoneInfo("Europe/Copenhagen")).date()
        actions = []

        for schedule in self.storage.list_schedules() if schedules is None else schedules:
            for day in (today - timedelta(days=1), today):
                try:
                    start, end = get_window_utc(schedule, day)
                except ValueError:
                    continue
                if schedule["is_enabled"] and start <= now < start + ONE_MINUTE:
                    actions.append(("start", schedule["schedule_id"], day))
                # Disabling a schedule must not suppress an already-authorized return.
                if end <= now < end + ONE_MINUTE:
                    actions.append(("return", schedule["schedule_id"], day))
        return actions

    def check_operations(self, group_service):
        """Mirror S5-1 terminal states. Never turn a cancelled raise into a return."""
        for run in self.storage.get_active_movement_runs():
            status = run["status"]
            operation_id = (run["raise_operation_id"] if status == "raising"
                            else run["return_operation_id"])
            if not operation_id:
                self.storage.set_run_status(run["run_id"], status, "needs_review")
                continue
            try:
                operation = group_service.get(operation_id)
            except GroupOperationError as error:
                if error.reason != "not_found":
                    continue  # Keep tracking after a transient storage failure.
                self.storage.set_run_status(run["run_id"], status, "needs_review")
                continue
            if operation.state in ACTIVE_STATES:
                continue
            if status == "raising":
                next_status = {
                    "completed": "cleaning",
                    "cancelled": "cancelled",
                    "blocked": "blocked",
                }.get(operation.state, "needs_review")
            else:
                next_status = "completed" if operation.state == "completed" else "needs_review"
            if run.get("overdue_review"):
                next_status = "needs_review"
            self.storage.set_run_status(run["run_id"], status, next_status)

    def mark_overdue(self, now):
        """If return time was missed, require review rather than a late movement."""
        for run in self.storage.get_unfinished_runs():
            try:
                _, end = get_window_utc(run, run["occurrence_date"])
            except ValueError:
                self.storage.set_run_status(run["run_id"], run["status"], "needs_review")
                continue
            if run["status"] == "cleaning" and now >= end + ONE_MINUTE:
                self.storage.set_run_status(run["run_id"], run["status"], "needs_review")
            elif run["status"] in ("raising", "returning") and now >= end + (ONE_MINUTE if run["status"] == "raising" else timedelta(minutes=5)):
                self.storage.flag_overdue(run["run_id"], run["status"])

    def mark_missed_starts(self, now, schedules=None):
        """Record missed starts, without sending a surprise catch-up command."""
        today = now.astimezone(ZoneInfo("Europe/Copenhagen")).date()
        for schedule in self.storage.list_schedules() if schedules is None else schedules:
            if not schedule["is_enabled"]:
                continue
            for day in (today - timedelta(days=1), today):
                try:
                    start, _ = get_window_utc(schedule, day)
                except ValueError:
                    # For a skipped DST time, obtain an approximate UTC instant
                    # only to mark it for review; NEVER use it for movement.
                    local = datetime.combine(
                        day, schedule["start_time"], tzinfo=ZoneInfo(schedule["timezone"])
                    )
                    start = local.astimezone(timezone.utc)
                if now >= start + ONE_MINUTE:
                    self.storage.claim_missed_start(schedule["schedule_id"], day, start)

    def tick(self, group_service, now=None):
        """One safe scheduler check; called by the backend's single background thread."""
        clock = self.clock if now is None else lambda instant=now: instant
        now = clock()
        if now.utcoffset() is None:
            raise ValueError("now must have a timezone")
        now = now.astimezone(timezone.utc)

        self.check_operations(group_service)
        self.mark_overdue(now)
        schedules = self.storage.list_schedules()
        self.mark_missed_starts(now, schedules)

        for action, schedule_id, day in self.get_due_actions(now, schedules):
            if action == "start":
                claim = self.storage.claim_cleaning_start(schedule_id, day, clock)
                status, target_key, time_key = "raising", "cleaning_height_mm", "start_at"
            else:
                claim = self.storage.claim_cleaning_return(schedule_id, day, clock)
                status, target_key, time_key = "returning", "return_height_mm", "end_at"
            if claim is None:
                continue
            run_id, snapshot = claim
            deadline = datetime.fromisoformat(snapshot[time_key]) + ONE_MINUTE
            if clock() >= deadline:
                self.storage.set_run_status(run_id, status, "needs_review", "Scheduled minute elapsed before warning.")
                continue

            try:
                # S5-1 is the ONLY component allowed to request desk movements.
                reason = "Scheduled cleaning: raise desks" if action == "start" else "Scheduled cleaning: return desks"
                operation = group_service.create(snapshot["desk_ids"], snapshot[target_key], reason=reason,
                                                 automatic=True, start_before=deadline.timestamp())
            except GroupOperationError as error:
                # S5-1.create fails before a movement can be dispatched. After a refused raise
                # nothing has moved. After a refused return the desks are still raised, so a
                # person must review that run (S6-3).
                self.storage.set_run_status(run_id, status, "blocked" if action == "start" else "needs_review",
                                          f"Warning refused ({error.reason}). {error}")
                continue
            except Exception:
                self.storage.set_run_status(run_id, status, "needs_review")
                logger.exception("S5-1 request had an uncertain result; run %s", run_id)
                continue

            try:
                saved = (self.storage.save_raise_operation(run_id, operation.operation_id)
                         if action == "start" else
                         self.storage.save_return_operation(run_id, operation.operation_id))
            except Exception:
                logger.exception("Could not persist S5-1 operation ID for run %s", run_id)
                saved = False
            if not saved:
                # Do not risk a group operation continuing without a persistent link.
                try:
                    group_service.cancel(operation.operation_id)
                except GroupOperationError:
                    logger.warning("S5-1 operation %s could not be cancelled", operation.operation_id)
                try:
                    self.storage.set_run_status(run_id, status, "needs_review")
                except Exception:
                    logger.exception("Could not mark uncertain run %s for review", run_id)
