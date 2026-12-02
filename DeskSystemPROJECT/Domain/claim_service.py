from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from DeskSystemPROJECT.Domain.desk_service import DeskService
from DeskSystemPROJECT.Domain.errors import Conflict, Forbidden, NotFound
from DeskSystemPROJECT.Domain.models import DeskView, Role, User
from DeskSystemPROJECT.Domain.ports import Clock, UowFactory

RELEASED_BY_USER = "released"
RELEASED_BY_MANAGER = "manager"
RELEASED_EXPIRED = "expired"


class ClaimService:
    def __init__(
        self,
        uow_factory: UowFactory,
        clock: Clock,
        desks: DeskService,
        office_timezone: str,
        release_time: time,
    ) -> None:
        self._uow_factory = uow_factory
        self._clock = clock
        self._desks = desks
        self._timezone = ZoneInfo(office_timezone)
        self._release_time = release_time

    def claim(self, user: User, desk_id: str) -> DeskView:
        # An offline or faulty desk can still be claimed: the claim says whose desk it is,
        # and movement has its own checks.
        now = self._clock.now()
        with self._uow_factory() as uow:
            if uow.desks.get(desk_id) is None:
                raise NotFound("desk_not_found", "Desk not found.")
            if uow.claims.active_for_user(user.user_id) is not None:
                raise Conflict("user_already_has_claim", "You already have a desk. Release it first.")
            if uow.claims.active_for_desk(desk_id) is not None:
                raise Conflict("desk_already_claimed", "Someone else already has this desk.")
            # The unique indexes catch two requests at once; the checks above give the message.
            uow.claims.add(user.user_id, desk_id, now)
        return self._desks.get_desk(user, desk_id)

    def release(self, user: User, desk_id: str) -> None:
        now = self._clock.now()
        with self._uow_factory() as uow:
            if uow.desks.get(desk_id) is None:
                raise NotFound("desk_not_found", "Desk not found.")
            claim = uow.claims.active_for_desk(desk_id)
            if claim is None:
                raise Conflict("not_claimed", "Nobody has claimed this desk.")
            if claim.user_id == user.user_id:
                reason = RELEASED_BY_USER
            elif user.role == Role.MANAGER:
                reason = RELEASED_BY_MANAGER
            else:
                raise Forbidden("forbidden", "Only the person who claimed the desk or a manager can release it.")
            uow.claims.release(claim.claim_id, now, reason)

    def last_release_at(self, now: datetime) -> datetime:
        """The most recent office release time at or before now, as an aware datetime."""
        local = now.astimezone(self._timezone)
        # Combining the local date with the zone gives the right offset on both sides of a
        # daylight saving change, which a fixed UTC hour would not.
        release = datetime.combine(local.date(), self._release_time, tzinfo=self._timezone)
        if release > local:
            release = datetime.combine(
                local.date() - timedelta(days=1), self._release_time, tzinfo=self._timezone
            )
        return release

    def release_expired(self) -> int:
        now = self._clock.now()
        cutoff = self.last_release_at(now)
        released = 0
        with self._uow_factory() as uow:
            for claim in uow.claims.list_active():
                if claim.claimed_at < cutoff:
                    uow.claims.release(claim.claim_id, now, RELEASED_EXPIRED)
                    released += 1
        return released
