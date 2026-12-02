from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from DeskSystemPROJECT.Data.tables import sessions, users
from DeskSystemPROJECT.Domain.errors import Conflict
from DeskSystemPROJECT.Domain.models import Role, SessionRecord, User

# Every column except password_hash, which is read only by get_credentials.
USER_COLUMNS = (
    users.c.user_id,
    users.c.name,
    users.c.email,
    users.c.role,
    users.c.sit_height_mm,
    users.c.stand_height_mm,
    users.c.sit_limit_min,
)


def _user(row: Any) -> User:
    return User(
        user_id=row.user_id,
        name=row.name,
        email=row.email,
        role=Role(row.role),
        sit_height_mm=row.sit_height_mm,
        stand_height_mm=row.stand_height_mm,
        sit_limit_min=row.sit_limit_min,
    )


class SqlUserRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, name: str, email: str, password_hash: str, role: Role) -> User:
        statement = (
            insert(users)
            .values(name=name, email=email, password_hash=password_hash, role=role.value)
            .returning(*USER_COLUMNS)
        )
        # The savepoint keeps the unit usable for the caller after a duplicate.
        try:
            with self._session.begin_nested():
                row = self._session.execute(statement).one()
        except IntegrityError as error:
            if "uq_users_email_lower" in str(error.orig):
                raise Conflict("email_taken", "An account with this email already exists.") from None
            raise
        return _user(row)

    def get(self, user_id: int) -> User | None:
        row = self._session.execute(select(*USER_COLUMNS).where(users.c.user_id == user_id)).first()
        return _user(row) if row else None

    def get_credentials(self, email: str) -> tuple[User, str] | None:
        row = self._session.execute(
            select(*USER_COLUMNS, users.c.password_hash).where(
                func.lower(users.c.email) == email.lower()
            )
        ).first()
        return (_user(row), row.password_hash) if row else None

    def list(self) -> list[User]:
        rows = self._session.execute(select(*USER_COLUMNS).order_by(users.c.user_id))
        return [_user(row) for row in rows]

    def update_preferences(
        self, user_id: int, sit_height_mm: int, stand_height_mm: int, sit_limit_min: int
    ) -> User:
        row = self._session.execute(
            update(users)
            .where(users.c.user_id == user_id)
            .values(
                sit_height_mm=sit_height_mm,
                stand_height_mm=stand_height_mm,
                sit_limit_min=sit_limit_min,
            )
            .returning(*USER_COLUMNS)
        ).one()
        return _user(row)

    def add_session(self, session: SessionRecord) -> None:
        self._session.execute(
            insert(sessions).values(
                token_hash=session.token_hash,
                user_id=session.user_id,
                created_at=session.created_at,
                expires_at=session.expires_at,
            )
        )

    def get_session(self, token_hash: str) -> SessionRecord | None:
        row = self._session.execute(
            select(sessions).where(sessions.c.token_hash == token_hash)
        ).first()
        if row is None:
            return None
        return SessionRecord(row.token_hash, row.user_id, row.created_at, row.expires_at)

    def delete_session(self, token_hash: str) -> None:
        self._session.execute(delete(sessions).where(sessions.c.token_hash == token_hash))

    def delete_expired_sessions(self, now: datetime) -> None:
        self._session.execute(delete(sessions).where(sessions.c.expires_at <= now))
