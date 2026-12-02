from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import datetime
from types import TracebackType
from typing import Protocol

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


class Clock(Protocol):
    def now(self) -> datetime:
        """Current time, timezone-aware UTC."""
        ...


class DeskGateway(Protocol):
    def list_desk_ids(self) -> list[str]: ...

    def get_desk(self, desk_id: str) -> DeskSnapshot: ...

    def set_target(self, desk_id: str, height_mm: int) -> int:
        """Returns the target the simulator accepted, not the current height."""
        ...

    def stop_desk(self, desk_id: str) -> int: ...


class DeskRepository(Protocol):
    def list(self) -> list[Desk]: ...

    def get(self, desk_id: str) -> Desk | None: ...

    def upsert(self, desk: Desk) -> None: ...

    def add_reading(self, reading: Reading) -> None: ...

    def last_reading(self, desk_id: str) -> Reading | None: ...

    def history(self, desk_id: str, since: datetime, limit: int) -> list[Reading]:
        """Readings at or after since, newest first."""
        ...

    def open_error(self, desk_id: str, kind: ErrorKind, at: datetime) -> None:
        """Opens an incident unless one of that kind is already open for the desk."""
        ...

    def clear_error(self, desk_id: str, kind: ErrorKind, at: datetime) -> None:
        """Clears the open incident of that kind, if there is one."""
        ...

    def add_error_event(self, desk_id: str, entry: ErrorEntry, at: datetime) -> None:
        """Stores one lastErrors entry as an error_code event that is already cleared."""
        ...

    def list_errors(self, open_only: bool, desk_ids: Sequence[str] | None) -> list[DeskError]:
        """open_only means not cleared. desk_ids None means every desk."""
        ...

    def list_unresolved_errors(self, desk_ids: Sequence[str] | None) -> list[DeskError]:
        """Errors not cleared or not acknowledged, newest first. desk_ids None means every desk."""
        ...

    def update_layout(self, desk_id: str, zone: str, pos_x: int | None, pos_y: int | None) -> None:
        """Raises Conflict("position_taken") when another desk already has the position."""
        ...

    def get_error(self, error_id: int) -> DeskError | None: ...

    def acknowledge_error(self, error_id: int, user_id: int, at: datetime) -> None:
        """Sets the acknowledgement unless the error already has one."""
        ...


class UserRepository(Protocol):
    def add(self, name: str, email: str, password_hash: str, role: Role) -> User:
        """Raises Conflict("email_taken") when the email exists in any letter case."""
        ...

    def get(self, user_id: int) -> User | None: ...

    def get_credentials(self, email: str) -> tuple[User, str] | None:
        """The user and their stored password hash, looked up case-insensitively."""
        ...

    def list(self) -> list[User]: ...

    def update_preferences(
        self, user_id: int, sit_height_mm: int, stand_height_mm: int, sit_limit_min: int
    ) -> User: ...

    def add_session(self, session: SessionRecord) -> None: ...

    def get_session(self, token_hash: str) -> SessionRecord | None: ...

    def delete_session(self, token_hash: str) -> None: ...

    def delete_expired_sessions(self, now: datetime) -> None: ...


class UnitOfWork(Protocol):
    desks: DeskRepository
    users: UserRepository

    def __enter__(self) -> "UnitOfWork": ...

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Commits on a normal exit, rolls back on an exception."""
        ...


UowFactory = Callable[[], UnitOfWork]
