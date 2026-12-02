from dataclasses import replace
from datetime import timedelta

import pytest

from DeskSystemPROJECT.Domain.errors import Conflict, Forbidden, Invalid, NotFound
from DeskSystemPROJECT.Domain.models import (
    BatchKind,
    BatchState,
    CommandState,
    Connectivity,
    Desk,
    Posture,
    Role,
)
from DeskSystemPROJECT.Domain.movement_service import MovementService
from DeskSystemPROJECT.Tests.fakes import DESK_A, DESK_B


@pytest.fixture
def people(uow_factory):
    users = uow_factory.user_repository
    return (
        users.add("Ada", "ada@example.com", "x", Role.USER),
        users.add("Bob", "bob@example.com", "x", Role.USER),
        users.add("Maja", "maja@example.com", "x", Role.MANAGER),
    )


@pytest.fixture
def repo(uow_factory, clock, people):
    repo = uow_factory.repository
    for desk_id in (DESK_A, DESK_B):
        repo.desks[desk_id] = Desk(
            desk_id=desk_id, name=desk_id, manufacturer="Desk-O-Matic Co.", connectivity=Connectivity.ONLINE,
            posture=Posture.SITTING, zone="B", height_mm=720, speed_mms=0, status="Normal",
            last_seen_at=clock.now(),
        )
    ada, bob, _ = people
    uow_factory.claim_repository.add(ada.user_id, DESK_A, clock.now())
    uow_factory.claim_repository.add(bob.user_id, DESK_B, clock.now())
    return repo


@pytest.fixture
def service(uow_factory, clock, repo):
    return MovementService(uow_factory, clock, stale_after_s=5)


def rejected(error_type, code, call):
    with pytest.raises(error_type) as caught:
        call()
    assert caught.value.code == code


def assert_nothing_stored(uow_factory):
    assert uow_factory.movement_repository.batches == {}
    assert uow_factory.movement_repository.commands == {}


def test_manual_request_is_stored_and_nothing_is_sent(service, people, uow_factory, clock):
    ada = people[0]
    view = service.create_manual(ada, DESK_A, 1100)

    assert (view.kind, view.state, view.requires_warning, view.zone) == (
        BatchKind.MANUAL, BatchState.DISPATCHING, False, "B"
    )
    [command] = view.commands
    assert (command.desk_id, command.target_height_mm, command.state, command.sent_at) == (
        DESK_A, 1100, CommandState.PENDING, None
    )
    repo = uow_factory.movement_repository
    assert len(repo.batches) == 1 and len(repo.commands) == 1
    stored = repo.get_batch(view.batch_id)
    assert (stored.requested_by, stored.created_at, stored.dispatched_at) == (ada.user_id, clock.now(), None)
    # The service has no gateway; "nothing sent" means the stored command was never marked sent.
    [stored_command] = stored.commands
    assert (stored_command.state, stored_command.sent_at, stored_command.accepted_height_mm) == (
        CommandState.PENDING, None, None
    )


def test_unknown_desk(service, people):
    rejected(NotFound, "desk_not_found", lambda: service.create_manual(people[0], "00:00:00:00:00:00", 1000))


def test_someone_elses_desk_is_not_yours(service, people):
    rejected(Forbidden, "not_your_desk", lambda: service.create_manual(people[0], DESK_B, 1000))


def test_manager_without_the_claim_cannot_move_it(service, people):
    rejected(Forbidden, "not_your_desk", lambda: service.create_manual(people[2], DESK_A, 1000))


def test_released_desk_is_not_yours(service, people, uow_factory, clock):
    uow_factory.claim_repository.release(1, clock.now(), "released")
    rejected(Forbidden, "not_your_desk", lambda: service.create_manual(people[0], DESK_A, 1000))


@pytest.mark.parametrize("target", [679, 1321, 5000, -1, 1000.5, 1000.0, True])
def test_height_out_of_range(service, people, uow_factory, target):
    rejected(Invalid, "height_out_of_range", lambda: service.create_manual(people[0], DESK_A, target))
    assert_nothing_stored(uow_factory)


def test_desk_limits_are_inclusive(service, people, uow_factory):
    uow_factory.repository.desks[DESK_A] = replace(
        uow_factory.repository.desks[DESK_A], min_height_mm=700, max_height_mm=1200
    )
    rejected(Invalid, "height_out_of_range", lambda: service.create_manual(people[0], DESK_A, 699))
    assert service.create_manual(people[0], DESK_A, 1200).commands[0].target_height_mm == 1200


def test_second_request_while_one_is_active_is_busy(service, people, uow_factory):
    service.create_manual(people[0], DESK_A, 1100)
    rejected(Conflict, "desk_busy", lambda: service.create_manual(people[0], DESK_A, 900))
    assert len(uow_factory.movement_repository.batches) == 1


@pytest.mark.parametrize("connectivity", [Connectivity.OFFLINE, Connectivity.UNKNOWN])
def test_desk_not_online_is_unavailable(service, people, uow_factory, connectivity):
    uow_factory.repository.desks[DESK_A] = replace(uow_factory.repository.desks[DESK_A], connectivity=connectivity)
    rejected(Conflict, "desk_unavailable", lambda: service.create_manual(people[0], DESK_A, 1100))


def test_stale_reading_is_unavailable(service, people, clock):
    clock.advance(5.5)
    rejected(Conflict, "desk_unavailable", lambda: service.create_manual(people[0], DESK_A, 1100))


def test_desk_never_seen_is_unavailable(service, people, uow_factory):
    uow_factory.repository.desks[DESK_A] = replace(uow_factory.repository.desks[DESK_A], last_seen_at=None)
    rejected(Conflict, "desk_unavailable", lambda: service.create_manual(people[0], DESK_A, 1100))


@pytest.mark.parametrize(
    "changes",
    [
        {"is_anti_collision": True, "status": "Collision"},
        {"is_position_lost": True},
        {"is_overload_up": True},
        {"is_overload_down": True},
        {"status": "Error"},
    ],
)
def test_faulty_desk(service, people, uow_factory, changes):
    uow_factory.repository.desks[DESK_A] = replace(uow_factory.repository.desks[DESK_A], **changes)
    rejected(Conflict, "desk_faulty", lambda: service.create_manual(people[0], DESK_A, 1100))
    assert_nothing_stored(uow_factory)


def test_failed_request_stores_nothing(service, people, uow_factory):
    rejected(Forbidden, "not_your_desk", lambda: service.create_manual(people[0], DESK_B, 1000))
    assert_nothing_stored(uow_factory)


def test_viewers_see_own_batches_and_only_their_own_command(service, people, uow_factory, clock):
    ada, bob, maja = people
    mine = service.create_manual(ada, DESK_A, 1100)
    # A batch by someone else that also touches Bob's desk, like a later group movement.
    group = uow_factory.movement_repository.create_batch(
        BatchKind.GROUP, "B", maja.user_id, True, BatchState.QUEUED, clock.now(), []
    )
    uow_factory.movement_repository.commands[99] = replace(
        mine.commands[0], command_id=99, batch_id=group.batch_id, desk_id=DESK_B, state=CommandState.PENDING
    )

    assert [b.batch_id for b in service.list_batches(ada, active_only=True)] == [mine.batch_id]
    assert [b.batch_id for b in service.list_batches(bob, active_only=True)] == [group.batch_id]
    [bobs_view] = service.list_batches(bob, active_only=False)
    assert [c.desk_id for c in bobs_view.commands] == [DESK_B]
    assert {b.batch_id for b in service.list_batches(maja, active_only=True)} == {mine.batch_id, group.batch_id}

    assert service.get_batch(ada, mine.batch_id).batch_id == mine.batch_id
    rejected(NotFound, "batch_not_found", lambda: service.get_batch(bob, mine.batch_id))
    rejected(NotFound, "batch_not_found", lambda: service.get_batch(ada, 999))
    assert service.get_batch(maja, mine.batch_id).commands[0].desk_id == DESK_A


def test_active_filter_hides_finished_batches(service, people, uow_factory):
    view = service.create_manual(people[0], DESK_A, 1100)
    repo = uow_factory.movement_repository
    repo.save_batch(replace(repo.get_batch(view.batch_id), state=BatchState.COMPLETED))
    assert service.list_batches(people[0], active_only=True) == []
    assert [b.state for b in service.list_batches(people[0], active_only=False)] == [BatchState.COMPLETED]


def test_seconds_remaining_only_in_countdown(service, people, uow_factory, clock):
    view = service.create_manual(people[0], DESK_A, 1100)
    assert view.seconds_remaining is None
    repo = uow_factory.movement_repository
    repo.save_batch(replace(
        repo.get_batch(view.batch_id), state=BatchState.COUNTDOWN,
        countdown_ends_at=clock.now() + timedelta(seconds=8.2),
    ))
    assert service.get_batch(people[0], view.batch_id).seconds_remaining == 9
