from fastapi import APIRouter, Depends

from DeskSystemPROJECT.Domain.desk_service import DeskService
from DeskSystemPROJECT.Domain.models import User
from DeskSystemPROJECT.UI.deps import current_user, desk_service, require_manager
from DeskSystemPROJECT.UI.schemas.desks import DeskOut, LayoutRequest, ReadingOut

router = APIRouter()


@router.get("/desks", response_model=list[DeskOut])
def list_desks(
    user: User = Depends(current_user), desks: DeskService = Depends(desk_service)
) -> list[DeskOut]:
    return [DeskOut.of(desk) for desk in desks.list_desks(user)]


@router.get("/desks/{desk_id}", response_model=DeskOut)
def get_desk(
    desk_id: str, user: User = Depends(current_user), desks: DeskService = Depends(desk_service)
) -> DeskOut:
    return DeskOut.of(desks.get_desk(user, desk_id))


@router.patch("/desks/{desk_id}", response_model=DeskOut)
def update_layout(
    desk_id: str,
    body: LayoutRequest,
    manager: User = Depends(require_manager),
    desks: DeskService = Depends(desk_service),
) -> DeskOut:
    sent = body.model_dump(exclude_unset=True)
    desk = desks.update_layout(
        manager,
        desk_id,
        zone=sent.get("zone"),
        pos_x=sent.get("pos_x"),
        pos_y=sent.get("pos_y"),
        # Sending pos_x or pos_y (even as null) changes the position; omitting both keeps it.
        change_position="pos_x" in sent or "pos_y" in sent,
    )
    return DeskOut.of(desk)


@router.get("/desks/{desk_id}/history", response_model=list[ReadingOut])
def history(
    desk_id: str,
    hours: int = 24,
    limit: int = 500,
    user: User = Depends(current_user),
    desks: DeskService = Depends(desk_service),
) -> list[ReadingOut]:
    return [ReadingOut.of(r) for r in desks.history(user, desk_id, hours, limit)]
