from fastapi import APIRouter, Depends, Request, Response

from DeskSystemPROJECT.Domain.claim_service import ClaimService
from DeskSystemPROJECT.Domain.models import User
from DeskSystemPROJECT.UI.deps import current_user
from DeskSystemPROJECT.UI.schemas.desks import DeskOut

router = APIRouter()


def claim_service(request: Request) -> ClaimService:
    return request.app.state.claim_service


@router.post("/desks/{desk_id}/claim", response_model=DeskOut, status_code=201)
def claim(
    desk_id: str, user: User = Depends(current_user), claims: ClaimService = Depends(claim_service)
) -> DeskOut:
    return DeskOut.of(claims.claim(user, desk_id))


@router.delete("/desks/{desk_id}/claim", status_code=204)
def release(
    desk_id: str, user: User = Depends(current_user), claims: ClaimService = Depends(claim_service)
) -> Response:
    claims.release(user, desk_id)
    return Response(status_code=204)
