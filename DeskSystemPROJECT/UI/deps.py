from fastapi import Depends, Request

from DeskSystemPROJECT.Domain.auth_service import AuthService
from DeskSystemPROJECT.Domain.desk_service import DeskService
from DeskSystemPROJECT.Domain.errors import Forbidden
from DeskSystemPROJECT.Domain.models import Role, User

SESSION_COOKIE = "desk_session"


def auth_service(request: Request) -> AuthService:
    return request.app.state.auth_service


def desk_service(request: Request) -> DeskService:
    return request.app.state.desk_service


def current_user(request: Request, auth: AuthService = Depends(auth_service)) -> User:
    return auth.user_for_token(request.cookies.get(SESSION_COOKIE))


def require_manager(user: User = Depends(current_user)) -> User:
    # A first gate only: each service checks the role again, so authorization lives in Domain.
    if user.role != Role.MANAGER:
        raise Forbidden("forbidden", "Manager access is required.")
    return user
