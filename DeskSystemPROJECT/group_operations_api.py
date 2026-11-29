"""
Edited by : Edris Fiazi
Edited on : 19.11.2026
Purpose   : KAN-30 Reserve Pico acknowledgements for the USB connection.
"""

# HTTP routes for group movements (S5-1). All rules live in Domain/group_operations.py;
# this file only turns requests into service calls and the service's errors into HTTP codes.
# See docs/group-operations.md for the workflow and the warning-acknowledgement contract.

from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from .Domain.group_operations import GroupOperationError, GroupOperationService, OperationView

router = APIRouter(prefix="/api/group-operations", tags=["group operations"])

# Which HTTP status each kind of refusal gets. Messages already say whether anything was sent.
_STATUS = {
    "invalid_input": 422,
    "not_found": 404,
    "desk_not_found": 404,
    "conflict": 409,
    "desks_not_ready": 409,
    "not_active": 409,
    "too_late": 409,
    "finished": 409,
    "simulator_unavailable": 502,
    "unavailable": 503,
}


class GroupOperationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    desk_ids: List[str] = Field(description="Desks to move. At least one, no repeats.")
    # Strict, like the single-desk endpoint: 900.5 or "900" are rejected, not rounded.
    target_position_mm: StrictInt


class AcknowledgementRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel: str = Field(description="HTTP warning channel, for example dashboard. The Pico confirms over USB.")


class AcknowledgementResponse(BaseModel):
    channel: str
    acknowledged_at: datetime
    last_confirmed_at: datetime


class DeskResultResponse(BaseModel):
    desk_id: str
    result: str
    detail: str
    # What the movement workflow recorded for the command, once one was attempted.
    command_status: Optional[str] = None   # accepted, failed or unknown
    command_id: Optional[int] = None
    accepted_position_mm: Optional[int] = None
    last_position_mm: Optional[int] = None
    last_status: Optional[str] = None
    last_observed_at: Optional[datetime] = None
    fault_codes: List[str] = Field(default_factory=list)
    last_speed_mms: Optional[int] = None
    at_target: Optional[bool] = None
    dispatch_intent_at: Optional[datetime] = None


class GroupOperationResponse(BaseModel):
    operation_id: str
    reason: str
    state: str
    message: str
    desk_ids: List[str]
    target_position_mm: int
    created_at: datetime
    countdown_seconds: Optional[float]
    acknowledgement_deadline: Optional[datetime]
    warning_deadline: Optional[datetime]
    seconds_remaining: Optional[float]
    dispatched_at: Optional[datetime]
    finished_at: Optional[datetime]
    required_channels: List[str]
    acknowledgements: List[AcknowledgementResponse]
    blocked_code: Optional[str]
    blocked_message: Optional[str]
    cancellable: bool
    desks: List[DeskResultResponse]
    review_state: str = "not_required"

    @classmethod
    def from_view(cls, view: OperationView):
        desks = []

        for desk in view.desks:
            move = desk.move

            desks.append(DeskResultResponse(
                desk_id=desk.desk_id,
                result=desk.result,
                detail=desk.detail,
                command_status=move.status if move else None,
                command_id=move.command_id if move else None,
                accepted_position_mm=move.accepted_mm if move else None,
                last_position_mm=desk.last_position_mm,
                last_status=desk.last_status,
                last_observed_at=desk.last_observed_at,
                fault_codes=list(desk.fault_codes),
                last_speed_mms=desk.last_speed_mms,
                at_target=desk.at_target,
                dispatch_intent_at=desk.dispatch_intent_at,
            ))

        return cls(
            operation_id=view.operation_id,
            reason=view.reason,
            state=view.state,
            message=view.message,
            desk_ids=list(view.desk_ids),
            target_position_mm=view.target_position_mm,
            created_at=view.created_at,
            countdown_seconds=view.countdown_seconds,
            acknowledgement_deadline=view.acknowledgement_deadline,
            warning_deadline=view.warning_deadline,
            seconds_remaining=view.seconds_remaining,
            dispatched_at=view.dispatched_at,
            finished_at=view.finished_at,
            required_channels=list(view.required_channels),
            acknowledgements=[
                AcknowledgementResponse(**vars(ack))
                for ack in view.acknowledgements
            ],
            blocked_code=view.blocked_code,
            blocked_message=view.blocked_message,
            cancellable=view.cancellable,
            desks=desks,
            review_state=view.review_state,

        )
class ActiveWarningsResponse(BaseModel):
    """What the Pico and the dashboard poll to know whether a warning must be shown."""

    warning_active: bool
    operations: List[GroupOperationResponse]
class OperationHistoryResponse(BaseModel):
    """One page of saved operations, newest first."""

    operations: List[GroupOperationResponse]
    limit: int
    offset: int
    next_offset: Optional[int]

def get_group_service(request: Request) -> GroupOperationService:
    """The service created at startup; tests replace this dependency."""
    return request.app.state.group_service


def _call(function, *args):
    try:
        return function(*args)
    except GroupOperationError as error:
        raise HTTPException(status_code=_STATUS.get(error.reason, 400), detail=str(error)) from None


@router.get("", response_model=List[GroupOperationResponse])
def list_group_operations(service: GroupOperationService = Depends(get_group_service)):
    return [GroupOperationResponse.from_view(op) for op in service.dashboard_operations()]


@router.post("", response_model=GroupOperationResponse, status_code=201)
def create_group_operation(
    request: GroupOperationRequest,
    service: GroupOperationService = Depends(get_group_service),
):
    """Publish the warning for a group movement. No desk moves until the countdown ends."""
    return GroupOperationResponse.from_view(_call(service.create, request.desk_ids, request.target_position_mm))


# Declared before /{operation_id} so "active-warning" is not read as an operation ID.
@router.get("/settings")
def group_settings(service: GroupOperationService = Depends(get_group_service)):
    return {"movement_ready": service.movement_ready, "max_desks": service.settings.max_desks}


@router.get("/active-warning", response_model=ActiveWarningsResponse)
def get_active_warning(service: GroupOperationService = Depends(get_group_service)):
    operations = [GroupOperationResponse.from_view(view) for view in service.active_warnings()]
    return ActiveWarningsResponse(warning_active=bool(operations), operations=operations)

@router.get("/history", response_model=OperationHistoryResponse)
def get_group_operation_history(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100_000),
    service: GroupOperationService = Depends(get_group_service),
):
    """Return saved operations, including those from before a restart."""

    views = _call(service.history, limit + 1, offset)

    return OperationHistoryResponse(
        operations=[
            GroupOperationResponse.from_view(view)
            for view in views[:limit]
        ],
        limit=limit,
        offset=offset,
        next_offset=offset + limit if len(views) > limit else None,
    )
@router.get("/{operation_id}", response_model=GroupOperationResponse)
def get_group_operation(operation_id: str, service: GroupOperationService = Depends(get_group_service)):
    return GroupOperationResponse.from_view(_call(service.get, operation_id))


@router.post("/{operation_id}/acknowledge", response_model=GroupOperationResponse)
def acknowledge_group_warning(
    operation_id: str,
    request: AcknowledgementRequest,
    service: GroupOperationService = Depends(get_group_service),
):
    """A warning channel confirms its warning is showing. Repeat it while the warning lasts."""
    if request.channel == "pico":
        raise HTTPException(409, "The Pico acknowledges through the connected warning board.")
    return GroupOperationResponse.from_view(_call(service.acknowledge, operation_id, request.channel))


@router.post("/{operation_id}/cancel", response_model=GroupOperationResponse)
def cancel_group_operation(operation_id: str, service: GroupOperationService = Depends(get_group_service)):
    """Cancel before dispatch. After commands were sent this is refused (it is not an emergency stop)."""
    return GroupOperationResponse.from_view(_call(service.cancel, operation_id))
