from collections.abc import Sequence
from datetime import datetime, timedelta

from DeskSystemPROJECT.Domain.models import Connectivity, Desk, DeskSnapshot, ErrorEntry, Fault, Posture, Reading

UNCLAIMED_MIDPOINT_MM = 1000
POSTURE_BAND_MM = 10


def faults(desk: DeskSnapshot | Desk) -> list[Fault]:
    found = []
    if desk.is_anti_collision:
        found.append(Fault.ANTI_COLLISION)
    if desk.is_position_lost:
        found.append(Fault.POSITION_LOST)
    if desk.is_overload_up:
        found.append(Fault.OVERLOAD_UP)
    if desk.is_overload_down:
        found.append(Fault.OVERLOAD_DOWN)
    # A flag already explains the abnormal status ("Collision"); do not count it twice.
    if not found and desk.status is not None and desk.status != "Normal":
        found.append(Fault.STATUS_FAULT)
    return found


def posture(
    connectivity: Connectivity,
    height_mm: int | None,
    speed_mms: int | None,
    sit_mm: int | None,
    stand_mm: int | None,
    previous: Posture | None,
) -> Posture:
    if connectivity != Connectivity.ONLINE or height_mm is None or speed_mms is None:
        return Posture.UNKNOWN
    if speed_mms != 0:
        return Posture.MOVING
    if sit_mm is None or stand_mm is None:
        midpoint = UNCLAIMED_MIDPOINT_MM
    else:
        midpoint = (sit_mm + stand_mm) / 2
    # The band stops a desk parked near the midpoint from flipping between readings; a desk
    # that just stopped there has no sitting/standing value to keep, so it compares plainly.
    if abs(height_mm - midpoint) <= POSTURE_BAND_MM and previous in (Posture.SITTING, Posture.STANDING):
        return previous
    return Posture.STANDING if height_mm >= midpoint else Posture.SITTING


def new_error_entries(
    previous: Sequence[ErrorEntry] | None, current: Sequence[ErrorEntry]
) -> list[ErrorEntry]:
    # First sight is the baseline: a new desk already reports old errors (F09).
    if previous is None:
        return []
    if previous and current and max(e.time_s for e in current) < max(e.time_s for e in previous):
        # The per-desk counter went back, so the simulator restarted; the list is a new baseline.
        return []
    known = set(previous)
    return [entry for entry in current if entry not in known]


def should_store_reading(
    last_reading: Reading | None, desk: Desk, now: datetime, heartbeat_s: float
) -> bool:
    if last_reading is None:
        return True
    changed = (
        last_reading.height_mm != desk.height_mm
        or last_reading.speed_mms != desk.speed_mms
        or last_reading.status != desk.status
        or last_reading.posture != desk.posture
        or last_reading.activations_counter != desk.activations_counter
    )
    return changed or now - last_reading.recorded_at >= timedelta(seconds=heartbeat_s)
