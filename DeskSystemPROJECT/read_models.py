"""Public JSON for live, historical and cleaning reads."""
from datetime import date, datetime, time
from pydantic import BaseModel

from .group_operations_api import GroupOperationResponse


class SimulatorError(BaseModel):
    time_s: int
    errorCode: int


class LiveDesk(BaseModel):
    desk_id: str
    name: str
    position_mm: int
    speed_mms: int
    status: str
    is_anti_collision: bool
    is_position_lost: bool
    is_overload_protection_up: bool
    is_overload_protection_down: bool
    health: str
    fault_codes: list[str]
    last_errors: list[SimulatorError]


class StoredDesk(BaseModel):
    desk_id: str
    name: str
    last_reading_at: datetime | None


class Catalogue(BaseModel):
    desks: list[StoredDesk]


class SavedError(BaseModel):
    error_index: int
    time_s: int
    error_code: int


class Reading(BaseModel):
    reading_id: int
    desk_id: str
    recorded_at: datetime
    position_mm: int
    speed_mms: int
    status: str
    is_position_lost: bool
    is_overload_protection_up: bool
    is_overload_protection_down: bool
    is_anti_collision: bool
    errors: list[SavedError]


class ReadingHistory(BaseModel):
    desk_id: str
    readings: list[Reading]


class Command(BaseModel):
    command_id: int
    desk_id: str
    requested_at: datetime
    target_position_mm: int
    status: str


class CommandHistory(BaseModel):
    desk_id: str
    commands: list[Command]


class Incident(BaseModel):
    incident_id: int
    desk_id: str
    fault_category: str
    first_seen_at: datetime
    last_seen_at: datetime
    first_reading_id: int
    last_reading_id: int
    observation_count: int
    cleared_at: datetime | None
    operation_id: str | None
    review_state: str
    reviewed_at: datetime | None
    acknowledged_at: datetime | None


class IncidentHistory(BaseModel):
    incidents: list[Incident]
    limit: int
    offset: int
    next_offset: int | None


class Schedule(BaseModel):
    schedule_id: int
    name: str
    cleaning_height_mm: int
    return_height_mm: int
    start_time: time
    end_time: time
    timezone: str
    is_enabled: bool
    created_at: datetime
    desk_ids: list[str]


class Window(BaseModel):
    start_at: datetime
    end_at: datetime


class ListedSchedule(Schedule):
    next_occurrence: Window | None


class Phase(GroupOperationResponse):
    phase: str


class UnavailablePhase(BaseModel):
    operation_id: str
    phase: str
    state: str
    message: str
    desks: list


class CleaningRun(BaseModel):
    run_id: int
    schedule_id: int
    occurrence_date: date
    status: str
    raise_operation_id: str | None
    return_operation_id: str | None
    raise_requested_at: datetime | None
    return_requested_at: datetime | None
    updated_at: datetime
    reviewed_at: datetime | None
    blocked_reason: str | None
    overdue_review: bool
    schedule_name: str
    timezone: str
    operations: list[Phase | UnavailablePhase]


class CleaningHistory(BaseModel):
    runs: list[CleaningRun]
    next_offset: int | None
