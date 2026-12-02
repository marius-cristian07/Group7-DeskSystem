from dataclasses import replace

import pytest

from DeskSystemPROJECT.Domain.errors import DeskNotFound, GatewayUnavailable
from DeskSystemPROJECT.Domain.models import Connectivity, ErrorEntry, ErrorKind, Posture
from DeskSystemPROJECT.Domain.monitoring_service import MonitoringService
from DeskSystemPROJECT.Tests.fakes import DESK_A, DESK_B, make_snapshot


@pytest.fixture
def repo(uow_factory):
    return uow_factory.repository


@pytest.fixture
def monitor(gateway, uow_factory, clock):
    return MonitoringService(gateway, uow_factory, clock, heartbeat_s=60)


@pytest.fixture
def two_desks(gateway):
    gateway.put(make_snapshot(DESK_A))
    gateway.put(make_snapshot(DESK_B, height_mm=1100))


def incidents(repo, kind, open_only=True):
    return [e for e in repo.list_errors(open_only=open_only, desk_ids=None) if e.kind == kind]


def test_first_sight_stores_desks_without_importing_old_errors(monitor, repo, clock, two_desks):
    monitor.poll_once()

    desks = {d.desk_id: d for d in repo.list()}
    assert desks[DESK_A].connectivity == Connectivity.ONLINE
    assert desks[DESK_A].posture == Posture.SITTING
    assert desks[DESK_B].posture == Posture.STANDING
    assert desks[DESK_A].last_seen_at == clock.now()
    assert desks[DESK_A].last_errors == (ErrorEntry(120, 93),)
    assert repo.list_errors(open_only=False, desk_ids=None) == []
    assert len(repo.readings) == 2


def test_collision_opens_one_incident_and_recovery_clears_it(monitor, gateway, repo, clock, two_desks):
    monitor.poll_once()
    collided = make_snapshot(
        DESK_A, status="Collision", is_anti_collision=True,
        last_errors=(ErrorEntry(130, 93), ErrorEntry(120, 93)),
    )
    gateway.put(collided)
    clock.advance(1)
    monitor.poll_once()
    opened_at = clock.now()
    for _ in range(3):
        clock.advance(1)
        monitor.poll_once()

    open_ = incidents(repo, ErrorKind.ANTI_COLLISION)
    assert [(e.desk_id, e.first_seen_at) for e in open_] == [(DESK_A, opened_at)]
    events = incidents(repo, ErrorKind.ERROR_CODE, open_only=False)
    assert [(e.error_code, e.source_time_s, e.cleared_at == e.first_seen_at) for e in events] == [(93, 130, True)]
    # Status "Collision" is explained by the flag, so there is no separate status fault.
    assert incidents(repo, ErrorKind.STATUS_FAULT, open_only=False) == []

    gateway.put(replace(collided, status="Normal", is_anti_collision=False))
    clock.advance(1)
    monitor.poll_once()

    assert incidents(repo, ErrorKind.ANTI_COLLISION) == []
    [closed] = incidents(repo, ErrorKind.ANTI_COLLISION, open_only=False)
    assert closed.cleared_at == clock.now()


def test_disappeared_desk_goes_offline_and_keeps_its_last_state(monitor, gateway, repo, clock, two_desks):
    monitor.poll_once()
    seen_at = clock.now()
    del gateway.desks[DESK_B]
    clock.advance(1)
    monitor.poll_once()
    clock.advance(1)
    monitor.poll_once()

    desk = repo.get(DESK_B)
    assert desk.connectivity == Connectivity.OFFLINE
    assert desk.posture == Posture.UNKNOWN
    assert desk.height_mm == 1100
    assert desk.last_seen_at == seen_at
    assert len(incidents(repo, ErrorKind.OFFLINE)) == 1
    assert repo.get(DESK_A).connectivity == Connectivity.ONLINE

    gateway.put(make_snapshot(DESK_B, height_mm=1100))
    clock.advance(1)
    monitor.poll_once()

    assert repo.get(DESK_B).connectivity == Connectivity.ONLINE
    assert incidents(repo, ErrorKind.OFFLINE) == []


def test_listed_desk_answering_404_is_offline(monitor, gateway, repo, clock, two_desks):
    monitor.poll_once()
    gateway.read_errors[DESK_B] = DeskNotFound()
    clock.advance(1)
    monitor.poll_once()

    assert repo.get(DESK_B).connectivity == Connectivity.OFFLINE
    assert len(incidents(repo, ErrorKind.OFFLINE)) == 1


def test_unreachable_simulator_makes_every_desk_unknown_without_offline_incidents(
    monitor, gateway, repo, clock, two_desks
):
    monitor.poll_once()
    gateway.list_error = GatewayUnavailable()
    clock.advance(1)
    monitor.poll_once()

    for desk in repo.list():
        assert desk.connectivity == Connectivity.UNKNOWN
        assert desk.posture == Posture.UNKNOWN
    assert repo.get(DESK_B).height_mm == 1100
    assert incidents(repo, ErrorKind.OFFLINE, open_only=False) == []

    gateway.list_error = None
    clock.advance(1)
    monitor.poll_once()
    assert all(d.connectivity == Connectivity.ONLINE for d in repo.list())


def test_one_failing_desk_does_not_stop_the_others(monitor, gateway, repo, clock, two_desks):
    monitor.poll_once()
    gateway.read_errors[DESK_A] = GatewayUnavailable()
    gateway.put(make_snapshot(DESK_B, height_mm=1200))
    clock.advance(1)
    monitor.poll_once()

    assert repo.get(DESK_A).connectivity == Connectivity.UNKNOWN
    assert repo.get(DESK_B).height_mm == 1200
    assert repo.get(DESK_B).last_seen_at == clock.now()
    assert incidents(repo, ErrorKind.OFFLINE, open_only=False) == []


def test_unexpected_read_error_fails_closed_for_that_desk_only(monitor, gateway, repo, clock, two_desks):
    monitor.poll_once()
    gateway.read_errors[DESK_A] = ValueError("bug")
    clock.advance(1)
    monitor.poll_once()

    assert repo.get(DESK_A).connectivity == Connectivity.UNKNOWN
    assert repo.get(DESK_B).connectivity == Connectivity.ONLINE


def test_fault_stays_open_while_desk_is_offline(monitor, gateway, repo, clock, two_desks):
    gateway.put(make_snapshot(DESK_A, status="Collision", is_anti_collision=True))
    monitor.poll_once()
    del gateway.desks[DESK_A]
    clock.advance(1)
    monitor.poll_once()

    desk = repo.get(DESK_A)
    assert desk.is_anti_collision
    assert len(incidents(repo, ErrorKind.ANTI_COLLISION)) == 1

    gateway.put(make_snapshot(DESK_A))
    clock.advance(1)
    monitor.poll_once()
    assert incidents(repo, ErrorKind.ANTI_COLLISION) == []


def test_heartbeat_reading_after_60_seconds(monitor, repo, clock, two_desks):
    monitor.poll_once()
    for _ in range(59):
        clock.advance(1)
        monitor.poll_once()
    assert len([r for r in repo.readings if r.desk_id == DESK_A]) == 1

    clock.advance(1)
    monitor.poll_once()
    readings = [r for r in repo.readings if r.desk_id == DESK_A]
    assert len(readings) == 2
    assert readings[-1].recorded_at == clock.now()


def test_movement_is_recorded_reading_by_reading(monitor, gateway, repo, clock, two_desks):
    monitor.poll_once()
    for height, speed in [(712, 32), (744, 32), (750, 0)]:
        gateway.put(make_snapshot(DESK_A, height_mm=height, speed_mms=speed, activations_counter=26))
        clock.advance(1)
        monitor.poll_once()

    readings = [(r.height_mm, r.posture) for r in repo.readings if r.desk_id == DESK_A]
    assert readings == [
        (680, Posture.SITTING),
        (712, Posture.MOVING),
        (744, Posture.MOVING),
        (750, Posture.SITTING),
    ]


def test_simulator_restart_imports_no_error_events(monitor, gateway, repo, clock):
    gateway.put(make_snapshot(DESK_A, last_errors=(ErrorEntry(900, 57), ErrorEntry(120, 93))))
    monitor.poll_once()
    gateway.put(make_snapshot(DESK_A, last_errors=(ErrorEntry(120, 93),)))
    clock.advance(1)
    monitor.poll_once()
    gateway.put(make_snapshot(DESK_A, last_errors=(ErrorEntry(200, 57), ErrorEntry(120, 93))))
    clock.advance(1)
    monitor.poll_once()

    events = incidents(repo, ErrorKind.ERROR_CODE, open_only=False)
    assert [(e.source_time_s, e.error_code) for e in events] == [(200, 57)]


def test_new_desk_whose_first_read_fails_is_not_stored(monitor, gateway, repo):
    gateway.extra_listed = [DESK_A]
    gateway.read_errors[DESK_A] = GatewayUnavailable()
    monitor.poll_once()
    assert repo.list() == []


def test_monitor_never_calls_the_simulator_inside_a_transaction_and_never_moves(
    monitor, gateway, clock, two_desks
):
    monitor.poll_once()
    del gateway.desks[DESK_B]
    clock.advance(1)
    monitor.poll_once()
    gateway.list_error = GatewayUnavailable()
    monitor.poll_once()

    assert gateway.calls_in_transaction == 0
    assert gateway.set_target_calls == []
