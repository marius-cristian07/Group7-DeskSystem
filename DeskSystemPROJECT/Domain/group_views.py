"""Immutable public views and database projections for live and historical operations."""
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional, Tuple

from .group_states import (
    REVIEW_STATES, REVIEW_NOT_REQUIRED, REVIEW_NEEDED, REVIEW_RESOLVED, WARNING_STATES,
    PENDING_WARNING, COUNTDOWN, DISPATCHING, MONITORING, COMPLETED, PARTIAL_FAILURE, FAILED,
    CANCELLED, INTERRUPTED,
)


@dataclass(frozen=True)
class CommandView:
    status: str
    accepted_mm: Optional[int]
    command_id: Optional[int]


@dataclass(frozen=True)
class DeskView:
    desk_id: str
    result: str
    detail: str
    move: Optional[CommandView]
    last_position_mm: Optional[int]
    last_status: Optional[str]
    last_observed_at: Optional[datetime]
    fault_codes: tuple = ()
    last_speed_mms: Optional[int] = None
    at_target: Optional[bool] = None
    dispatch_intent_at: Optional[datetime] = None


@dataclass(frozen=True)
class AckView:
    channel: str
    acknowledged_at: datetime
    last_confirmed_at: datetime


@dataclass(frozen=True)
class OperationView:
    operation_id: str
    reason: str
    state: str
    message: str
    desk_ids: Tuple[str, ...]
    target_position_mm: int
    created_at: datetime
    countdown_seconds: Optional[float]
    acknowledgement_deadline: Optional[datetime]
    warning_deadline: Optional[datetime]    # when the countdown ends; None until it starts
    seconds_remaining: Optional[float]      # only while counting down
    dispatched_at: Optional[datetime]
    finished_at: Optional[datetime]
    required_channels: Tuple[str, ...]
    acknowledgements: Tuple[AckView, ...]
    blocked_code: Optional[str]
    blocked_message: Optional[str]
    cancellable: bool
    desks: Tuple[DeskView, ...]
    review_state: str = REVIEW_NOT_REQUIRED


def operation_row(operation):
    def wall(moment):
        if moment is None:
            return None
        return wall_time(operation, moment)

    return {
        "operation_id": operation.operation_id,
        "reason": operation.reason,
        "target_position_mm": operation.target_mm,
        "state": operation.state,
        "required_channels": list(operation.required_channels),
        "created_at": wall(operation.created),
        "dispatched_at": wall(operation.dispatched),
        "finished_at": wall(operation.finished),
        "blocked_code": operation.block_code,
        "blocked_message": operation.block_message,
        "review_state": review_state(operation),
    }

def desk_row(operation, desk):
    move = desk.move

    return {
        "desk_id": desk.desk_id,
        "result": desk.result,
        "detail": desk.detail,
        "command_id": move.command_id if move else None,
        "command_status": move.status if move else None,
        "accepted_position_mm": move.accepted_mm if move else None,
        "last_position_mm": desk.last_position_mm,
        "last_speed_mms": desk.last_speed_mms,
        "last_status": desk.last_status,
        "last_observed_at": (
            None
            if desk.last_observed is None
            else wall_time(operation, desk.last_observed)
        ),
        "fault_codes": list(desk.fault_codes),
        "at_target": desk.at_target,
    }

def wall_time(operation, moment):
    return datetime.fromtimestamp(operation.wall_origin + (moment - operation.created), tz=timezone.utc)

def message(operation):
    state = operation.state
    if state == PENDING_WARNING:
        waiting = [c for c in operation.required_channels if c not in operation.acks]
        return (f"Warning published. Waiting for acknowledgement from: {', '.join(waiting)}. "
                "No desk will move until the countdown has finished.")
    if state == COUNTDOWN:
        return "Warning acknowledged. The desks will move when the countdown ends unless this is cancelled."
    if state == DISPATCHING:
        return "Sending movement commands. Cancelling is no longer possible."
    if state == MONITORING:
        return "Commands sent. Waiting for fresh readings to confirm that each desk reached the target."
    if state == COMPLETED:
        return "Every desk was confirmed at the target by a fresh reading."
    if state == PARTIAL_FAILURE:
        return ("Some desks do not have a confirmed successful result. See each desk's result. "
                "Uncertain commands were not retried.")
    if state == FAILED:
        return "No desk has a confirmed successful result. See each desk's result. Uncertain commands were not retried."
    if state == CANCELLED:
        return "Cancelled before dispatch. No movement command was sent."
    if state == INTERRUPTED:
        return operation.block_message or (
            "The operation was interrupted and needs review. "
            "No command was retried."
        )
    return operation.block_message or "Stopped before dispatch. No movement command was sent."

def live_view(operation, now, countdown_s):
    remaining = None
    if operation.state == COUNTDOWN:
        remaining = max(0.0, operation.warning_deadline - now)
    wall = lambda moment: None if moment is None else wall_time(operation, moment)  # noqa: E731
    return OperationView(
        operation_id=operation.operation_id,
        reason=operation.reason,
        state=operation.state,
        message=message(operation) + (" Latest evidence is awaiting a storage retry." if operation.persistence_degraded else ""),
        desk_ids=operation.desk_ids,
        target_position_mm=operation.target_mm,
        created_at=wall(operation.created),
        countdown_seconds=countdown_s,
        acknowledgement_deadline=wall(operation.ack_deadline),
        warning_deadline=wall(operation.warning_deadline),
        seconds_remaining=remaining,
        dispatched_at=wall(operation.dispatched),
        finished_at=wall(operation.finished),
        required_channels=operation.required_channels,
        acknowledgements=tuple(
            AckView(channel, wall(times[0]), wall(times[1])) for channel, times in operation.acks.items()
        ),
        blocked_code=operation.block_code,
        blocked_message=operation.block_message,
        cancellable=operation.state in WARNING_STATES,
        desks=tuple(
            DeskView(
                desk.desk_id, desk.result, desk.detail,
                CommandView(desk.move.status, desk.move.accepted_mm, desk.move.command_id) if desk.move else None,
                desk.last_position_mm, desk.last_status,
                wall(desk.last_observed),
                desk.fault_codes, desk.last_speed_mms,
                desk.at_target,
                wall(desk.dispatch_intent),
            )
            for desk in operation.desks.values()
        ),
        review_state=review_state(operation),
    )

def review_state(operation):
    if operation.state not in REVIEW_STATES:
        return REVIEW_NOT_REQUIRED
    return REVIEW_RESOLVED if operation.review_resolved else REVIEW_NEEDED

def historical_view(row, desk_rows):
    """Convert saved database rows into a historical operation."""

    desks = []

    for desk in desk_rows:
        move = None

        if desk["command_status"] is not None:
            move = CommandView(
                desk["command_status"],
                accepted_mm=desk["accepted_position_mm"],
                command_id=desk["command_id"],
            )

        desks.append(
            DeskView(
                desk_id=desk["desk_id"],
                result=desk["result"],
                detail=desk["detail"],
                move=move,
                last_position_mm=desk["last_position_mm"],
                last_status=desk["last_status"],
                last_observed_at=desk["last_observed_at"],
                fault_codes=tuple(desk["fault_codes"] or ()),
                last_speed_mms=desk["last_speed_mms"],
                at_target=desk["at_target"],
                dispatch_intent_at=desk["dispatch_intent_at"],
            )
        )

    return OperationView(
        operation_id=row["operation_id"],
        reason=row["reason"],
        state=row["state"],
        message=(
            row["blocked_message"]
            or f"Saved group operation: {row['state']}."
        ),
        desk_ids=tuple(desk.desk_id for desk in desks),
        target_position_mm=row["target_position_mm"],
        created_at=row["created_at"],
        countdown_seconds=None,
        acknowledgement_deadline=None,
        warning_deadline=None,
        seconds_remaining=None,
        dispatched_at=row["dispatched_at"],
        finished_at=row["finished_at"],
        required_channels=tuple(row["required_channels"]),
        acknowledgements=(),
        blocked_code=row["blocked_code"],
        blocked_message=row["blocked_message"],
        cancellable=False,
        desks=tuple(desks),
        review_state=row["review_state"],
    )