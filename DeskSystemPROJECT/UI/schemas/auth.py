from typing import Literal

from pydantic import BaseModel

from DeskSystemPROJECT.Domain.models import User


class LoginRequest(BaseModel):
    email: str
    password: str


class CreateUserRequest(BaseModel):
    name: str
    email: str
    password: str
    role: Literal["user", "manager"]


class PreferencesRequest(BaseModel):
    sit_height_mm: int | None = None
    stand_height_mm: int | None = None
    sit_limit_min: int | None = None


class UserOut(BaseModel):
    user_id: int
    name: str
    email: str
    role: Literal["user", "manager"]
    sit_height_mm: int
    stand_height_mm: int
    sit_limit_min: int

    @classmethod
    def of(cls, user: User) -> "UserOut":
        return cls(
            user_id=user.user_id,
            name=user.name,
            email=user.email,
            role=user.role.value,
            sit_height_mm=user.sit_height_mm,
            stand_height_mm=user.stand_height_mm,
            sit_limit_min=user.sit_limit_min,
        )
