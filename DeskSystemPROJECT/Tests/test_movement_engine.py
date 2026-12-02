from dataclasses import replace
from datetime import UTC, datetime

import pytest

from DeskSystemPROJECT.Domain.errors import (
    DeskNotFound,
    GatewayOutcomeUnknown,
    GatewayRejected,
    GatewayUnavailable,
)
from DeskSystemPROJECT.Domain.models import (
    BatchKind,
    BatchState,
    CommandState,
    Connectivity,
    Desk,
    DeskCommand,
    Posture,
    Role,
)
from DeskSystemPROJECT.Domain.movement_engine import EngineSettings, MovementEngine, batch_result
from DeskSystemPROJECT.Domain.movement_service import MovementService
from DeskSystemPROJECT.Tests.fakes import DESK_A, DESK_B, make_snapshot

TARGET = 1100


@pytest.fixture
def ada(uow_factory):
    return uow_factory.user_repository.add("Ada", "ada@example.com", "x", Role.USER)


@pytest.fixture
def repo(uow_factory, clock, gateway, ada):
    repo = uow_factory.repository
    for desk_id in (DESK_A, DESK_B):
        repo.desks[desk_id] = Desk(
            desk_id=desk_id, name=desk_id, manufacturer="Desk-O-Matic Co.", connectivity=Connectivity.ONLINE,
            posture=Posture.SITTING, height_mm=720, speed_mms=0, status="Normal", last_seen_at=clock.now(),
        )
        gateway.put(make_snapshot(desk_id, height_mm=720))
    uow_factory.claim_repository.add(ada.user_id, DESK_A, clock.now())
    return repo


@pytest.fixture
def engine(gateway, uow_factory, clock, repo):
    return MovementEngine(gateway, uow_factory, clock, EngineSettings(stale_after_seconds=5, command_timeout_seconds=45))


@pytest.fixture
def batch_id(uow_factory, clock, ada, repo):
    return MovementService(uow_factory, clock, stale_after_s=5).create_manual(ada, DESK_A, TARGET).batch_id


def batch(uow_factory, batch_id):
    return uow_factory.movement_repository.get_batch(batch_id)


def command(uow_factory, batch_id):
    [only] = batch(uow_factory, batch_id).commands
    return only


def observe(repo, clock, desk_id=DESK_A, **reading):
    """What the monitor stores after a read at the current fake time."""
    repo.desks[desk_id] = replace(repo.desks[desk_id], last_seen_at=clock.now(), **reading)


@pytest.fixture(autouse=True)
def never_inside_a_transaction(gateway):
    yield
    assert gateway.calls_in_transaction == 0, "the engine called the simulator inside a transaction"


def test_completed(engine, gateway, uow_factory, repo, clock, batch_id):
    engine.tick()
    sent = command(uow_factory, batch_id)
    assert gateway.set_target_calls == [(DESK_A, TARGET)]
    assert (sent.state, sent.accepted_height_mm, sent.sent_at) == (CommandState.EXECUTING, TARGET, clock.now())
    assert batch(uow_factory, batch_id).state == BatchState.EXECUTING
    assert batch(uow_factory, batch_id).dispatched_at == clock.now()

    clock.advance(2)
    observe(repo, clock, height_mm=800, speed_mms=32)
    engine.tick()
    assert command(uow_factory, batch_id).state == CommandState.EXECUTING

    clock.advance(10)
    observe(repo, clock, height_mm=1098, speed_mms=0)
    engine.tick()
    done = batch(uow_factory, batch_id)
    assert (done.state, done.state_reason, done.finished_at) == (BatchState.COMPLETED, None, clock.now())
    assert (done.commands[0].state, done.commands[0].finished_at) == (CommandState.COMPLETED, clock.now())
    assert gateway.set_target_calls == [(DESK_A, TARGET)]


def test_intent_is_committed_before_the_command_is_sent(engine, gateway, uow_factory, batch_id):
    seen = []

    def at_send(desk_id, height):
        seen.append((uow_factory.active, command(uow_factory, batch_id).state, command(uow_factory, batch_id).sent_at))

    gateway.on_set_target = at_send
    engine.tick()
    [(transaction_open, state, sent_at)] = seen
    assert transaction_open is False
    assert state == CommandState.EXECUTING and sent_at is not None


def test_reading_from_before_sending_does_not_complete(engine, uow_factory, repo, clock, batch_id):
    engine.tick()
    # The stored row is older than sent_at, even though it shows the target height.
    repo.desks[DESK_A] = replace(repo.desks[DESK_A], height_mm=TARGET, speed_mms=0)
    clock.advance(1)
    engine.tick()
    assert command(uow_factory, batch_id).state == CommandState.EXECUTING


def test_stopped_short(engine, uow_factory, repo, clock, batch_id):
    engine.tick()
    clock.advance(3)
    observe(repo, clock, height_mm=720, speed_mms=0)
    engine.tick()
    # Within 5 s a zero speed may just be a motor that has not started yet.
    assert command(uow_factory, batch_id).state == CommandState.EXECUTING
    clock.advance(3)
    observe(repo, clock, height_mm=900, speed_mms=0)
    engine.tick()
    stopped = batch(uow_factory, batch_id)
    assert (stopped.commands[0].state, stopped.commands[0].state_reason) == (CommandState.FAILED, "stopped_short")
    assert (stopped.state, stopped.state_reason) == (BatchState.FAILED, "stopped_short")


def test_fault_during_movement_stops_the_desk_exactly_once(engine, gateway, uow_factory, repo, clock, batch_id):
    engine.tick()
    clock.advance(4)
    observe(repo, clock, height_mm=860, speed_mms=0, status="Collision", is_anti_collision=True)
    engine.tick()
    for _ in range(5):
        clock.advance(1)
        observe(repo, clock, height_mm=850, speed_mms=0, status="Collision", is_anti_collision=True)
        engine.tick()
    assert gateway.stop_calls == [DESK_A]
    assert gateway.set_target_calls == [(DESK_A, TARGET)]
    failed = batch(uow_factory, batch_id)
    assert (failed.commands[0].state, failed.commands[0].state_reason) == (CommandState.FAILED, "desk_fault")
    assert (failed.state, failed.state_reason) == (BatchState.FAILED, "desk_fault")


def test_failed_stop_is_not_retried(engine, gateway, uow_factory, repo, clock, batch_id):
    gateway.stop_errors[DESK_A] = GatewayUnavailable()
    engine.tick()
    clock.advance(2)
    observe(repo, clock, height_mm=780, speed_mms=32, is_position_lost=True)
    engine.tick()
    for _ in range(50):
        clock.advance(1)
        observe(repo, clock, height_mm=780, speed_mms=0, is_position_lost=True)
        engine.tick()
    assert gateway.stop_calls == [DESK_A]
    failed = command(uow_factory, batch_id)
    assert (failed.state, failed.state_reason) == (CommandState.FAILED, "desk_fault")
    assert gateway.set_target_calls == [(DESK_A, TARGET)]


def test_rejected(engine, gateway, uow_factory, batch_id):
    gateway.set_target_answers[DESK_A] = GatewayRejected()
    engine.tick()
    engine.tick()
    rejected = batch(uow_factory, batch_id)
    assert (rejected.commands[0].state, rejected.commands[0].state_reason) == (CommandState.FAILED, "rejected")
    assert (rejected.state, rejected.state_reason) == (BatchState.FAILED, "rejected")
    assert len(gateway.set_target_calls) == 1


def test_clamped_acceptance_is_rejected_and_the_desk_is_stopped_once(engine, gateway, uow_factory, repo, clock, batch_id):
    gateway.set_target_answers[DESK_A] = 1050
    at_stop = []
    real_stop = gateway.stop_desk

    def watched_stop(desk_id):
        at_stop.append((uow_factory.active, command(uow_factory, batch_id).state))
        return real_stop(desk_id)

    gateway.stop_desk = watched_stop
    engine.tick()
    for _ in range(5):
        clock.advance(1)
        observe(repo, clock, height_mm=900, speed_mms=32)
        engine.tick()

    clamped = command(uow_factory, batch_id)
    assert (clamped.state, clamped.state_reason, clamped.accepted_height_mm) == (CommandState.FAILED, "rejected", 1050)
    assert (batch(uow_factory, batch_id).state, batch(uow_factory, batch_id).state_reason) == (
        BatchState.FAILED, "rejected"
    )
    assert gateway.stop_calls == [DESK_A]
    # The failure was committed before the stop, and the stop ran outside any transaction.
    assert at_stop == [(False, CommandState.FAILED)]
    assert gateway.set_target_calls == [(DESK_A, TARGET)]


def test_failed_stop_after_clamping_is_not_retried(engine, gateway, uow_factory, repo, clock, batch_id):
    gateway.set_target_answers[DESK_A] = 1050
    # Raised after the fake has counted the call, so the transaction guard still sees it.
    gateway.stop_errors[DESK_A] = GatewayOutcomeUnknown()
    engine.tick()
    for _ in range(50):
        clock.advance(1)
        observe(repo, clock, height_mm=1000, speed_mms=32)
        engine.tick()

    assert gateway.stop_calls == [DESK_A]
    clamped = command(uow_factory, batch_id)
    assert (clamped.state, clamped.state_reason) == (CommandState.FAILED, "rejected")
    assert batch(uow_factory, batch_id).state == BatchState.FAILED
    assert gateway.set_target_calls == [(DESK_A, TARGET)]


def test_accepted_height_equal_to_the_request_is_not_stopped(engine, gateway, uow_factory, repo, clock, batch_id):
    engine.tick()
    clock.advance(15)
    observe(repo, clock, height_mm=TARGET, speed_mms=0)
    engine.tick()
    assert batch(uow_factory, batch_id).state == BatchState.COMPLETED
    assert gateway.stop_calls == []


def test_not_sent_is_failed_and_never_retried(engine, gateway, uow_factory, clock, batch_id):
    gateway.set_target_answers[DESK_A] = GatewayUnavailable()
    for _ in range(3):
        engine.tick()
        clock.advance(1)
    assert (command(uow_factory, batch_id).state, command(uow_factory, batch_id).state_reason) == (
        CommandState.FAILED, "not_sent"
    )
    assert len(gateway.set_target_calls) == 1


def test_unknown_outcome_later_confirmed(engine, gateway, uow_factory, repo, clock, batch_id):
    gateway.set_target_answers[DESK_A] = GatewayOutcomeUnknown()
    engine.tick()
    pending = command(uow_factory, batch_id)
    assert (pending.state, pending.state_reason, pending.accepted_height_mm) == (
        CommandState.EXECUTING, "outcome_unknown", None
    )
    # Desk still busy: no second command can be created while the outcome is open.
    assert uow_factory.movement_repository.active_command_for_desk(DESK_A) is not None
    clock.advance(20)
    observe(repo, clock, height_mm=TARGET + 3, speed_mms=0)
    engine.tick()
    assert command(uow_factory, batch_id).state == CommandState.COMPLETED
    assert batch(uow_factory, batch_id).state == BatchState.COMPLETED
    assert len(gateway.set_target_calls) == 1


def test_unknown_outcome_never_confirmed_is_unverified_and_sent_once(engine, gateway, uow_factory, repo, clock, batch_id):
    gateway.set_target_answers[DESK_A] = GatewayOutcomeUnknown()
    engine.tick()
    for _ in range(50):
        clock.advance(1)
        # The desk never moved: speed 0 away from the target is not "stopped short" for an
        # unknown send, it is simply unconfirmed.
        observe(repo, clock, height_mm=720, speed_mms=0)
        engine.tick()
    unverified = batch(uow_factory, batch_id)
    assert (unverified.commands[0].state, unverified.commands[0].state_reason) == (
        CommandState.UNVERIFIED, "outcome_unknown"
    )
    assert unverified.state == BatchState.UNVERIFIED
    assert gateway.set_target_calls == [(DESK_A, TARGET)]


def test_accepted_command_without_confirmation_times_out(engine, uow_factory, repo, clock, batch_id):
    engine.tick()
    clock.advance(44)
    observe(repo, clock, height_mm=1000, speed_mms=32)
    engine.tick()
    assert command(uow_factory, batch_id).state == CommandState.EXECUTING
    clock.advance(1)
    engine.tick()
    assert (command(uow_factory, batch_id).state, command(uow_factory, batch_id).state_reason) == (
        CommandState.UNVERIFIED, "timeout"
    )


def test_precheck_blocks_a_desk_that_became_faulty(engine, gateway, uow_factory, batch_id):
    gateway.put(make_snapshot(DESK_A, height_mm=720, status="Collision", is_anti_collision=True))
    engine.tick()
    blocked = batch(uow_factory, batch_id)
    assert (blocked.commands[0].state, blocked.commands[0].state_reason) == (CommandState.BLOCKED, "desk_faulty")
    assert (blocked.state, blocked.state_reason) == (BatchState.BLOCKED, "desk_faulty")
    assert blocked.commands[0].sent_at is None
    assert gateway.set_target_calls == []


@pytest.mark.parametrize("error", [DeskNotFound(), GatewayUnavailable(), RuntimeError("boom")])
def test_precheck_blocks_an_unreachable_desk(engine, gateway, uow_factory, batch_id, error):
    gateway.read_errors[DESK_A] = error
    engine.tick()
    assert command(uow_factory, batch_id).state_reason == "desk_unreachable"
    assert batch(uow_factory, batch_id).state == BatchState.BLOCKED
    assert gateway.set_target_calls == []


def test_precheck_blocks_a_slow_read(engine, gateway, uow_factory, clock, batch_id):
    real_get = gateway.get_desk

    def slow_get(desk_id):
        clock.advance(6)
        return real_get(desk_id)

    gateway.get_desk = slow_get
    engine.tick()
    assert command(uow_factory, batch_id).state_reason == "stale_reading"
    assert gateway.set_target_calls == []


def test_precheck_blocks_a_target_outside_changed_limits(engine, gateway, uow_factory, repo, batch_id):
    repo.desks[DESK_A] = replace(repo.desks[DESK_A], max_height_mm=1000)
    engine.tick()
    assert command(uow_factory, batch_id).state_reason == "height_out_of_range"
    assert gateway.set_target_calls == []


def test_precheck_blocks_a_manual_move_after_the_claim_was_released(engine, gateway, uow_factory, clock, batch_id):
    uow_factory.claim_repository.release(1, clock.now(), "released")
    engine.tick()
    assert command(uow_factory, batch_id).state_reason == "not_claimed"
    assert gateway.set_target_calls == []


def test_restart_settles_everything_in_flight_and_sends_nothing(engine, gateway, uow_factory, repo, clock, ada, batch_id):
    movements = uow_factory.movement_repository
    # Batch 1 is sent and travelling; batch 2 (desk B) was stored but never dispatched;
    # batch 3 is waiting for a warning (stage 06 states must also be settled).
    engine.tick()
    uow_factory.claim_repository.release(1, clock.now(), "released")
    uow_factory.claim_repository.add(ada.user_id, DESK_B, clock.now())
    second = MovementService(uow_factory, clock, 5).create_manual(ada, DESK_B, 900).batch_id
    third = movements.create_batch(BatchKind.GROUP, "A", None, True, BatchState.COUNTDOWN, clock.now(), [])
    clock.advance(3)

    restarted = MovementEngine(gateway, uow_factory, clock, EngineSettings(5, 45))
    restarted.recover_after_restart()

    first = movements.get_batch(batch_id)
    assert (first.commands[0].state, first.commands[0].state_reason) == (CommandState.UNVERIFIED, "backend_restart")
    assert (first.state, first.state_reason) == (BatchState.UNVERIFIED, "backend_restart")
    never_sent = movements.get_batch(second)
    assert (never_sent.commands[0].state, never_sent.commands[0].state_reason) == (CommandState.BLOCKED, "backend_restart")
    assert never_sent.state == BatchState.BLOCKED
    assert (movements.get_batch(third.batch_id).state, movements.get_batch(third.batch_id).state_reason) == (
        BatchState.CANCELLED, "backend_restart"
    )

    for _ in range(5):
        clock.advance(1)
        observe(repo, clock, height_mm=TARGET, speed_mms=0)
        restarted.tick()
    assert gateway.set_target_calls == [(DESK_A, TARGET)]
    assert gateway.stop_calls == []
    assert movements.get_batch(batch_id).state == BatchState.UNVERIFIED


def test_restart_during_dispatch_marks_pending_blocked(engine, gateway, uow_factory, batch_id):
    # No tick ran: the batch is dispatching with its command still pending.
    engine.recover_after_restart()
    assert command(uow_factory, batch_id).state == CommandState.BLOCKED
    assert batch(uow_factory, batch_id).state == BatchState.BLOCKED
    engine.tick()
    assert gateway.set_target_calls == []


def test_batch_result_rules():
    def cmds(*pairs):
        sent = datetime(2026, 12, 4, tzinfo=UTC)
        return [
            DeskCommand(i, 1, f"d{i}", 1000, state, sent_at=sent if was_sent else None)
            for i, (state, was_sent) in enumerate(pairs)
        ]

    C, F, U, X, B = (CommandState.COMPLETED, CommandState.FAILED, CommandState.UNVERIFIED,
                     CommandState.CANCELLED, CommandState.BLOCKED)
    assert batch_result(cmds((C, True), (C, True))) == BatchState.COMPLETED
    assert batch_result(cmds((X, False), (X, False))) == BatchState.CANCELLED
    assert batch_result(cmds((B, False), (X, False))) == BatchState.BLOCKED
    assert batch_result(cmds((C, True), (F, True))) == BatchState.PARTIAL
    assert batch_result(cmds((C, True), (B, False))) == BatchState.PARTIAL
    assert batch_result(cmds((U, True), (F, True))) == BatchState.UNVERIFIED
    assert batch_result(cmds((F, True), (B, False))) == BatchState.FAILED
