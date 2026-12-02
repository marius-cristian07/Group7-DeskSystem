import logging
from dataclasses import replace
from datetime import datetime

from DeskSystemPROJECT.Domain import desk_rules
from DeskSystemPROJECT.Domain.errors import DeskNotFound, GatewayUnavailable
from DeskSystemPROJECT.Domain.models import (
    Claim,
    Connectivity,
    Desk,
    DeskSnapshot,
    ErrorKind,
    Fault,
    Posture,
    Reading,
)
from DeskSystemPROJECT.Domain.ports import Clock, DeskGateway, UnitOfWork, UowFactory

logger = logging.getLogger(__name__)

FAULT_KINDS = [ErrorKind(fault.value) for fault in Fault]


class MonitoringService:
    def __init__(
        self, gateway: DeskGateway, uow_factory: UowFactory, clock: Clock, heartbeat_s: float
    ) -> None:
        self._gateway = gateway
        self._uow_factory = uow_factory
        self._clock = clock
        self._heartbeat_s = heartbeat_s

    def poll_once(self) -> None:
        try:
            listed = self._gateway.list_desk_ids()
        except GatewayUnavailable:
            self._mark_all_unknown()
            return

        # Every simulator read happens before the transaction opens (no HTTP inside one).
        reads: dict[str, tuple[datetime, DeskSnapshot | Connectivity]] = {}
        for desk_id in listed:
            read_at = self._clock.now()
            try:
                reads[desk_id] = (read_at, self._gateway.get_desk(desk_id))
            except DeskNotFound:
                reads[desk_id] = (read_at, Connectivity.OFFLINE)
            except GatewayUnavailable:
                reads[desk_id] = (read_at, Connectivity.UNKNOWN)
            except Exception:
                # Fail closed for this desk only; the others are still read.
                logger.exception("Unexpected error reading a desk")
                reads[desk_id] = (read_at, Connectivity.UNKNOWN)

        now = self._clock.now()
        with self._uow_factory() as uow:
            known = {desk.desk_id: desk for desk in uow.desks.list()}
            open_incidents = {
                (error.desk_id, error.kind)
                for error in uow.desks.list_errors(open_only=True, desk_ids=None)
            }
            claims = {claim.desk_id: claim for claim in uow.claims.list_active()}
            for desk_id in sorted(known.keys() | reads.keys()):
                previous = known.get(desk_id)
                read_at, result = reads.get(desk_id, (now, Connectivity.OFFLINE))
                if isinstance(result, DeskSnapshot):
                    self._record_online(
                        uow, previous, result, read_at, open_incidents, claims.get(desk_id)
                    )
                elif previous is not None:
                    # A desk never read successfully has no name yet, so it waits for a good read.
                    self._record_unreachable(uow, previous, result, now, open_incidents)

    def _mark_all_unknown(self) -> None:
        with self._uow_factory() as uow:
            for desk in uow.desks.list():
                uow.desks.upsert(
                    replace(desk, connectivity=Connectivity.UNKNOWN, posture=Posture.UNKNOWN)
                )

    def _record_online(
        self,
        uow: UnitOfWork,
        previous: Desk | None,
        snapshot: DeskSnapshot,
        read_at: datetime,
        open_incidents: set[tuple[str, ErrorKind]],
        claim: Claim | None,
    ) -> None:
        desk_id = snapshot.desk_id
        new_posture = desk_rules.posture(
            Connectivity.ONLINE,
            snapshot.height_mm,
            snapshot.speed_mms,
            claim.sit_height_mm if claim else None,
            claim.stand_height_mm if claim else None,
            previous.posture if previous else None,
        )
        observed = dict(
            name=snapshot.name,
            manufacturer=snapshot.manufacturer,
            connectivity=Connectivity.ONLINE,
            posture=new_posture,
            height_mm=snapshot.height_mm,
            speed_mms=snapshot.speed_mms,
            status=snapshot.status,
            is_position_lost=snapshot.is_position_lost,
            is_overload_up=snapshot.is_overload_up,
            is_overload_down=snapshot.is_overload_down,
            is_anti_collision=snapshot.is_anti_collision,
            activations_counter=snapshot.activations_counter,
            sit_stand_counter=snapshot.sit_stand_counter,
            last_seen_at=read_at,
            last_errors=snapshot.last_errors,
        )
        desk = replace(previous, **observed) if previous else Desk(desk_id=desk_id, **observed)
        uow.desks.upsert(desk)

        active = {ErrorKind(fault.value) for fault in desk_rules.faults(snapshot)}
        for kind in FAULT_KINDS:
            is_open = (desk_id, kind) in open_incidents
            if kind in active and not is_open:
                uow.desks.open_error(desk_id, kind, read_at)
            elif kind not in active and is_open:
                uow.desks.clear_error(desk_id, kind, read_at)
        if (desk_id, ErrorKind.OFFLINE) in open_incidents:
            uow.desks.clear_error(desk_id, ErrorKind.OFFLINE, read_at)

        for entry in desk_rules.new_error_entries(
            previous.last_errors if previous else None, snapshot.last_errors
        ):
            uow.desks.add_error_event(desk_id, entry, read_at)

        last = uow.desks.last_reading(desk_id)
        if desk_rules.should_store_reading(last, desk, read_at, self._heartbeat_s):
            uow.desks.add_reading(
                Reading(
                    desk_id=desk_id,
                    recorded_at=read_at,
                    height_mm=snapshot.height_mm,
                    speed_mms=snapshot.speed_mms,
                    posture=new_posture,
                    status=snapshot.status,
                    activations_counter=snapshot.activations_counter,
                )
            )

    def _record_unreachable(
        self,
        uow: UnitOfWork,
        previous: Desk,
        connectivity: Connectivity,
        now: datetime,
        open_incidents: set[tuple[str, ErrorKind]],
    ) -> None:
        # Height, flags and last_seen_at stay as last read; fault incidents stay as they are,
        # because going offline says nothing about whether the fault ended.
        uow.desks.upsert(replace(previous, connectivity=connectivity, posture=Posture.UNKNOWN))
        # Unknown means no information, so it neither opens nor clears an offline incident.
        if connectivity == Connectivity.OFFLINE and (previous.desk_id, ErrorKind.OFFLINE) not in open_incidents:
            uow.desks.open_error(previous.desk_id, ErrorKind.OFFLINE, now)
