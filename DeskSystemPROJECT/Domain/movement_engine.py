import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from DeskSystemPROJECT.Domain import desk_rules
from DeskSystemPROJECT.Domain.errors import (
    DomainError,
    GatewayOutcomeUnknown,
    GatewayRejected,
    GatewayUnavailable,
)
from DeskSystemPROJECT.Domain.models import (
    ACTIVE_BATCH_STATES,
    ACTIVE_COMMAND_STATES,
    PRE_DISPATCH_STATES,
    BatchKind,
    BatchState,
    CommandState,
    Desk,
    DeskCommand,
    DeskSnapshot,
    MovementBatch,
)
from DeskSystemPROJECT.Domain.ports import Clock, DeskGateway, UnitOfWork, UowFactory

logger = logging.getLogger(__name__)

ARRIVAL_TOLERANCE_MM = 5
STOPPED_SHORT_AFTER_SECONDS = 5

BACKEND_RESTART = "backend_restart"
DESK_UNREACHABLE = "desk_unreachable"
STALE_READING = "stale_reading"
DESK_FAULTY = "desk_faulty"
HEIGHT_OUT_OF_RANGE = "height_out_of_range"
NOT_CLAIMED = "not_claimed"
OUTCOME_UNKNOWN = "outcome_unknown"
REJECTED = "rejected"
NOT_SENT = "not_sent"
DESK_FAULT = "desk_fault"
STOPPED_SHORT = "stopped_short"
TIMEOUT = "timeout"


@dataclass(frozen=True)
class EngineSettings:
    stale_after_seconds: float
    command_timeout_seconds: float


def batch_result(commands: Sequence[DeskCommand]) -> BatchState:
    """The final batch state once every command is final (contract section 5)."""
    states = [command.state for command in commands]
    if states and all(state == CommandState.COMPLETED for state in states):
        return BatchState.COMPLETED
    if states and all(state == CommandState.CANCELLED for state in states):
        return BatchState.CANCELLED
    if all(command.sent_at is None for command in commands):
        return BatchState.BLOCKED
    if CommandState.COMPLETED in states:
        return BatchState.PARTIAL
    if CommandState.UNVERIFIED in states:
        return BatchState.UNVERIFIED
    return BatchState.FAILED


def _replace_command(commands: Sequence[DeskCommand], updated: DeskCommand) -> list[DeskCommand]:
    return [updated if c.command_id == updated.command_id else c for c in commands]


class MovementEngine:
    """The only code that moves desks. One step per call; workers.py calls tick() in a loop."""

    def __init__(
        self, gateway: DeskGateway, uow_factory: UowFactory, clock: Clock, settings: EngineSettings
    ) -> None:
        self._gateway = gateway
        self._uow_factory = uow_factory
        self._clock = clock
        self._stale_after = timedelta(seconds=settings.stale_after_seconds)
        self._timeout = timedelta(seconds=settings.command_timeout_seconds)

    # ---- start-up ----

    def recover_after_restart(self) -> None:
        """Nothing in flight survives a restart: nobody watched those desks while we were down."""
        now = self._clock.now()
        with self._uow_factory() as uow:
            for found in uow.movements.active_batches():
                batch = uow.movements.lock_batch(found.batch_id)
                if batch is None or batch.state not in ACTIVE_BATCH_STATES:
                    continue
                if batch.state in PRE_DISPATCH_STATES:
                    for command in batch.commands:
                        if command.state == CommandState.PENDING:
                            uow.movements.save_command(
                                replace(command, state=CommandState.CANCELLED,
                                        state_reason=BACKEND_RESTART, finished_at=now)
                            )
                    uow.movements.save_batch(
                        replace(batch, state=BatchState.CANCELLED, state_reason=BACKEND_RESTART, finished_at=now)
                    )
                    continue
                commands = []
                for command in batch.commands:
                    if command.state == CommandState.EXECUTING:
                        command = replace(command, state=CommandState.UNVERIFIED,
                                          state_reason=BACKEND_RESTART, finished_at=now)
                        uow.movements.save_command(command)
                    elif command.state == CommandState.PENDING:
                        command = replace(command, state=CommandState.BLOCKED,
                                          state_reason=BACKEND_RESTART, finished_at=now)
                        uow.movements.save_command(command)
                    commands.append(command)
                self._finish(uow, batch, commands, now)

    # ---- loop step ----

    def tick(self) -> None:
        with self._uow_factory() as uow:
            batches = uow.movements.active_batches()
        for batch in batches:
            if batch.state == BatchState.DISPATCHING:
                self._guarded(self._dispatch, batch)
        with self._uow_factory() as uow:
            batches = uow.movements.active_batches()
        for batch in batches:
            if batch.state == BatchState.EXECUTING:
                self._guarded(self._evaluate, batch)

    def _guarded(self, step: Callable[[MovementBatch], None], batch: MovementBatch) -> None:
        # One broken batch must not hold up the others; it is tried again next tick.
        try:
            step(batch)
        except Exception:
            logger.exception("Movement engine step failed for batch %s", batch.batch_id)

    # ---- dispatch ----

    def _dispatch(self, batch: MovementBatch) -> None:
        for command in batch.commands:
            if command.state == CommandState.PENDING:
                self._send(batch.batch_id, command.command_id, command.desk_id)
        now = self._clock.now()
        with self._uow_factory() as uow:
            locked = uow.movements.lock_batch(batch.batch_id)
            if locked is None or locked.state != BatchState.DISPATCHING:
                return
            if any(c.state == CommandState.PENDING for c in locked.commands):
                return
            if any(c.sent_at is not None for c in locked.commands):
                uow.movements.save_batch(replace(locked, state=BatchState.EXECUTING, dispatched_at=now))
            else:
                self._finish(uow, locked, list(locked.commands), now)

    def _send(self, batch_id: int, command_id: int, desk_id: str) -> None:
        # (1) Fresh read, before any transaction is open.
        read_at = self._clock.now()
        snapshot: DeskSnapshot | None
        try:
            snapshot = self._gateway.get_desk(desk_id)
        except DomainError:
            snapshot = None
        except Exception:
            logger.exception("Unexpected error reading a desk before sending")
            snapshot = None

        # (2) Precheck and record the intent; the commit happens before anything is sent.
        with self._uow_factory() as uow:
            batch = uow.movements.lock_batch(batch_id)
            if batch is None or batch.state != BatchState.DISPATCHING:
                return
            command = next((c for c in batch.commands if c.command_id == command_id), None)
            if command is None or command.state != CommandState.PENDING:
                return
            now = self._clock.now()
            reason = self._precheck(uow, batch, command, snapshot, read_at, now)
            if reason is not None:
                uow.movements.save_command(
                    replace(command, state=CommandState.BLOCKED, state_reason=reason, finished_at=now)
                )
                return
            command = replace(command, state=CommandState.EXECUTING, sent_at=now)
            uow.movements.save_command(command)

        # (3) Sent exactly once. Nothing below this line may lead to a second set_target.
        accepted: int | None = None
        failure: str | None = None
        try:
            accepted = self._gateway.set_target(desk_id, command.target_height_mm)
        except GatewayRejected:
            failure = REJECTED
        except GatewayUnavailable:
            failure = NOT_SENT
        except GatewayOutcomeUnknown:
            pass
        except Exception:
            # Unknown errors are treated as "may have been applied": the readings decide.
            logger.exception("Unexpected error sending a movement command")

        # (4) Store the answer.
        stop = False
        with self._uow_factory() as uow:
            batch = uow.movements.lock_batch(batch_id)
            current = next((c for c in batch.commands if c.command_id == command_id), None) if batch else None
            if current is None or current.state != CommandState.EXECUTING:
                return
            now = self._clock.now()
            if failure is not None:
                current = replace(current, state=CommandState.FAILED, state_reason=failure, finished_at=now)
            elif accepted is None:
                # Left executing: a later reading may still confirm it, otherwise it times out.
                current = replace(current, state_reason=OUTCOME_UNKNOWN)
            elif accepted != current.target_height_mm:
                # The simulator clamps silently; a different target means it did not do what we asked.
                current = replace(current, state=CommandState.FAILED, state_reason=REJECTED,
                                  accepted_height_mm=accepted, finished_at=now)
                # The desk is now travelling to a height nobody asked for.
                stop = True
            else:
                current = replace(current, accepted_height_mm=accepted)
            uow.movements.save_command(current)

        # (5) The failure is committed before stopping, and the stop is tried once: the command
        # is final, so no later tick reaches this desk again, and a failed stop is not retried.
        if stop:
            try:
                self._gateway.stop_desk(desk_id)
            except Exception:
                logger.exception("Stopping a desk after a clamped acceptance failed")

    def _precheck(
        self,
        uow: UnitOfWork,
        batch: MovementBatch,
        command: DeskCommand,
        snapshot: DeskSnapshot | None,
        read_at: datetime,
        now: datetime,
    ) -> str | None:
        desk = uow.desks.get(command.desk_id)
        if desk is None or snapshot is None:
            return DESK_UNREACHABLE
        if now - read_at > self._stale_after:
            return STALE_READING
        if desk_rules.faults(snapshot):
            return DESK_FAULTY
        target = command.target_height_mm
        if type(target) is not int or not desk.min_height_mm <= target <= desk.max_height_mm:
            return HEIGHT_OUT_OF_RANGE
        if batch.kind == BatchKind.MANUAL:
            # A manual move belongs to the claimant; a release since the request cancels the right.
            claim = uow.claims.active_for_desk(command.desk_id)
            if claim is None or claim.user_id != batch.requested_by:
                return NOT_CLAIMED
        return None

    # ---- evaluation ----

    def _evaluate(self, batch: MovementBatch) -> None:
        to_stop: list[str] = []
        with self._uow_factory() as uow:
            locked = uow.movements.lock_batch(batch.batch_id)
            if locked is None or locked.state != BatchState.EXECUTING:
                return
            now = self._clock.now()
            commands = list(locked.commands)
            for command in locked.commands:
                if command.state != CommandState.EXECUTING:
                    continue
                verdict = self._judge(command, uow.desks.get(command.desk_id), now)
                if verdict is None:
                    continue
                state, reason = verdict
                updated = replace(command, state=state, state_reason=reason, finished_at=now)
                uow.movements.save_command(updated)
                commands = _replace_command(commands, updated)
                if reason == DESK_FAULT:
                    to_stop.append(command.desk_id)
            if all(c.state not in ACTIVE_COMMAND_STATES for c in commands):
                self._finish(uow, locked, commands, now)
        # The failure is committed before stopping, so no later tick stops the same desk again.
        for desk_id in to_stop:
            try:
                self._gateway.stop_desk(desk_id)
            except Exception:
                logger.exception("Stopping a faulty desk failed")

    def _judge(
        self, command: DeskCommand, desk: Desk | None, now: datetime
    ) -> tuple[CommandState, str | None] | None:
        sent_at = command.sent_at
        if sent_at is None:
            return CommandState.UNVERIFIED, OUTCOME_UNKNOWN
        unknown = command.accepted_height_mm is None
        target = command.target_height_mm if unknown else command.accepted_height_mm
        fresh = (
            desk is not None
            and desk.last_seen_at is not None
            and desk.last_seen_at > sent_at
            and desk.height_mm is not None
        )
        if fresh:
            assert desk is not None and desk.height_mm is not None and desk.last_seen_at is not None
            if desk_rules.faults(desk):
                return CommandState.FAILED, DESK_FAULT
            if desk.speed_mms == 0:
                if abs(desk.height_mm - target) <= ARRIVAL_TOLERANCE_MM:
                    return CommandState.COMPLETED, None
                # A desk that never started cannot be told apart from an unknown send: only
                # an accepted command can have stopped short.
                if not unknown and desk.last_seen_at - sent_at > timedelta(seconds=STOPPED_SHORT_AFTER_SECONDS):
                    return CommandState.FAILED, STOPPED_SHORT
        if now - sent_at >= self._timeout:
            return CommandState.UNVERIFIED, OUTCOME_UNKNOWN if unknown else TIMEOUT
        return None

    # ---- result ----

    @staticmethod
    def _finish(
        uow: UnitOfWork, batch: MovementBatch, commands: Sequence[DeskCommand], now: datetime
    ) -> None:
        state = batch_result(commands)
        # The first unsuccessful command explains the batch, in the words the UI shows.
        reason = next(
            (c.state_reason for c in commands if c.state != CommandState.COMPLETED and c.state_reason),
            None,
        )
        uow.movements.save_batch(
            replace(batch, state=state, state_reason=None if state == BatchState.COMPLETED else reason,
                    finished_at=now, commands=tuple(commands))
        )
