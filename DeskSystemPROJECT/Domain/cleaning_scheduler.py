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
from .group_operations import GroupOperationError

logger = logging.getLogger(__name__)
ONE_MINUTE = timedelta(minutes=1)


class CleaningScheduler:
    def __init__(self):
        self.last_missed_check = None

    def get_due_actions(self, now=None):
        """Find start/return actions due right now, never overdue catch-up actions."""
        now = now or datetime.now(timezone.utc)
        if now.utcoffset() is None:
            raise ValueError("now must have a timezone")
        now = now.astimezone(timezone.utc)
        today = now.astimezone(ZoneInfo("Europe/Copenhagen")).date()
        actions = [("return", schedule_id, day) for schedule_id, day in repository.due_returns(now)]

        for schedule in repository.list_schedules():
            for day in (today - timedelta(days=1), today):
                try:
                    start, end = get_window_utc(schedule, day)
                except ValueError:
                    continue
                deadline = end if schedule.get("kind") == "standup" else start + ONE_MINUTE
                if schedule["is_enabled"] and start <= now < deadline:
                    actions.append(("start", schedule["schedule_id"], day))
        return actions

    def check_operations(self, group_service):
        """Mirror S5-1 terminal states. Never turn a cancelled raise into a return."""
        active = {"pending_warning", "countdown", "dispatching", "monitoring"}
        for run in repository.get_active_movement_runs():
            status = run["status"]
            operation_id = (run["raise_operation_id"] if status == "raising"
                            else run["return_operation_id"])
            if not operation_id:
                repository.set_run_status(run["run_id"], status, "needs_review")
                continue
            try:
                operation = group_service.get(operation_id)
            except GroupOperationError:
                # S5-1 may have forgotten the operation after an unexpected restart.
                repository.set_run_status(run["run_id"], status, "needs_review")
                continue
            if operation.state in active:
                continue
            if status == "raising":
                next_status = {
                    "completed": "completed" if run.get("kind") == "standup" else "cleaning",
                    "cancelled": "cancelled",
                    "blocked": "blocked",
                }.get(operation.state, "needs_review")
            else:
                next_status = "completed" if operation.state == "completed" else "needs_review"
            repository.set_run_status(run["run_id"], status, next_status)

    def mark_overdue(self, now):
        """If return time was missed, require review rather than a late movement."""
        for run in repository.get_unfinished_runs():
            end = run["end_at"]
            if run["status"] in ("raising", "cleaning") and now >= end + ONE_MINUTE:
                repository.set_run_status(run["run_id"], run["status"], "needs_review")
            elif run["status"] == "returning" and now >= end + timedelta(minutes=5):
                repository.set_run_status(run["run_id"], "returning", "needs_review")

    def mark_missed_starts(self, now):
        """Record missed starts, without sending a surprise catch-up command."""
        today = now.astimezone(ZoneInfo("Europe/Copenhagen")).date()
        for schedule in repository.list_schedules():
            if not schedule["is_enabled"]:
                continue
            for day in (today - timedelta(days=1), today):
                try:
                    start, end = get_window_utc(schedule, day)
                    deadline = end if schedule.get("kind") == "standup" else start + ONE_MINUTE
                except ValueError:
                    # For a skipped DST time, obtain an approximate UTC instant
                    # only to mark it for review; NEVER use it for movement.
                    local = datetime.combine(
                        day, schedule["start_time"], tzinfo=ZoneInfo(schedule["timezone"])
                    )
                    start = local.astimezone(timezone.utc)
                    deadline = start + ONE_MINUTE
                if now >= deadline:
                    repository.claim_missed_start(schedule["schedule_id"], day, start)

    def tick(self, group_service, now=None):
        """One safe scheduler check; called by the backend's single background thread."""
        now = now or datetime.now(timezone.utc)
        if now.utcoffset() is None:
            raise ValueError("now must have a timezone")
        now = now.astimezone(timezone.utc)

        self.check_operations(group_service)
        self.mark_overdue(now)
        minute = now.replace(second=0, microsecond=0)
        if minute != self.last_missed_check:
            self.mark_missed_starts(now)
            self.last_missed_check = minute

        for action, schedule_id, day in self.get_due_actions(now):
            deadline = None
            if action == "return":
                claimed = repository.claim_cleaning_return(schedule_id, day, now)
                if claimed is None:
                    continue
                run_id, desk_ids, height = claimed
                status, reason = "returning", "Scheduled cleaning: return desks"
            else:
                schedule = repository.get_schedule(schedule_id)
                if schedule is None:
                    continue
                try:
                    start_at, end_at = get_window_utc(schedule, day)
                except ValueError:
                    continue
                standup = schedule.get("kind") == "standup"
                latest = end_at if standup else start_at + ONE_MINUTE
                if not start_at <= now < latest:
                    continue
                run_id = repository.claim_cleaning_start(schedule_id, day, start_at, schedule)
                if run_id is None:
                    continue
                status, height, desk_ids = "raising", schedule["cleaning_height_mm"], schedule["desk_ids"]
                reason = "Scheduled stand-up" if standup else "Scheduled cleaning: raise desks"
                deadline = end_at

            try:
                operation = group_service.create(desk_ids, height, reason=reason, dispatch_before=deadline)
            except GroupOperationError:
                # S5-1.create fails before a movement can be dispatched. After a refused raise
                # nothing has moved. After a refused return the desks are still raised, so a
                # person must review that run (S6-3).
                repository.set_run_status(run_id, status, "blocked" if action == "start" else "needs_review")
                continue
            except Exception:
                repository.set_run_status(run_id, status, "needs_review")
                logger.exception("S5-1 request had an uncertain result; run %s", run_id)
                continue

            try:
                saved = (repository.save_raise_operation(run_id, operation.operation_id)
                         if action == "start" else
                         repository.save_return_operation(run_id, operation.operation_id))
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
                    repository.set_run_status(run_id, status, "needs_review")
                except Exception:
                    logger.exception("Could not mark uncertain run %s for review", run_id)
