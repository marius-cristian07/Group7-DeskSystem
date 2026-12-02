import math
from datetime import datetime, timedelta

from DeskSystemPROJECT.Domain import desk_rules
from DeskSystemPROJECT.Domain.errors import Conflict, Forbidden, Invalid, NotFound
from DeskSystemPROJECT.Domain.models import (
    BatchKind,
    BatchState,
    BatchView,
    Connectivity,
    MovementBatch,
    Role,
    User,
)
from DeskSystemPROJECT.Domain.ports import Clock, UnitOfWork, UowFactory

LIST_LIMIT = 100


class MovementService:
    """Creates movement requests and shows them. It never sends anything: the engine does."""

    def __init__(self, uow_factory: UowFactory, clock: Clock, stale_after_s: float) -> None:
        self._uow_factory = uow_factory
        self._clock = clock
        self._stale_after = timedelta(seconds=stale_after_s)

    def create_manual(self, user: User, desk_id: str, target_height_mm: int) -> BatchView:
        now = self._clock.now()
        with self._uow_factory() as uow:
            desk = uow.desks.get(desk_id)
            if desk is None:
                raise NotFound("desk_not_found", "Desk not found.")
            claim = uow.claims.active_for_desk(desk_id)
            # Managers too: a manual move is only ever for the person at the desk.
            if claim is None or claim.user_id != user.user_id:
                raise Forbidden("not_your_desk", "You can only move the desk you have claimed.")
            # bool is an int subclass, and the simulator accepts decimals (F23): exact type only.
            if type(target_height_mm) is not int or not (
                desk.min_height_mm <= target_height_mm <= desk.max_height_mm
            ):
                raise Invalid(
                    "height_out_of_range",
                    f"Target must be a whole number from {desk.min_height_mm} to {desk.max_height_mm} mm.",
                )
            if uow.movements.active_command_for_desk(desk_id) is not None:
                raise Conflict("desk_busy", "Desk is already moving.")
            stale = desk.last_seen_at is None or now - desk.last_seen_at > self._stale_after
            if desk.connectivity != Connectivity.ONLINE or stale:
                raise Conflict("desk_unavailable", "The desk is not reporting right now.")
            if desk_rules.faults(desk):
                raise Conflict("desk_faulty", "The desk reports a fault and cannot be moved.")
            batch = uow.movements.create_batch(
                kind=BatchKind.MANUAL,
                zone=desk.zone,
                requested_by=user.user_id,
                requires_warning=False,
                state=BatchState.DISPATCHING,
                created_at=now,
                targets=[(desk_id, target_height_mm)],
            )
        return self._view(user, batch, None, now)

    def list_batches(self, viewer: User, active_only: bool) -> list[BatchView]:
        now = self._clock.now()
        with self._uow_factory() as uow:
            own_desk = self._own_desk(uow, viewer)
            if viewer.role == Role.MANAGER:
                batches = uow.movements.batches_for_viewer(None, None, active_only, LIST_LIMIT)
            else:
                batches = uow.movements.batches_for_viewer(viewer.user_id, own_desk, active_only, LIST_LIMIT)
        return [self._view(viewer, batch, own_desk, now) for batch in batches]

    def get_batch(self, viewer: User, batch_id: int) -> BatchView:
        now = self._clock.now()
        with self._uow_factory() as uow:
            own_desk = self._own_desk(uow, viewer)
            batch = uow.movements.get_batch(batch_id)
        visible = batch is not None and (
            viewer.role == Role.MANAGER
            or batch.requested_by == viewer.user_id
            or any(command.desk_id == own_desk for command in batch.commands)
        )
        if batch is None or not visible:
            # Same answer for "not there" and "not yours": ids of other people's batches stay private.
            raise NotFound("batch_not_found", "Movement not found.")
        return self._view(viewer, batch, own_desk, now)

    @staticmethod
    def _own_desk(uow: UnitOfWork, viewer: User) -> str | None:
        claim = uow.claims.active_for_user(viewer.user_id)
        return claim.desk_id if claim else None

    @staticmethod
    def _view(viewer: User, batch: MovementBatch, own_desk: str | None, now: datetime) -> BatchView:
        if viewer.role == Role.MANAGER or batch.requested_by == viewer.user_id:
            commands = batch.commands
        else:
            commands = tuple(c for c in batch.commands if c.desk_id == own_desk)
        seconds_remaining = None
        if batch.state == BatchState.COUNTDOWN and batch.countdown_ends_at is not None:
            left = (batch.countdown_ends_at - now).total_seconds()
            seconds_remaining = max(0, math.ceil(left))
        return BatchView(
            batch_id=batch.batch_id,
            kind=batch.kind,
            zone=batch.zone,
            state=batch.state,
            state_reason=batch.state_reason,
            requires_warning=batch.requires_warning,
            seconds_remaining=seconds_remaining,
            created_at=batch.created_at,
            commands=commands,
        )

