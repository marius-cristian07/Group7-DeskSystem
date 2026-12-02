from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from DeskSystemPROJECT.Domain.errors import Conflict, DeskNotFound
from DeskSystemPROJECT.Domain.models import (
    Desk,
    DeskError,
    DeskSnapshot,
    ErrorEntry,
    ErrorKind,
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
        return height_mm

    def stop_desk(self, desk_id: str) -> int:
        return self.set_target(desk_id, self.get_desk(desk_id).height_mm)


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


class FakeUnitOfWork:
    def __init__(self, factory: "FakeUowFactory") -> None:
        self._factory = factory
        self.desks = factory.repository
        self.users = factory.user_repository

    def __enter__(self) -> "FakeUnitOfWork":
        repo, users = self.desks, self.users
        self._saved = (dict(repo.desks), list(repo.readings), list(repo.errors))
        self._saved_users = (dict(users.users), dict(users.password_hashes), dict(users.sessions))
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


class FakeUowFactory:
    """Callable like a UowFactory; every unit shares one in-memory repository."""

    def __init__(self) -> None:
        self.repository = InMemoryDeskRepository()
        self.user_repository = InMemoryUserRepository()
        self.active = False
        self.commits = 0

    def __call__(self) -> FakeUnitOfWork:
        return FakeUnitOfWork(self)
