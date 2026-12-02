from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum


class Connectivity(StrEnum):
    ONLINE = "online"
    OFFLINE = "offline"
    UNKNOWN = "unknown"


class Posture(StrEnum):
    SITTING = "sitting"
    STANDING = "standing"
    MOVING = "moving"
    UNKNOWN = "unknown"


class Fault(StrEnum):
    # The values double as desk_errors.kind for the matching incident.
    ANTI_COLLISION = "anti_collision"
    POSITION_LOST = "position_lost"
    OVERLOAD_UP = "overload_up"
    OVERLOAD_DOWN = "overload_down"
    STATUS_FAULT = "status_fault"


class ErrorKind(StrEnum):
    ERROR_CODE = "error_code"
    ANTI_COLLISION = "anti_collision"
    POSITION_LOST = "position_lost"
    OVERLOAD_UP = "overload_up"
    OVERLOAD_DOWN = "overload_down"
    STATUS_FAULT = "status_fault"
    OFFLINE = "offline"


@dataclass(frozen=True)
class ErrorEntry:
    """One item of the simulator's lastErrors list. time_s is a per-desk counter, not a clock."""

    time_s: int
    code: int


@dataclass(frozen=True)
class DeskSnapshot:
    """One successful simulator read of one desk."""

    desk_id: str
    name: str
    manufacturer: str
    height_mm: int
    speed_mms: int
    status: str
    is_position_lost: bool
    is_overload_up: bool
    is_overload_down: bool
    is_anti_collision: bool
    activations_counter: int
    sit_stand_counter: int
    last_errors: tuple[ErrorEntry, ...]


@dataclass(frozen=True)
class Desk:
    """Stored state of a desk: the columns of the desks table."""

    desk_id: str
    name: str
    manufacturer: str
    connectivity: Connectivity
    posture: Posture
    zone: str = "A"
    pos_x: int | None = None
    pos_y: int | None = None
    min_height_mm: int = 680
    max_height_mm: int = 1320
    height_mm: int | None = None
    speed_mms: int | None = None
    status: str | None = None
    is_position_lost: bool = False
    is_overload_up: bool = False
    is_overload_down: bool = False
    is_anti_collision: bool = False
    activations_counter: int | None = None
    sit_stand_counter: int | None = None
    last_seen_at: datetime | None = None
    last_errors: tuple[ErrorEntry, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class Reading:
    desk_id: str
    recorded_at: datetime
    height_mm: int
    speed_mms: int
    posture: Posture
    status: str
    activations_counter: int


@dataclass(frozen=True)
class DeskError:
    error_id: int
    desk_id: str
    kind: ErrorKind
    first_seen_at: datetime
    error_code: int | None = None
    source_time_s: int | None = None
    cleared_at: datetime | None = None
    acknowledged_at: datetime | None = None
    acknowledged_by: int | None = None
