from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import insert, text
from sqlalchemy.exc import IntegrityError

from DeskSystemPROJECT.Data.tables import desk_commands
from DeskSystemPROJECT.Data.unit_of_work import SqlUnitOfWork
from DeskSystemPROJECT.Domain.errors import Conflict
from DeskSystemPROJECT.Domain.models import (
    BatchKind,
    BatchState,
    CommandState,
    Connectivity,
    Desk,
    Posture,
    Role,
)
from DeskSystemPROJECT.Tests.fakes import DESK_A, DESK_B

T0 = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)


@pytest.fixture
def setup(db):
    # The shared db fixture empties only the stage 02 tables (and, by cascade, commands and claims).
    with db.engine.begin() as connection:
        connection.execute(text(
            "TRUNCATE desk_commands, movement_batches, desk_claims, sessions, users RESTART IDENTITY CASCADE"
        ))
    uow = lambda: SqlUnitOfWork(db.session_factory)  # noqa: E731
    with uow() as u:
        for desk_id in (DESK_A, DESK_B):
            u.desks.upsert(Desk(desk_id=desk_id, name=desk_id, manufacturer="M",
                                connectivity=Connectivity.ONLINE, posture=Posture.SITTING))
        ada = u.users.add("Ada", "ada@example.com", "x", Role.USER)
        bob = u.users.add("Bob", "bob@example.com", "x", Role.USER)
    return uow, ada, bob


def manual(u, user_id, desk_id, target=1100, at=T0):
    return u.movements.create_batch(
        BatchKind.MANUAL, "A", user_id, False, BatchState.DISPATCHING, at, [(desk_id, target)]
    )


def test_second_active_command_for_a_desk_raises_desk_busy(setup):
    uow, ada, _ = setup
    with uow() as u:
        manual(u, ada.user_id, DESK_A)
    with pytest.raises(Conflict) as caught:
        with uow() as u:
            manual(u, ada.user_id, DESK_A, 900)
    assert caught.value.code == "desk_busy"
    with uow() as u:
        assert len(u.movements.active_batches()) == 1


def test_busy_desk_leaves_the_unit_usable(setup):
    uow, ada, _ = setup
    with uow() as u:
        manual(u, ada.user_id, DESK_A)
        with pytest.raises(Conflict):
            manual(u, ada.user_id, DESK_A, 900)
        manual(u, ada.user_id, DESK_B)
    with uow() as u:
        assert sorted(c.desk_id for b in u.movements.active_batches() for c in b.commands) == [DESK_A, DESK_B]


def test_the_index_itself_rejects_a_second_executing_command(setup, db):
    uow, ada, _ = setup
    with uow() as u:
        batch = manual(u, ada.user_id, DESK_A)
    with pytest.raises(IntegrityError):
        with db.engine.begin() as connection:
            connection.execute(insert(desk_commands).values(
                batch_id=batch.batch_id, desk_id=DESK_A, target_height_mm=900, state="executing"
            ))


def test_finished_command_frees_the_desk(setup):
    uow, ada, _ = setup
    with uow() as u:
        batch = manual(u, ada.user_id, DESK_A)
    with uow() as u:
        locked = u.movements.lock_batch(batch.batch_id)
        u.movements.save_command(replace(locked.commands[0], state=CommandState.COMPLETED, finished_at=T0))
        u.movements.save_batch(replace(locked, state=BatchState.COMPLETED, finished_at=T0))
    with uow() as u:
        assert u.movements.active_command_for_desk(DESK_A) is None
        assert u.movements.active_batches() == []
        manual(u, ada.user_id, DESK_A, 900)


def test_round_trip_of_batch_and_command(setup):
    uow, ada, _ = setup
    sent = T0 + timedelta(seconds=1)
    with uow() as u:
        created = manual(u, ada.user_id, DESK_A)
    [command] = created.commands
    assert (created.kind, created.state, created.requested_by, created.requires_warning, created.created_at) == (
        BatchKind.MANUAL, BatchState.DISPATCHING, ada.user_id, False, T0
    )
    assert (command.desk_id, command.target_height_mm, command.state, command.sent_at) == (
        DESK_A, 1100, CommandState.PENDING, None
    )
    with uow() as u:
        locked = u.movements.lock_batch(created.batch_id)
        u.movements.save_command(replace(
            locked.commands[0], state=CommandState.EXECUTING, sent_at=sent, accepted_height_mm=1100,
            state_reason="outcome_unknown",
        ))
        u.movements.save_batch(replace(locked, state=BatchState.EXECUTING, dispatched_at=sent))
    with uow() as u:
        stored = u.movements.get_batch(created.batch_id)
        active = u.movements.active_command_for_desk(DESK_A)
    assert (stored.state, stored.dispatched_at) == (BatchState.EXECUTING, sent)
    assert stored.commands[0] == active
    assert (active.state, active.sent_at, active.accepted_height_mm, active.state_reason) == (
        CommandState.EXECUTING, sent, 1100, "outcome_unknown"
    )
    with uow() as u:
        assert u.movements.get_batch(999) is None
        assert u.movements.lock_batch(999) is None


def test_batches_for_viewer(setup):
    uow, ada, bob = setup
    with uow() as u:
        adas = manual(u, ada.user_id, DESK_A)
        # Requested by someone else, touching Bob's desk.
        other = u.movements.create_batch(
            BatchKind.GROUP, "A", ada.user_id, True, BatchState.QUEUED, T0, [(DESK_B, 900)]
        )
    with uow() as u:
        assert [b.batch_id for b in u.movements.batches_for_viewer(None, None, True, 10)] == [
            other.batch_id, adas.batch_id
        ]
        assert [b.batch_id for b in u.movements.batches_for_viewer(bob.user_id, DESK_B, False, 10)] == [other.batch_id]
        assert u.movements.batches_for_viewer(bob.user_id, None, False, 10) == []
        assert len(u.movements.batches_for_viewer(None, None, False, 1)) == 1
        locked = u.movements.lock_batch(adas.batch_id)
        u.movements.save_batch(replace(locked, state=BatchState.CANCELLED))
    with uow() as u:
        assert [b.batch_id for b in u.movements.batches_for_viewer(ada.user_id, DESK_A, True, 10)] == [other.batch_id]
        assert len(u.movements.batches_for_viewer(ada.user_id, DESK_A, False, 10)) == 2
