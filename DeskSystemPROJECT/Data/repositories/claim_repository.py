from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from DeskSystemPROJECT.Data.tables import desk_claims, users
from DeskSystemPROJECT.Domain.errors import Conflict
from DeskSystemPROJECT.Domain.models import Claim

CONFLICTS = {
    "uq_desk_claims_active_desk": ("desk_already_claimed", "Someone else already has this desk."),
    "uq_desk_claims_active_user": ("user_already_has_claim", "You already have a desk. Release it first."),
}

# The claimant's current preferences come along: posture and views need them with the claim.
CLAIM_SELECT = select(
    desk_claims,
    users.c.name.label("user_name"),
    users.c.sit_height_mm,
    users.c.stand_height_mm,
).join(users, users.c.user_id == desk_claims.c.user_id)


def _claim(row: Any) -> Claim:
    return Claim(
        claim_id=row.claim_id,
        user_id=row.user_id,
        desk_id=row.desk_id,
        claimed_at=row.claimed_at,
        user_name=row.user_name,
        sit_height_mm=row.sit_height_mm,
        stand_height_mm=row.stand_height_mm,
        released_at=row.released_at,
        release_reason=row.release_reason,
    )


class SqlClaimRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, user_id: int, desk_id: str, at: datetime) -> Claim:
        statement = (
            insert(desk_claims)
            .values(user_id=user_id, desk_id=desk_id, claimed_at=at)
            .returning(desk_claims.c.claim_id)
        )
        # The savepoint keeps the unit usable for the caller after a duplicate.
        try:
            with self._session.begin_nested():
                claim_id = self._session.execute(statement).scalar_one()
        except IntegrityError as error:
            for index, (code, message) in CONFLICTS.items():
                if index in str(error.orig):
                    raise Conflict(code, message) from None
            raise
        row = self._session.execute(CLAIM_SELECT.where(desk_claims.c.claim_id == claim_id)).one()
        return _claim(row)

    def active_for_desk(self, desk_id: str) -> Claim | None:
        row = self._session.execute(
            CLAIM_SELECT.where(desk_claims.c.desk_id == desk_id, desk_claims.c.released_at.is_(None))
        ).first()
        return _claim(row) if row else None

    def active_for_user(self, user_id: int) -> Claim | None:
        row = self._session.execute(
            CLAIM_SELECT.where(desk_claims.c.user_id == user_id, desk_claims.c.released_at.is_(None))
        ).first()
        return _claim(row) if row else None

    def list_active(self) -> list[Claim]:
        rows = self._session.execute(
            CLAIM_SELECT.where(desk_claims.c.released_at.is_(None)).order_by(desk_claims.c.claim_id)
        )
        return [_claim(row) for row in rows]

    def release(self, claim_id: int, at: datetime, reason: str) -> None:
        self._session.execute(
            update(desk_claims)
            .where(desk_claims.c.claim_id == claim_id, desk_claims.c.released_at.is_(None))
            .values(released_at=at, release_reason=reason)
        )
