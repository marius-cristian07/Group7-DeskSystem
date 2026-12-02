from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import insert, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from DeskSystemPROJECT.Data.tables import desk_errors, desk_readings, desks
from DeskSystemPROJECT.Domain.errors import Conflict
from DeskSystemPROJECT.Domain.models import (
    Connectivity,
    Desk,
    DeskError,
    ErrorEntry,
    ErrorKind,
    Posture,
    Reading,
)

# Columns the monitor observes. Zone, position and limits are set by managers (stage 03), so an
# upsert from a poll that started before such a change must not overwrite them.
OBSERVED_COLUMNS = (
    "name",
    "manufacturer",
    "height_mm",
    "speed_mms",
    "status",
    "is_position_lost",
    "is_overload_up",
    "is_overload_down",
    "is_anti_collision",
    "activations_counter",
    "sit_stand_counter",
    "connectivity",
    "posture",
    "last_seen_at",
    "last_errors",
)


def _desk_values(desk: Desk) -> dict[str, Any]:
    return {
        "desk_id": desk.desk_id,
        "name": desk.name,
        "manufacturer": desk.manufacturer,
        "zone": desk.zone,
        "pos_x": desk.pos_x,
        "pos_y": desk.pos_y,
        "min_height_mm": desk.min_height_mm,
        "max_height_mm": desk.max_height_mm,
        "height_mm": desk.height_mm,
        "speed_mms": desk.speed_mms,
        "status": desk.status,
        "is_position_lost": desk.is_position_lost,
        "is_overload_up": desk.is_overload_up,
        "is_overload_down": desk.is_overload_down,
        "is_anti_collision": desk.is_anti_collision,
        "activations_counter": desk.activations_counter,
        "sit_stand_counter": desk.sit_stand_counter,
        "connectivity": desk.connectivity.value,
        "posture": desk.posture.value,
        "last_seen_at": desk.last_seen_at,
        "last_errors": [{"time_s": e.time_s, "error_code": e.code} for e in desk.last_errors],
    }


def _desk(row: Any) -> Desk:
    return Desk(
        desk_id=row.desk_id,
        name=row.name,
        manufacturer=row.manufacturer,
        zone=row.zone,
        pos_x=row.pos_x,
        pos_y=row.pos_y,
        min_height_mm=row.min_height_mm,
        max_height_mm=row.max_height_mm,
        height_mm=row.height_mm,
        speed_mms=row.speed_mms,
        status=row.status,
        is_position_lost=row.is_position_lost,
        is_overload_up=row.is_overload_up,
        is_overload_down=row.is_overload_down,
        is_anti_collision=row.is_anti_collision,
        activations_counter=row.activations_counter,
        sit_stand_counter=row.sit_stand_counter,
        connectivity=Connectivity(row.connectivity),
        posture=Posture(row.posture),
        last_seen_at=row.last_seen_at,
        last_errors=tuple(ErrorEntry(e["time_s"], e["error_code"]) for e in row.last_errors),
    )


def _reading(row: Any) -> Reading:
    return Reading(
        desk_id=row.desk_id,
        recorded_at=row.recorded_at,
        height_mm=row.height_mm,
        speed_mms=row.speed_mms,
        posture=Posture(row.posture),
        status=row.status,
        activations_counter=row.activations_counter,
    )


def _error(row: Any) -> DeskError:
    return DeskError(
        error_id=row.error_id,
        desk_id=row.desk_id,
        kind=ErrorKind(row.kind),
        error_code=row.error_code,
        source_time_s=row.source_time_s,
        first_seen_at=row.first_seen_at,
        cleared_at=row.cleared_at,
        acknowledged_at=row.acknowledged_at,
        acknowledged_by=row.acknowledged_by,
    )


class SqlDeskRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list(self) -> list[Desk]:
        rows = self._session.execute(select(desks).order_by(desks.c.desk_id))
        return [_desk(row) for row in rows]

    def get(self, desk_id: str) -> Desk | None:
        row = self._session.execute(select(desks).where(desks.c.desk_id == desk_id)).first()
        return _desk(row) if row else None

    def upsert(self, desk: Desk) -> None:
        statement = pg_insert(desks).values(_desk_values(desk))
        statement = statement.on_conflict_do_update(
            index_elements=[desks.c.desk_id],
            set_={column: statement.excluded[column] for column in OBSERVED_COLUMNS},
        )
        self._session.execute(statement)

    def add_reading(self, reading: Reading) -> None:
        self._session.execute(
            insert(desk_readings).values(
                desk_id=reading.desk_id,
                recorded_at=reading.recorded_at,
                height_mm=reading.height_mm,
                speed_mms=reading.speed_mms,
                posture=reading.posture.value,
                status=reading.status,
                activations_counter=reading.activations_counter,
            )
        )

    def last_reading(self, desk_id: str) -> Reading | None:
        row = self._session.execute(
            select(desk_readings)
            .where(desk_readings.c.desk_id == desk_id)
            .order_by(desk_readings.c.recorded_at.desc(), desk_readings.c.reading_id.desc())
            .limit(1)
        ).first()
        return _reading(row) if row else None

    def history(self, desk_id: str, since: datetime, limit: int) -> list[Reading]:
        rows = self._session.execute(
            select(desk_readings)
            .where(desk_readings.c.desk_id == desk_id, desk_readings.c.recorded_at >= since)
            .order_by(desk_readings.c.recorded_at.desc(), desk_readings.c.reading_id.desc())
            .limit(limit)
        )
        return [_reading(row) for row in rows]

    def open_error(self, desk_id: str, kind: ErrorKind, at: datetime) -> None:
        # The partial unique index is the real guarantee; this check keeps the call idempotent.
        already_open = self._session.execute(
            select(desk_errors.c.error_id).where(
                desk_errors.c.desk_id == desk_id,
                desk_errors.c.kind == kind.value,
                desk_errors.c.cleared_at.is_(None),
            )
        ).first()
        if already_open is None:
            self._session.execute(
                insert(desk_errors).values(desk_id=desk_id, kind=kind.value, first_seen_at=at)
            )

    def clear_error(self, desk_id: str, kind: ErrorKind, at: datetime) -> None:
        self._session.execute(
            update(desk_errors)
            .where(
                desk_errors.c.desk_id == desk_id,
                desk_errors.c.kind == kind.value,
                desk_errors.c.cleared_at.is_(None),
            )
            .values(cleared_at=at)
        )

    def add_error_event(self, desk_id: str, entry: ErrorEntry, at: datetime) -> None:
        self._session.execute(
            insert(desk_errors).values(
                desk_id=desk_id,
                kind=ErrorKind.ERROR_CODE.value,
                error_code=entry.code,
                source_time_s=entry.time_s,
                first_seen_at=at,
                cleared_at=at,
            )
        )

    def list_errors(self, open_only: bool, desk_ids: Sequence[str] | None) -> list[DeskError]:
        statement = select(desk_errors).order_by(
            desk_errors.c.first_seen_at.desc(), desk_errors.c.error_id.desc()
        )
        if open_only:
            statement = statement.where(desk_errors.c.cleared_at.is_(None))
        if desk_ids is not None:
            statement = statement.where(desk_errors.c.desk_id.in_(list(desk_ids)))
        return [_error(row) for row in self._session.execute(statement)]

    def list_unresolved_errors(self, desk_ids: Sequence[str] | None) -> list[DeskError]:
        statement = (
            select(desk_errors)
            .where(or_(desk_errors.c.cleared_at.is_(None), desk_errors.c.acknowledged_at.is_(None)))
            .order_by(desk_errors.c.first_seen_at.desc(), desk_errors.c.error_id.desc())
        )
        if desk_ids is not None:
            statement = statement.where(desk_errors.c.desk_id.in_(list(desk_ids)))
        return [_error(row) for row in self._session.execute(statement)]

    def update_layout(self, desk_id: str, zone: str, pos_x: int | None, pos_y: int | None) -> None:
        statement = (
            update(desks)
            .where(desks.c.desk_id == desk_id)
            .values(zone=zone, pos_x=pos_x, pos_y=pos_y)
        )
        # The service checks first; the unique constraint catches two managers at once.
        try:
            with self._session.begin_nested():
                self._session.execute(statement)
        except IntegrityError as error:
            if "uq_desks_position" in str(error.orig):
                raise Conflict("position_taken", "Another desk already has that position.") from None
            raise

    def get_error(self, error_id: int) -> DeskError | None:
        row = self._session.execute(
            select(desk_errors).where(desk_errors.c.error_id == error_id)
        ).first()
        return _error(row) if row else None

    def acknowledge_error(self, error_id: int, user_id: int, at: datetime) -> None:
        self._session.execute(
            update(desk_errors)
            .where(desk_errors.c.error_id == error_id, desk_errors.c.acknowledged_at.is_(None))
            .values(acknowledged_at=at, acknowledged_by=user_id)
        )
