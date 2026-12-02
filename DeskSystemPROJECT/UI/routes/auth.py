from fastapi import APIRouter, Depends, Request, Response

from DeskSystemPROJECT.Domain.auth_service import AuthService
from DeskSystemPROJECT.Domain.models import User
from DeskSystemPROJECT.UI.deps import SESSION_COOKIE, auth_service, current_user
from DeskSystemPROJECT.UI.schemas.auth import LoginRequest, UserOut

router = APIRouter()


@router.post("/auth/login", response_model=UserOut)
def login(
    body: LoginRequest, request: Request, response: Response, auth: AuthService = Depends(auth_service)
) -> UserOut:
    token, user = auth.login(body.email, body.password)
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(request.app.state.session_seconds),
        path="/",
        httponly=True,
        samesite="lax",
    )
    return UserOut.of(user)


@router.post("/auth/logout", status_code=204)
def logout(
    request: Request,
    _: User = Depends(current_user),
    auth: AuthService = Depends(auth_service),
) -> Response:
    auth.logout(request.cookies.get(SESSION_COOKIE))
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="lax")
    return response
