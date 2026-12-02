from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import insert, text
from sqlalchemy.exc import IntegrityError

from DeskSystemPROJECT.Data.tables import desk_errors
from DeskSystemPROJECT.Data.unit_of_work import SqlUnitOfWork
from DeskSystemPROJECT.Domain.models import Connectivity, Desk, ErrorEntry, ErrorKind, Posture, Reading
from DeskSystemPROJECT.Domain.monitoring_service import MonitoringService
from DeskSystemPROJECT.Tests.fakes import DESK_A, DESK_B, FakeClock, FakeGateway, make_snapshot

T0 = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)

DESK = Desk(
    desk_id=DESK_A,
    name="DESK 4486",
    manufacturer="Desk-O-Matic Co.",
    connectivity=Connectivity.ONLINE,
    posture=Posture.SITTING,
    height_mm=720,
    speed_mms=0,
    status="Normal",
    is_anti_collision=True,
    activations_counter=25,
    sit_stand_counter=1,
    last_seen_at=T0,
    last_errors=(ErrorEntry(130, 93), ErrorEntry(120, 93)),
)


@pytest.fixture
def uow(db):
    return lambda: SqlUnitOfWork(db.session_factory)


def test_desk_round_trip(uow):
    with uow() as u:
        u.desks.upsert(DESK)
    with uow() as u:
        assert u.desks.get(DESK_A) == DESK
        assert u.desks.list() == [DESK]
        assert u.desks.get(DESK_B) is None


def test_upsert_updates_observed_columns_but_not_managed_ones(uow, db):
    with uow() as u:
        u.desks.upsert(DESK)
    with db.engine.begin() as connection:
        connection.execute(text("UPDATE desks SET zone = 'B', pos_x = 2, pos_y = 3"))
    with uow() as u:
        u.desks.upsert(replace(DESK, height_mm=1100, connectivity=Connectivity.OFFLINE))
    with uow() as u:
        stored = u.desks.get(DESK_A)
    assert (stored.zone, stored.pos_x, stored.pos_y) == ("B", 2, 3)
    assert (stored.height_mm, stored.connectivity) == (1100, Connectivity.OFFLINE)


def test_exception_rolls_the_unit_back(uow):
    with pytest.raises(RuntimeError):
        with uow() as u:
            u.desks.upsert(DESK)
            raise RuntimeError("boom")
    with uow() as u:
        assert u.desks.list() == []


def test_readings_round_trip_and_history_is_newest_first(uow):
    readings = [
        Reading(DESK_A, T0 + timedelta(seconds=s), 680 + s, 32, Posture.MOVING, "Normal", 26)
        for s in (0, 2, 1, 3)
    ]
    with uow() as u:
        u.desks.upsert(DESK)
        for reading in readings:
            u.desks.add_reading(reading)
    with uow() as u:
        assert u.desks.last_reading(DESK_A) == readings[3]
        assert u.desks.last_reading(DESK_B) is None
        history = u.desks.history(DESK_A, since=T0 + timedelta(seconds=1), limit=10)
        assert [r.height_mm for r in history] == [683, 682, 681]
        assert history[0] == readings[3]
        assert [r.height_mm for r in u.desks.history(DESK_A, since=T0, limit=2)] == [683, 682]


def test_open_incident_is_unique_and_open_error_is_idempotent(uow):
    with uow() as u:
        u.desks.upsert(DESK)
        u.desks.open_error(DESK_A, ErrorKind.ANTI_COLLISION, T0)
        u.desks.open_error(DESK_A, ErrorKind.ANTI_COLLISION, T0 + timedelta(seconds=1))
    with uow() as u:
        [incident] = u.desks.list_errors(open_only=True, desk_ids=None)
        assert (incident.kind, incident.first_seen_at, incident.cleared_at) == (ErrorKind.ANTI_COLLISION, T0, None)
        u.desks.clear_error(DESK_A, ErrorKind.ANTI_COLLISION, T0 + timedelta(seconds=5))
        u.desks.open_error(DESK_A, ErrorKind.ANTI_COLLISION, T0 + timedelta(seconds=9))
    with uow() as u:
        assert len(u.desks.list_errors(open_only=True, desk_ids=None)) == 1
        everything = u.desks.list_errors(open_only=False, desk_ids=None)
        assert [e.cleared_at for e in everything] == [None, T0 + timedelta(seconds=5)]


def test_database_rejects_a_second_open_incident(uow, db):
    with uow() as u:
        u.desks.upsert(DESK)
    row = {"desk_id": DESK_A, "kind": "offline", "first_seen_at": T0}
    with db.engine.begin() as connection:
        connection.execute(insert(desk_errors).values(row))
    with pytest.raises(IntegrityError):
        with db.engine.begin() as connection:
            connection.execute(insert(desk_errors).values(row))


def test_error_code_events_are_stored_cleared_and_may_repeat(uow):
    with uow() as u:
        u.desks.upsert(DESK)
        u.desks.add_error_event(DESK_A, ErrorEntry(130, 93), T0)
        u.desks.add_error_event(DESK_A, ErrorEntry(140, 93), T0)
    with uow() as u:
        assert u.desks.list_errors(open_only=True, desk_ids=None) == []
        events = u.desks.list_errors(open_only=False, desk_ids=[DESK_A])
        assert sorted((e.kind, e.error_code, e.source_time_s, e.cleared_at) for e in events) == [
            (ErrorKind.ERROR_CODE, 93, 130, T0),
            (ErrorKind.ERROR_CODE, 93, 140, T0),
        ]
        assert u.desks.list_errors(open_only=False, desk_ids=[DESK_B]) == []


def test_monitoring_poll_through_the_real_database(uow):
    gateway, clock = FakeGateway(), FakeClock()
    gateway.put(make_snapshot(DESK_A))
    gateway.put(make_snapshot(DESK_B, status="Collision", is_anti_collision=True, height_mm=1100))
    monitor = MonitoringService(gateway, uow, clock, heartbeat_s=60)
    monitor.poll_once()
    clock.advance(1)
    monitor.poll_once()

    with uow() as u:
        desks = {d.desk_id: d for d in u.desks.list()}
        assert {d.connectivity for d in desks.values()} == {Connectivity.ONLINE}
        assert desks[DESK_B].posture == Posture.STANDING
        assert [e.kind for e in u.desks.list_errors(open_only=False, desk_ids=None)] == [ErrorKind.ANTI_COLLISION]
        assert len(u.desks.history(DESK_A, since=T0, limit=100)) == 1
