from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from DeskSystemPROJECT.Domain.errors import Conflict, DeskNotFound
from DeskSystemPROJECT.Domain.models import (
    ACTIVE_BATCH_STATES,
    ACTIVE_COMMAND_STATES,
    BatchKind,
    BatchState,
    Claim,
    CommandState,
    Desk,
    DeskCommand,
    DeskError,
    DeskSnapshot,
    ErrorEntry,
    ErrorKind,
    MovementBatch,
    Reading,
    Role,
    SessionRecord,
    User,
)

DESK_A = "cd:fb:1a:53:fb:e6"
DESK_B = "ee:62:5b:b8:73:1d"


def make_snapshot(desk_id: str = DESK_A, **changes: object) -> DeskSnapshot:
    snapshot = DeskSnapshot(
        desk_id=desk_id,
        name="DESK 4486",
        manufacturer="Desk-O-Matic Co.",
        height_mm=680,
        speed_mms=0,
        status="Normal",
        is_position_lost=False,
        is_overload_up=False,
        is_overload_down=False,
        is_anti_collision=False,
        activations_counter=25,
        sit_stand_counter=1,
        last_errors=(ErrorEntry(120, 93),),
    )
    return replace(snapshot, **changes)


class FakeClock:
    def __init__(self, start: datetime = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)) -> None:
        self.current = start

    def now(self) -> datetime:
        return self.current

    def advance(self, seconds: float) -> None:
        self.current += timedelta(seconds=seconds)


class FakeGateway:
    """Scripted simulator. Records every set_target and any call made inside a transaction."""

    def __init__(self) -> None:
        self.desks: dict[str, DeskSnapshot] = {}
        self.extra_listed: list[str] = []  # listed but answering 404 unless they have a desk
        self.list_error: Exception | None = None
        self.read_errors: dict[str, Exception] = {}
        self.set_target_calls: list[tuple[str, int]] = []
        # desk_id -> what set_target answers: an accepted height, or an exception to raise.
        self.set_target_answers: dict[str, int | Exception] = {}
        # Called with (desk_id, height) at the moment of sending, to inspect stored state then.
        self.on_set_target: Callable[[str, int], None] | None = None
        self.stop_calls: list[str] = []
        # desk_id -> exception stop_desk raises after the call has been counted.
        self.stop_errors: dict[str, Exception] = {}
        self.transaction_open: Callable[[], bool] = lambda: False
        self.calls_in_transaction = 0

    def put(self, snapshot: DeskSnapshot) -> None:
        self.desks[snapshot.desk_id] = snapshot

    def _call(self) -> None:
        if self.transaction_open():
            self.calls_in_transaction += 1

    def list_desk_ids(self) -> list[str]:
        self._call()
        if self.list_error is not None:
            raise self.list_error
        return list(self.desks) + [d for d in self.extra_listed if d not in self.desks]

    def get_desk(self, desk_id: str) -> DeskSnapshot:
        self._call()
        if desk_id in self.read_errors:
            raise self.read_errors[desk_id]
        if desk_id not in self.desks:
            raise DeskNotFound()
        return self.desks[desk_id]

    def set_target(self, desk_id: str, height_mm: int) -> int:
        self._call()
        self.set_target_calls.append((desk_id, height_mm))
        if self.on_set_target is not None:
            self.on_set_target(desk_id, height_mm)
        answer = self.set_target_answers.get(desk_id, height_mm)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def stop_desk(self, desk_id: str) -> int:
        # Counted apart from set_target, so tests can tell a stop from a resent command.
        self._call()
        self.stop_calls.append(desk_id)
        if desk_id in self.stop_errors:
            raise self.stop_errors[desk_id]
        return self.desks[desk_id].height_mm if desk_id in self.desks else 0


MANAGED_COLUMNS = ("zone", "pos_x", "pos_y", "min_height_mm", "max_height_mm")


class InMemoryDeskRepository:
    def __init__(self) -> None:
        self.desks: dict[str, Desk] = {}
        self.readings: list[Reading] = []
        self.errors: list[DeskError] = []

    def list(self) -> list[Desk]:
        return [self.desks[k] for k in sorted(self.desks)]

    def get(self, desk_id: str) -> Desk | None:
        return self.desks.get(desk_id)

    def upsert(self, desk: Desk) -> None:
        existing = self.desks.get(desk.desk_id)
        if existing is not None:
            # Same rule as the SQL upsert: managed columns are never overwritten by the monitor.
            desk = replace(desk, **{c: getattr(existing, c) for c in MANAGED_COLUMNS})
        self.desks[desk.desk_id] = desk

    def add_reading(self, reading: Reading) -> None:
        self.readings.append(reading)

    def last_reading(self, desk_id: str) -> Reading | None:
        mine = [r for r in self.readings if r.desk_id == desk_id]
        return mine[-1] if mine else None

    def history(self, desk_id: str, since: datetime, limit: int) -> list[Reading]:
        mine = [r for r in self.readings if r.desk_id == desk_id and r.recorded_at >= since]
        return sorted(mine, key=lambda r: r.recorded_at, reverse=True)[:limit]

    def open_error(self, desk_id: str, kind: ErrorKind, at: datetime) -> None:
        if not any(e.desk_id == desk_id and e.kind == kind and e.cleared_at is None for e in self.errors):
            self.errors.append(DeskError(len(self.errors) + 1, desk_id, kind, first_seen_at=at))

    def clear_error(self, desk_id: str, kind: ErrorKind, at: datetime) -> None:
        self.errors = [
            replace(e, cleared_at=at) if e.desk_id == desk_id and e.kind == kind and e.cleared_at is None else e
            for e in self.errors
        ]

    def add_error_event(self, desk_id: str, entry: ErrorEntry, at: datetime) -> None:
        self.errors.append(
            DeskError(
                len(self.errors) + 1,
                desk_id,
                ErrorKind.ERROR_CODE,
                first_seen_at=at,
                error_code=entry.code,
                source_time_s=entry.time_s,
                cleared_at=at,
            )
        )

    def list_errors(self, open_only: bool, desk_ids: Sequence[str] | None) -> list[DeskError]:
        return [
            e
            for e in self.errors
            if (not open_only or e.cleared_at is None) and (desk_ids is None or e.desk_id in desk_ids)
        ]

    def list_unresolved_errors(self, desk_ids: Sequence[str] | None) -> list[DeskError]:
        return [
            e
            for e in reversed(self.errors)
            if (e.cleared_at is None or e.acknowledged_at is None)
            and (desk_ids is None or e.desk_id in desk_ids)
        ]

    def update_layout(self, desk_id: str, zone: str, pos_x: int | None, pos_y: int | None) -> None:
        if pos_x is not None and any(
            d.desk_id != desk_id and (d.pos_x, d.pos_y) == (pos_x, pos_y) for d in self.desks.values()
        ):
            raise Conflict("position_taken", "Another desk already has that position.")
        self.desks[desk_id] = replace(self.desks[desk_id], zone=zone, pos_x=pos_x, pos_y=pos_y)

    def get_error(self, error_id: int) -> DeskError | None:
        return next((e for e in self.errors if e.error_id == error_id), None)

    def acknowledge_error(self, error_id: int, user_id: int, at: datetime) -> None:
        self.errors = [
            replace(e, acknowledged_at=at, acknowledged_by=user_id)
            if e.error_id == error_id and e.acknowledged_at is None
            else e
            for e in self.errors
        ]


class InMemoryUserRepository:
    def __init__(self) -> None:
        self.users: dict[int, User] = {}
        self.password_hashes: dict[int, str] = {}
        self.sessions: dict[str, SessionRecord] = {}

    def add(self, name: str, email: str, password_hash: str, role: Role) -> User:
        if any(u.email.lower() == email.lower() for u in self.users.values()):
            raise Conflict("email_taken", "An account with this email already exists.")
        user = User(len(self.users) + 1, name, email, role)
        self.users[user.user_id] = user
        self.password_hashes[user.user_id] = password_hash
        return user

    def get(self, user_id: int) -> User | None:
        return self.users.get(user_id)

    def get_credentials(self, email: str) -> tuple[User, str] | None:
        for user in self.users.values():
            if user.email.lower() == email.lower():
                return user, self.password_hashes[user.user_id]
        return None

    def list(self) -> list[User]:
        return [self.users[k] for k in sorted(self.users)]

    def update_preferences(
        self, user_id: int, sit_height_mm: int, stand_height_mm: int, sit_limit_min: int
    ) -> User:
        user = replace(
            self.users[user_id],
            sit_height_mm=sit_height_mm,
            stand_height_mm=stand_height_mm,
            sit_limit_min=sit_limit_min,
        )
        self.users[user_id] = user
        return user

    def add_session(self, session: SessionRecord) -> None:
        self.sessions[session.token_hash] = session

    def get_session(self, token_hash: str) -> SessionRecord | None:
        return self.sessions.get(token_hash)

    def delete_session(self, token_hash: str) -> None:
        self.sessions.pop(token_hash, None)

    def delete_expired_sessions(self, now: datetime) -> None:
        self.sessions = {k: s for k, s in self.sessions.items() if s.expires_at > now}


class InMemoryClaimRepository:
    """Same uniqueness rules as the partial unique indexes on desk_claims."""

    def __init__(self, users: InMemoryUserRepository) -> None:
        self._users = users
        # claim_id -> (user_id, desk_id, claimed_at, released_at, release_reason)
        self.rows: dict[int, tuple[int, str, datetime, datetime | None, str | None]] = {}

    def _claim(self, claim_id: int) -> Claim:
        user_id, desk_id, claimed_at, released_at, reason = self.rows[claim_id]
        user = self._users.users[user_id]
        return Claim(
            claim_id, user_id, desk_id, claimed_at, user.name, user.sit_height_mm,
            user.stand_height_mm, released_at, reason,
        )

    def add(self, user_id: int, desk_id: str, at: datetime) -> Claim:
        active = [row for row in self.rows.values() if row[3] is None]
        if any(row[1] == desk_id for row in active):
            raise Conflict("desk_already_claimed", "Someone else already has this desk.")
        if any(row[0] == user_id for row in active):
            raise Conflict("user_already_has_claim", "You already have a desk.")
        claim_id = len(self.rows) + 1
        self.rows[claim_id] = (user_id, desk_id, at, None, None)
        return self._claim(claim_id)

    def active_for_desk(self, desk_id: str) -> Claim | None:
        return next((c for c in self.list_active() if c.desk_id == desk_id), None)

    def active_for_user(self, user_id: int) -> Claim | None:
        return next((c for c in self.list_active() if c.user_id == user_id), None)

    def list_active(self) -> list[Claim]:
        return [self._claim(k) for k in sorted(self.rows) if self.rows[k][3] is None]

    def release(self, claim_id: int, at: datetime, reason: str) -> None:
        user_id, desk_id, claimed_at, released_at, _ = self.rows[claim_id]
        if released_at is None:
            self.rows[claim_id] = (user_id, desk_id, claimed_at, at, reason)


class InMemoryMovementRepository:
    """Same rule as the partial unique index on desk_commands: one active command per desk."""

    def __init__(self) -> None:
        self.batches: dict[int, MovementBatch] = {}  # stored without commands
        self.commands: dict[int, DeskCommand] = {}
        self.locks: list[int] = []

    def _check_unique(self, command: DeskCommand) -> None:
        if command.state in ACTIVE_COMMAND_STATES and any(
            other.desk_id == command.desk_id
            and other.command_id != command.command_id
            and other.state in ACTIVE_COMMAND_STATES
            for other in self.commands.values()
        ):
            raise Conflict("desk_busy", "Desk is already moving.")

    def _full(self, batch_id: int) -> MovementBatch:
        commands = tuple(c for _, c in sorted(self.commands.items()) if c.batch_id == batch_id)
        return replace(self.batches[batch_id], commands=commands)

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
        batch_id = len(self.batches) + 1
        new_commands = []
        for desk_id, target in targets:
            command = DeskCommand(
                len(self.commands) + len(new_commands) + 1, batch_id, desk_id, target, CommandState.PENDING
            )
            self._check_unique(command)
            new_commands.append(command)
        self.batches[batch_id] = MovementBatch(
            batch_id, kind, zone, requested_by, requires_warning, state, created_at
        )
        for command in new_commands:
            self.commands[command.command_id] = command
        return self._full(batch_id)

    def get_batch(self, batch_id: int) -> MovementBatch | None:
        return self._full(batch_id) if batch_id in self.batches else None

    def lock_batch(self, batch_id: int) -> MovementBatch | None:
        self.locks.append(batch_id)
        return self.get_batch(batch_id)

    def save_batch(self, batch: MovementBatch) -> None:
        self.batches[batch.batch_id] = replace(batch, commands=())

    def save_command(self, command: DeskCommand) -> None:
        self._check_unique(command)
        self.commands[command.command_id] = command

    def active_batches(self) -> list[MovementBatch]:
        return [self._full(k) for k in sorted(self.batches) if self.batches[k].state in ACTIVE_BATCH_STATES]

    def batches_for_viewer(
        self, user_id: int | None, desk_id: str | None, active_only: bool, limit: int
    ) -> list[MovementBatch]:
        found = []
        for batch_id in sorted(self.batches, reverse=True):
            batch = self._full(batch_id)
            if active_only and batch.state not in ACTIVE_BATCH_STATES:
                continue
            if user_id is not None and batch.requested_by != user_id and not any(
                c.desk_id == desk_id for c in batch.commands
            ):
                continue
            found.append(batch)
        return found[:limit]

    def active_command_for_desk(self, desk_id: str) -> DeskCommand | None:
        return next(
            (c for c in self.commands.values() if c.desk_id == desk_id and c.state in ACTIVE_COMMAND_STATES),
            None,
        )


class FakeUnitOfWork:
    def __init__(self, factory: "FakeUowFactory") -> None:
        self._factory = factory
        self.desks = factory.repository
        self.users = factory.user_repository
        self.claims = factory.claim_repository
        self.movements = factory.movement_repository

    def __enter__(self) -> "FakeUnitOfWork":
        repo, users = self.desks, self.users
        self._saved = (dict(repo.desks), list(repo.readings), list(repo.errors))
        self._saved_users = (dict(users.users), dict(users.password_hashes), dict(users.sessions))
        self._saved_claims = dict(self.claims.rows)
        self._saved_movements = (dict(self.movements.batches), dict(self.movements.commands))
        self._factory.active = True
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self._factory.active = False
        if exc_type is None:
            self._factory.commits += 1
        else:
            repo, users = self.desks, self.users
            repo.desks, repo.readings, repo.errors = self._saved
            users.users, users.password_hashes, users.sessions = self._saved_users
            self.claims.rows = self._saved_claims
            self.movements.batches, self.movements.commands = self._saved_movements


class FakeUowFactory:
    """Callable like a UowFactory; every unit shares one in-memory repository."""

    def __init__(self) -> None:
        self.repository = InMemoryDeskRepository()
        self.user_repository = InMemoryUserRepository()
        self.claim_repository = InMemoryClaimRepository(self.user_repository)
        self.movement_repository = InMemoryMovementRepository()
        self.active = False
        self.commits = 0

    def __call__(self) -> FakeUnitOfWork:
        return FakeUnitOfWork(self)
