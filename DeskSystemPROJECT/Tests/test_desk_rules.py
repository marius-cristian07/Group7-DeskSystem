from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from DeskSystemPROJECT.Domain.desk_rules import faults, new_error_entries, posture, should_store_reading
from DeskSystemPROJECT.Domain.models import Connectivity, Desk, ErrorEntry, Fault, Posture, Reading
from DeskSystemPROJECT.Tests.fakes import make_snapshot

ONLINE = Connectivity.ONLINE
T0 = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)


# --- faults ---------------------------------------------------------------------------------

@pytest.mark.parametrize(
    "flag, fault",
    [
        ("is_anti_collision", Fault.ANTI_COLLISION),
        ("is_position_lost", Fault.POSITION_LOST),
        ("is_overload_up", Fault.OVERLOAD_UP),
        ("is_overload_down", Fault.OVERLOAD_DOWN),
    ],
)
def test_each_flag_is_its_own_fault(flag, fault):
    assert faults(make_snapshot(**{flag: True})) == [fault]


def test_normal_desk_has_no_fault():
    assert faults(make_snapshot()) == []


def test_abnormal_status_without_flag_is_status_fault():
    assert faults(make_snapshot(status="Error")) == [Fault.STATUS_FAULT]


def test_collision_status_with_its_flag_is_only_anti_collision():
    assert faults(make_snapshot(status="Collision", is_anti_collision=True)) == [Fault.ANTI_COLLISION]


def test_old_error_codes_are_not_current_faults():
    assert faults(make_snapshot(last_errors=(ErrorEntry(120, 93), ErrorEntry(80, 57)))) == []


def test_faults_also_accept_a_stored_desk():
    desk = Desk("d", "n", "m", ONLINE, Posture.SITTING, status="Normal", is_overload_up=True)
    assert faults(desk) == [Fault.OVERLOAD_UP]


# --- posture --------------------------------------------------------------------------------

def test_above_unclaimed_midpoint_is_standing():
    assert posture(ONLINE, 1100, 0, None, None, None) == Posture.STANDING


def test_below_unclaimed_midpoint_is_sitting():
    assert posture(ONLINE, 720, 0, None, None, None) == Posture.SITTING


@pytest.mark.parametrize("height", [990, 995, 1000, 1005, 1010])
@pytest.mark.parametrize("previous", [Posture.SITTING, Posture.STANDING])
def test_inside_band_keeps_previous_sitting_or_standing(height, previous):
    assert posture(ONLINE, height, 0, None, None, previous) == previous


def test_just_outside_band_ignores_previous():
    assert posture(ONLINE, 1011, 0, None, None, Posture.SITTING) == Posture.STANDING
    assert posture(ONLINE, 989, 0, None, None, Posture.STANDING) == Posture.SITTING


@pytest.mark.parametrize("previous", [Posture.MOVING, Posture.UNKNOWN, None])
@pytest.mark.parametrize("height, expected", [(995, Posture.SITTING), (1000, Posture.STANDING), (1005, Posture.STANDING)])
def test_inside_band_without_sitting_or_standing_history_compares_plainly(previous, height, expected):
    assert posture(ONLINE, height, 0, None, None, previous) == expected


@pytest.mark.parametrize("speed", [32, -32])
def test_any_speed_is_moving(speed):
    assert posture(ONLINE, 900, speed, None, None, Posture.SITTING) == Posture.MOVING


@pytest.mark.parametrize("connectivity", [Connectivity.OFFLINE, Connectivity.UNKNOWN])
def test_not_online_is_unknown(connectivity):
    assert posture(connectivity, 1100, 0, None, None, Posture.STANDING) == Posture.UNKNOWN


def test_claimed_midpoint_uses_sit_and_stand_heights():
    # sit 720 and stand 1100: midpoint 910
    assert posture(ONLINE, 950, 0, 720, 1100, None) == Posture.STANDING
    assert posture(ONLINE, 880, 0, 720, 1100, None) == Posture.SITTING
    assert posture(ONLINE, 915, 0, 720, 1100, Posture.SITTING) == Posture.SITTING


# --- new_error_entries ----------------------------------------------------------------------

def test_first_sight_reports_nothing():
    assert new_error_entries(None, [ErrorEntry(120, 93)]) == []


def test_simulator_restart_reports_nothing():
    previous = [ErrorEntry(500, 57), ErrorEntry(120, 93)]
    assert new_error_entries(previous, [ErrorEntry(10, 93)]) == []


def test_only_entries_not_seen_before_are_new():
    previous = [ErrorEntry(120, 93)]
    current = [ErrorEntry(300, 57), ErrorEntry(120, 93)]
    assert new_error_entries(previous, current) == [ErrorEntry(300, 57)]


def test_unchanged_list_reports_nothing():
    assert new_error_entries([ErrorEntry(120, 93)], [ErrorEntry(120, 93)]) == []


def test_empty_previous_list_is_not_first_sight():
    assert new_error_entries([], [ErrorEntry(5, 1)]) == [ErrorEntry(5, 1)]


# --- should_store_reading -------------------------------------------------------------------

DESK = Desk(
    "d", "n", "m", ONLINE, Posture.SITTING,
    height_mm=720, speed_mms=0, status="Normal", activations_counter=3,
)
READING = Reading("d", T0, 720, 0, Posture.SITTING, "Normal", 3)


def test_store_when_there_is_no_reading():
    assert should_store_reading(None, DESK, T0, 60)


def test_skip_when_nothing_changed_within_heartbeat():
    assert not should_store_reading(READING, DESK, T0 + timedelta(seconds=59), 60)


def test_store_heartbeat_when_last_reading_is_old():
    assert should_store_reading(READING, DESK, T0 + timedelta(seconds=60), 60)


@pytest.mark.parametrize(
    "change",
    [
        {"height_mm": 750},
        {"speed_mms": 32},
        {"status": "Collision"},
        {"posture": Posture.STANDING},
        {"activations_counter": 4},
    ],
)
def test_store_on_any_change(change):
    assert should_store_reading(READING, replace(DESK, **change), T0 + timedelta(seconds=1), 60)
