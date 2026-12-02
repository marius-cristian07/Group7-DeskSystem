from fastapi import APIRouter, Depends, Query, Request

from DeskSystemPROJECT.Domain.models import User
from DeskSystemPROJECT.Domain.movement_service import MovementService
from DeskSystemPROJECT.UI.deps import current_user
from DeskSystemPROJECT.UI.schemas.movements import BatchOut, MoveRequest

router = APIRouter()


def movement_service(request: Request) -> MovementService:
    return request.app.state.movement_service


@router.post("/desks/{desk_id}/move", response_model=BatchOut, status_code=202)
def move(
    desk_id: str,
    body: MoveRequest,
    user: User = Depends(current_user),
    movements: MovementService = Depends(movement_service),
) -> BatchOut:
    # 202: the request is stored; the movement engine sends it on its next tick.
    return BatchOut.of(movements.create_manual(user, desk_id, body.target_height_mm))


@router.get("/movements", response_model=list[BatchOut])
def list_movements(
    active: bool = Query(False),
    user: User = Depends(current_user),
    movements: MovementService = Depends(movement_service),
) -> list[BatchOut]:
    return [BatchOut.of(batch) for batch in movements.list_batches(user, active)]


@router.get("/movements/{batch_id}", response_model=BatchOut)
def get_movement(
    batch_id: int,
    user: User = Depends(current_user),
    movements: MovementService = Depends(movement_service),
) -> BatchOut:
    return BatchOut.of(movements.get_batch(user, batch_id))
