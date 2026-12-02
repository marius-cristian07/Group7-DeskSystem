from pydantic import BaseModel

from DeskSystemPROJECT.Domain.models import DeskError, DeskView, Reading
from DeskSystemPROJECT.UI.schemas.common import UtcDatetime


class ClaimOut(BaseModel):
    claimed: bool
    is_me: bool
    user_name: str | None


class DeskOut(BaseModel):
    desk_id: str
    name: str
    zone: str
    pos_x: int | None
    pos_y: int | None
    height_mm: int | None
    speed_mms: int | None
    posture: str
    connectivity: str
    stale: bool
    faults: list[str]
    min_height_mm: int
    max_height_mm: int
    last_seen_at: UtcDatetime | None
    claim: ClaimOut
    active_batch_id: int | None

    @classmethod
    def of(cls, desk: DeskView) -> "DeskOut":
        return cls(
            desk_id=desk.desk_id,
            name=desk.name,
            zone=desk.zone,
            pos_x=desk.pos_x,
            pos_y=desk.pos_y,
            height_mm=desk.height_mm,
            speed_mms=desk.speed_mms,
            posture=desk.posture.value,
            connectivity=desk.connectivity.value,
            stale=desk.stale,
            faults=[fault.value for fault in desk.faults],
            min_height_mm=desk.min_height_mm,
            max_height_mm=desk.max_height_mm,
            last_seen_at=desk.last_seen_at,
            claim=ClaimOut(
                claimed=desk.claim.claimed, is_me=desk.claim.is_me, user_name=desk.claim.user_name
            ),
            active_batch_id=desk.active_batch_id,
        )


class LayoutRequest(BaseModel):
    zone: str | None = None
    pos_x: int | None = None
    pos_y: int | None = None


class ReadingOut(BaseModel):
    recorded_at: UtcDatetime
    height_mm: int
    speed_mms: int
    posture: str
    status: str

    @classmethod
    def of(cls, reading: Reading) -> "ReadingOut":
        return cls(
            recorded_at=reading.recorded_at,
            height_mm=reading.height_mm,
            speed_mms=reading.speed_mms,
            posture=reading.posture.value,
            status=reading.status,
        )


class DeskErrorOut(BaseModel):
    error_id: int
    desk_id: str
    kind: str
    error_code: int | None
    first_seen_at: UtcDatetime
    cleared_at: UtcDatetime | None
    acknowledged_at: UtcDatetime | None

    @classmethod
    def of(cls, error: DeskError) -> "DeskErrorOut":
        return cls(
            error_id=error.error_id,
            desk_id=error.desk_id,
            kind=error.kind.value,
            error_code=error.error_code,
            first_seen_at=error.first_seen_at,
            cleared_at=error.cleared_at,
            acknowledged_at=error.acknowledged_at,
        )
