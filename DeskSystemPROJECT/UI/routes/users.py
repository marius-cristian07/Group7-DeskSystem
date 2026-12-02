from fastapi import APIRouter, Depends

from DeskSystemPROJECT.Domain.auth_service import AuthService
from DeskSystemPROJECT.Domain.models import Role, User
from DeskSystemPROJECT.UI.deps import auth_service, current_user, require_manager
from DeskSystemPROJECT.UI.schemas.auth import CreateUserRequest, PreferencesRequest, UserOut

router = APIRouter()


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)) -> UserOut:
    return UserOut.of(user)


@router.patch("/me/preferences", response_model=UserOut)
def update_preferences(
    body: PreferencesRequest,
    user: User = Depends(current_user),
    auth: AuthService = Depends(auth_service),
) -> UserOut:
    sent = body.model_dump(exclude_unset=True)
    # Fields left out, or sent as null, keep their stored value.
    updated = auth.update_preferences(
        user,
        sit_height_mm=sent.get("sit_height_mm"),
        stand_height_mm=sent.get("stand_height_mm"),
        sit_limit_min=sent.get("sit_limit_min"),
    )
    return UserOut.of(updated)


@router.get("/users", response_model=list[UserOut])
def list_users(
    manager: User = Depends(require_manager), auth: AuthService = Depends(auth_service)
) -> list[UserOut]:
    return [UserOut.of(user) for user in auth.list_users(manager)]


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(
    body: CreateUserRequest,
    manager: User = Depends(require_manager),
    auth: AuthService = Depends(auth_service),
) -> UserOut:
    user = auth.create_user(manager, body.name, body.email, body.password, Role(body.role))
    return UserOut.of(user)
