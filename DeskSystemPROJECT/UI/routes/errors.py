from fastapi import APIRouter, Depends, Query

from DeskSystemPROJECT.Domain.desk_service import DeskService
from DeskSystemPROJECT.Domain.models import User
from DeskSystemPROJECT.UI.deps import current_user, desk_service, require_manager
from DeskSystemPROJECT.UI.schemas.desks import DeskErrorOut

router = APIRouter()


@router.get("/errors", response_model=list[DeskErrorOut])
def list_errors(
    open_only: bool = Query(True, alias="open"),
    user: User = Depends(current_user),
    desks: DeskService = Depends(desk_service),
) -> list[DeskErrorOut]:
    return [DeskErrorOut.of(e) for e in desks.list_errors(user, open_only)]


@router.post("/errors/{error_id}/acknowledge", response_model=DeskErrorOut)
def acknowledge(
    error_id: int,
    manager: User = Depends(require_manager),
    desks: DeskService = Depends(desk_service),
) -> DeskErrorOut:
    return DeskErrorOut.of(desks.acknowledge_error(manager, error_id))
