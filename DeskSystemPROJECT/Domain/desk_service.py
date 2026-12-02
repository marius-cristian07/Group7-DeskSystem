from datetime import datetime, timedelta

from DeskSystemPROJECT.Domain import desk_rules
from DeskSystemPROJECT.Domain.errors import Conflict, Forbidden, Invalid, NotFound
from DeskSystemPROJECT.Domain.models import Claim, ClaimView, Desk, DeskError, DeskView, Reading, Role, User
from DeskSystemPROJECT.Domain.ports import Clock, UnitOfWork, UowFactory

HISTORY_HOURS_MAX = 168
HISTORY_LIMIT_MAX = 2000
ZONE_MAX = 20

FREE = ClaimView(claimed=False, is_me=False, user_name=None)


def _require_manager(viewer: User, action: str) -> None:
    if viewer.role != Role.MANAGER:
        raise Forbidden("forbidden", f"Only a manager can {action}.")


class DeskService:
    def __init__(self, uow_factory: UowFactory, clock: Clock, stale_after_s: float) -> None:
        self._uow_factory = uow_factory
        self._clock = clock
        self._stale_after = timedelta(seconds=stale_after_s)

    def _view(
        self, viewer: User, desk: Desk, claim: Claim | None, active_batch_id: int | None, now: datetime
    ) -> DeskView:
        # A desk never read has no age to trust, so it counts as stale (fail closed).
        stale = desk.last_seen_at is None or now - desk.last_seen_at > self._stale_after
        if claim is None:
            claim_view = FREE
        else:
            is_me = claim.user_id == viewer.user_id
            claim_view = ClaimView(
                claimed=True,
                is_me=is_me,
                # Other users only learn that the desk is taken, not by whom.
                user_name=claim.user_name if is_me or viewer.role == Role.MANAGER else None,
            )
        return DeskView(
            desk_id=desk.desk_id,
            name=desk.name,
            zone=desk.zone,
            pos_x=desk.pos_x,
            pos_y=desk.pos_y,
            height_mm=desk.height_mm,
            speed_mms=desk.speed_mms,
            posture=desk.posture,
            connectivity=desk.connectivity,
            stale=stale,
            faults=tuple(desk_rules.faults(desk)),
            min_height_mm=desk.min_height_mm,
            max_height_mm=desk.max_height_mm,
            last_seen_at=desk.last_seen_at,
            claim=claim_view,
            active_batch_id=active_batch_id,
        )

    def _views(self, uow: UnitOfWork, viewer: User, desks: list[Desk]) -> list[DeskView]:
        claims = {claim.desk_id: claim for claim in uow.claims.list_active()}
        now = self._clock.now()
        views = []
        for desk in desks:
            command = uow.movements.active_command_for_desk(desk.desk_id)
            batch_id = command.batch_id if command else None
            views.append(self._view(viewer, desk, claims.get(desk.desk_id), batch_id, now))
        return views

    def _claimed_desk_ids(self, uow: UnitOfWork, viewer: User) -> list[str]:
        claim = uow.claims.active_for_user(viewer.user_id)
        return [claim.desk_id] if claim else []

    def list_desks(self, viewer: User) -> list[DeskView]:
        with self._uow_factory() as uow:
            return self._views(uow, viewer, uow.desks.list())

    def get_desk(self, viewer: User, desk_id: str) -> DeskView:
        with self._uow_factory() as uow:
            desk = uow.desks.get(desk_id)
            if desk is None:
                raise NotFound("desk_not_found", "Desk not found.")
            return self._views(uow, viewer, [desk])[0]

    def update_layout(
        self,
        viewer: User,
        desk_id: str,
        zone: str | None = None,
        pos_x: int | None = None,
        pos_y: int | None = None,
        change_position: bool = False,
    ) -> DeskView:
        """change_position False keeps the stored position; True sets it, None clearing it."""
        _require_manager(viewer, "change the floor layout")
        if zone is not None:
            zone = zone.strip()
            if not 1 <= len(zone) <= ZONE_MAX:
                raise Invalid("invalid_request", f"Zone must be 1 to {ZONE_MAX} characters.")
        if change_position:
            if (pos_x is None) != (pos_y is None):
                raise Invalid("invalid_request", "Set pos_x and pos_y together.")
            if pos_x is not None and pos_y is not None and (pos_x < 0 or pos_y < 0):
                raise Invalid("invalid_request", "Positions cannot be negative.")
        with self._uow_factory() as uow:
            desk = uow.desks.get(desk_id)
            if desk is None:
                raise NotFound("desk_not_found", "Desk not found.")
            new_zone = desk.zone if zone is None else zone
            new_x, new_y = (pos_x, pos_y) if change_position else (desk.pos_x, desk.pos_y)
            if new_x is not None and any(
                other.desk_id != desk_id and (other.pos_x, other.pos_y) == (new_x, new_y)
                for other in uow.desks.list()
            ):
                raise Conflict("position_taken", "Another desk already has that position.")
            uow.desks.update_layout(desk_id, new_zone, new_x, new_y)
            updated = uow.desks.get(desk_id)
            assert updated is not None
            return self._views(uow, viewer, [updated])[0]

    def history(self, viewer: User, desk_id: str, hours: int, limit: int) -> list[Reading]:
        if not 1 <= hours <= HISTORY_HOURS_MAX:
            raise Invalid("invalid_request", f"hours must be 1 to {HISTORY_HOURS_MAX}.")
        if not 1 <= limit <= HISTORY_LIMIT_MAX:
            raise Invalid("invalid_request", f"limit must be 1 to {HISTORY_LIMIT_MAX}.")
        since = self._clock.now() - timedelta(hours=hours)
        with self._uow_factory() as uow:
            if uow.desks.get(desk_id) is None:
                raise NotFound("desk_not_found", "Desk not found.")
            if viewer.role != Role.MANAGER and desk_id not in self._claimed_desk_ids(uow, viewer):
                raise Forbidden("forbidden", "Claim this desk to see its history.")
            return uow.desks.history(desk_id, since, limit)

    def list_errors(self, viewer: User, open_only: bool) -> list[DeskError]:
        with self._uow_factory() as uow:
            desk_ids = None if viewer.role == Role.MANAGER else self._claimed_desk_ids(uow, viewer)
            if desk_ids == []:
                return []
            if open_only:
                return uow.desks.list_unresolved_errors(desk_ids)
            return uow.desks.list_errors(open_only=False, desk_ids=desk_ids)

    def acknowledge_error(self, viewer: User, error_id: int) -> DeskError:
        _require_manager(viewer, "acknowledge errors")
        with self._uow_factory() as uow:
            if uow.desks.get_error(error_id) is None:
                raise NotFound("error_not_found", "Error not found.")
            uow.desks.acknowledge_error(error_id, viewer.user_id, self._clock.now())
            error = uow.desks.get_error(error_id)
        assert error is not None
        return error
