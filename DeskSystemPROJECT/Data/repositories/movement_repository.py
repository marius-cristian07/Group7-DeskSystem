from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import exists, insert, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from DeskSystemPROJECT.Data.tables import desk_commands, movement_batches
from DeskSystemPROJECT.Domain.errors import Conflict
from DeskSystemPROJECT.Domain.models import (
    ACTIVE_BATCH_STATES,
    ACTIVE_COMMAND_STATES,
    BatchKind,
    BatchState,
    CommandState,
    DeskCommand,
    MovementBatch,
)

ACTIVE_BATCH_VALUES = sorted(state.value for state in ACTIVE_BATCH_STATES)
ACTIVE_COMMAND_VALUES = sorted(state.value for state in ACTIVE_COMMAND_STATES)


def _command(row: Any) -> DeskCommand:
    return DeskCommand(
        command_id=row.command_id,
        batch_id=row.batch_id,
        desk_id=row.desk_id,
        target_height_mm=row.target_height_mm,
        accepted_height_mm=row.accepted_height_mm,
        state=CommandState(row.state),
        state_reason=row.state_reason,
        sent_at=row.sent_at,
        finished_at=row.finished_at,
    )


def _batch(row: Any, commands: Sequence[DeskCommand]) -> MovementBatch:
    return MovementBatch(
        batch_id=row.batch_id,
        kind=BatchKind(row.kind),
        zone=row.zone,
        requested_by=row.requested_by,
        requires_warning=row.requires_warning,
        state=BatchState(row.state),
        state_reason=row.state_reason,
        pico_id=row.pico_id,
        created_at=row.created_at,
        delivery_deadline_at=row.delivery_deadline_at,
        delivered_at=row.delivered_at,
        countdown_ends_at=row.countdown_ends_at,
        clear_deadline_at=row.clear_deadline_at,
        dispatched_at=row.dispatched_at,
        finished_at=row.finished_at,
        commands=tuple(commands),
    )


class SqlMovementRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def _with_commands(self, rows: Sequence[Any]) -> list[MovementBatch]:
        ids = [row.batch_id for row in rows]
        by_batch: dict[int, list[DeskCommand]] = {batch_id: [] for batch_id in ids}
        if ids:
            commands = self._session.execute(
                select(desk_commands)
                .where(desk_commands.c.batch_id.in_(ids))
                .order_by(desk_commands.c.command_id)
            )
            for command in commands:
                by_batch[command.batch_id].append(_command(command))
        return [_batch(row, by_batch[row.batch_id]) for row in rows]

    def create_batch(
        self,
        kind: BatchKind,
        zone: str,
        requested_by: int | None,
        requires_warning: bool,
        state: BatchState,
        created_at: datetime,
        targets: Sequence[tuple[str, int]],
    ) -> MovementBatch:
        # The savepoint keeps the unit usable for the caller after a busy desk.
        try:
            with self._session.begin_nested():
                batch_id = self._session.execute(
                    insert(movement_batches)
                    .values(
                        kind=kind.value,
                        zone=zone,
                        requested_by=requested_by,
                        requires_warning=requires_warning,
                        state=state.value,
                        created_at=created_at,
                    )
                    .returning(movement_batches.c.batch_id)
                ).scalar_one()
                for desk_id, target in targets:
                    self._session.execute(
                        insert(desk_commands).values(
                            batch_id=batch_id,
                            desk_id=desk_id,
                            target_height_mm=target,
                            state=CommandState.PENDING.value,
                        )
                    )
        except IntegrityError as error:
            if "uq_desk_commands_active_desk" in str(error.orig):
                raise Conflict("desk_busy", "Desk is already moving.") from None
            raise
        batch = self.get_batch(batch_id)
        assert batch is not None
        return batch

    def get_batch(self, batch_id: int) -> MovementBatch | None:
        row = self._session.execute(
            select(movement_batches).where(movement_batches.c.batch_id == batch_id)
        ).first()
        return self._with_commands([row])[0] if row else None

    def lock_batch(self, batch_id: int) -> MovementBatch | None:
        row = self._session.execute(
            select(movement_batches).where(movement_batches.c.batch_id == batch_id).with_for_update()
        ).first()
        return self._with_commands([row])[0] if row else None

    def save_batch(self, batch: MovementBatch) -> None:
        self._session.execute(
            update(movement_batches)
            .where(movement_batches.c.batch_id == batch.batch_id)
            .values(
                state=batch.state.value,
                state_reason=batch.state_reason,
                pico_id=batch.pico_id,
                delivery_deadline_at=batch.delivery_deadline_at,
                delivered_at=batch.delivered_at,
                countdown_ends_at=batch.countdown_ends_at,
                clear_deadline_at=batch.clear_deadline_at,
                dispatched_at=batch.dispatched_at,
                finished_at=batch.finished_at,
            )
        )

    def save_command(self, command: DeskCommand) -> None:
        self._session.execute(
            update(desk_commands)
            .where(desk_commands.c.command_id == command.command_id)
            .values(
                accepted_height_mm=command.accepted_height_mm,
                state=command.state.value,
                state_reason=command.state_reason,
                sent_at=command.sent_at,
                finished_at=command.finished_at,
            )
        )

    def active_batches(self) -> list[MovementBatch]:
        rows = self._session.execute(
            select(movement_batches)
            .where(movement_batches.c.state.in_(ACTIVE_BATCH_VALUES))
            .order_by(movement_batches.c.batch_id)
        ).all()
        return self._with_commands(rows)

    def batches_for_viewer(
        self, user_id: int | None, desk_id: str | None, active_only: bool, limit: int
    ) -> list[MovementBatch]:
        statement = select(movement_batches).order_by(movement_batches.c.batch_id.desc()).limit(limit)
        if active_only:
            statement = statement.where(movement_batches.c.state.in_(ACTIVE_BATCH_VALUES))
        if user_id is not None:
            visible = movement_batches.c.requested_by == user_id
            if desk_id is not None:
                touches_desk = exists().where(
                    desk_commands.c.batch_id == movement_batches.c.batch_id,
                    desk_commands.c.desk_id == desk_id,
                )
                visible = or_(visible, touches_desk)
            statement = statement.where(visible)
        return self._with_commands(self._session.execute(statement).all())

    def active_command_for_desk(self, desk_id: str) -> DeskCommand | None:
        row = self._session.execute(
            select(desk_commands).where(
                desk_commands.c.desk_id == desk_id,
                desk_commands.c.state.in_(ACTIVE_COMMAND_VALUES),
            )
        ).first()
        return _command(row) if row else None
