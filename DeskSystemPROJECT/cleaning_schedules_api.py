"""HTTP API for S5-2 schedules and cancellation of individual cleaning runs."""

from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, model_validator

from .read_models import Schedule, ListedSchedule, CleaningHistory
from .Data import cleaning_schedule_repository as repository
from .Data.cleaning_schedule_repository import ScheduleBusyError, ScheduleConflictError
from .Data.database import DatabaseError
from .Data.desk_command_repository import missing_desk_ids
from .Domain.desk_workflow import MIN_HEIGHT_MM, MAX_HEIGHT_MM, validate_movement, WorkflowError
from .Domain.group_operations import GroupOperationSettings
from .Domain.cleaning_run import CleaningRunError, cancel_run
from .Domain.cleaning_schedule_timing import next_occurrence
from .group_operations_api import get_group_service, GroupOperationResponse

router = APIRouter(prefix="/api/cleaning-schedules", tags=["cleaning schedules"])


class ScheduleCreate(BaseModel):
    name: str = Field(min_length=1)
    cleaning_height_mm: int = Field(strict=True, ge=MIN_HEIGHT_MM, le=MAX_HEIGHT_MM)
    return_height_mm: int = Field(strict=True, ge=MIN_HEIGHT_MM, le=MAX_HEIGHT_MM)
    start_time: time
    end_time: time
    timezone: str = "Europe/Copenhagen"
    desk_ids: list[str] = Field(min_length=1, max_length=GroupOperationSettings.max_desks)
    # keep the current setting when an older client leaves this out
    is_enabled: bool | None = None

    @model_validator(mode="after")
    def check_schedule(self):
        if not self.name.strip():
            raise ValueError("Schedule name cannot be empty")
        if self.start_time == self.end_time:
            raise ValueError("Start and end times must be different")
        if self.start_time.tzinfo is not None or self.end_time.tzinfo is not None:
            raise ValueError("Times must not include UTC offsets")
        if any(t.second or t.microsecond for t in (self.start_time, self.end_time)):
            raise ValueError("Start and end must use whole minutes")
        if self.timezone != "Europe/Copenhagen":
            raise ValueError("Only Europe/Copenhagen is supported")
        if len(self.desk_ids) != len(set(self.desk_ids)):
            raise ValueError("Duplicate desk IDs are not allowed")
        for desk_id in self.desk_ids:
            try:
                validate_movement(desk_id, self.cleaning_height_mm)
            except WorkflowError as error:
                raise ValueError(str(error)) from None
        return self


def _check_desks(desk_ids):
    missing = missing_desk_ids(desk_ids)
    if missing:
        raise HTTPException(422, f"Unknown saved desk IDs: {', '.join(missing)}")


@router.get("", response_model=list[ListedSchedule])
def get_all_schedules():
    try:
        now = datetime.now(timezone.utc)
        result = []
        dates = repository.claimed_occurrence_dates(now.astimezone(ZoneInfo("Europe/Copenhagen")).date())
        for schedule in repository.list_schedules():
            claimed = dates.get(schedule["schedule_id"], set())
            result.append({**schedule, "next_occurrence": next_occurrence(schedule, claimed, now)})
        return result
    except DatabaseError:
        raise HTTPException(503, "Database is unavailable") from None


@router.get("/settings")
def get_cleaning_settings(request: Request):
    return {
        "timezone": "Europe/Copenhagen",
        "height_limits_mm": {"min": MIN_HEIGHT_MM, "max": MAX_HEIGHT_MM},
        "max_desks": GroupOperationSettings.max_desks,
        "scheduler_enabled": getattr(request.app.state, "scheduler_status", "paused") == "running",
        "scheduler_configured": getattr(request.app.state, "scheduler_configured", False),
        "scheduler_status": getattr(request.app.state, "scheduler_status", "paused"),
    }


@router.get("/runs", response_model=CleaningHistory)
def get_cleaning_runs(limit: int | None = Query(default=None, ge=1, le=200),
                      offset: int = Query(default=0, ge=0), active: bool | None = None, group_service=Depends(get_group_service)):
    try:
        runs = repository.list_cleaning_runs(limit + 1 if limit else None, offset, active)
        more = limit is not None and len(runs) > limit
        runs = runs[:limit]
    except DatabaseError:
        raise HTTPException(503, "Database is unavailable") from None
    phases = (("raise", "raise_operation_id"), ("return", "return_operation_id"))
    linked = group_service.linked_views({run[key] for run in runs for _, key in phases if run.get(key)})
    for run in runs:
        run["operations"] = []
        # use the same operation results as the group movement screen
        for phase, key in phases:
            operation_id = run.get(key)
            if not operation_id:
                continue
            if operation_id in linked:
                operation = GroupOperationResponse.from_view(linked[operation_id]).model_dump()
                run["operations"].append({**operation, "phase": phase})
            else:
                run["operations"].append({
                    "operation_id": operation_id, "phase": phase, "state": "unavailable",
                    "message": "Linked operation details are unavailable.", "desks": [],
                })
    return {"runs": runs, "next_offset": offset + limit if more else None}


@router.get("/{schedule_id}", response_model=Schedule)
def get_schedule(schedule_id: int):
    try:
        result = repository.get_schedule(schedule_id)
    except DatabaseError:
        raise HTTPException(503, "Database is unavailable") from None
    if result is None:
        raise HTTPException(404, "Schedule not found")
    return result


@router.post("", status_code=201)
def create_schedule(data: ScheduleCreate):
    try:
        _check_desks(data.desk_ids)
        schedule_id = repository.create_schedule(
            name=data.name,
            cleaning_height_mm=data.cleaning_height_mm,
            return_height_mm=data.return_height_mm,
            start_time=data.start_time,
            end_time=data.end_time,
            timezone=data.timezone,
            desk_ids=data.desk_ids,
            is_enabled=True if data.is_enabled is None else data.is_enabled,
        )
        return {"schedule_id": schedule_id}
    except ScheduleConflictError as error:
        raise HTTPException(409, str(error)) from None
    except DatabaseError:
        raise HTTPException(503, "Database is unavailable") from None


@router.put("/{schedule_id}")
def update_schedule(schedule_id: int, data: ScheduleCreate):
    try:
        _check_desks(data.desk_ids)
        updated = repository.update_schedule(
            schedule_id=schedule_id,
            name=data.name,
            cleaning_height_mm=data.cleaning_height_mm,
            return_height_mm=data.return_height_mm,
            start_time=data.start_time,
            end_time=data.end_time,
            timezone=data.timezone,
            desk_ids=data.desk_ids,
            is_enabled=data.is_enabled,
        )
    except ScheduleBusyError as error:
        raise HTTPException(409, str(error)) from None
    except ScheduleConflictError as error:
        raise HTTPException(409, str(error)) from None
    except DatabaseError:
        raise HTTPException(503, "Database is unavailable") from None
    if not updated:
        raise HTTPException(404, "Schedule not found")
    return {"schedule_id": schedule_id, "updated": True}


@router.post("/{schedule_id}/disable")
def disable_schedule(schedule_id: int):
    try:
        disabled = repository.disable_schedule(schedule_id)
    except DatabaseError:
        raise HTTPException(503, "Database is unavailable") from None
    if not disabled:
        raise HTTPException(404, "Schedule not found")
    return {"schedule_id": schedule_id, "is_enabled": False}


@router.post("/runs/{run_id}/cancel")
def cancel_cleaning_run(run_id: int, group_service=Depends(get_group_service)):
    """Cancel a run. A dispatched S5-1 movement cannot be stopped by this endpoint."""
    try:
        return cancel_run(run_id, group_service, repository)
    except CleaningRunError as error:
        raise HTTPException(error.status, str(error)) from None
    except DatabaseError:
        raise HTTPException(503, "Database is unavailable") from None
