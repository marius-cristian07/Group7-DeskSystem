from datetime import timezone
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, model_validator

from . import accounts, workplace
from .Data.database import transaction
from .Domain.group_operations import GroupOperationError

router = APIRouter(prefix="/api")


class Credentials(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class AccountRequest(Credentials):
    role: Literal["admin", "user"]


class ClaimRequest(BaseModel):
    desk_id: str = Field(min_length=1, max_length=128)
    sitting_mm: int = Field(strict=True, ge=680, le=1319)
    standing_mm: int = Field(strict=True, ge=681, le=1320)
    reminder_minutes: int = Field(strict=True, ge=1, le=240, default=45)

    @model_validator(mode="after")
    def ordered(self):
        if self.standing_mm <= self.sitting_mm:
            raise ValueError("Standing height must exceed sitting height.")
        return self


class Position(BaseModel):
    x: int = Field(strict=True, ge=0, le=19)
    y: int = Field(strict=True, ge=0, le=19)


def wait_for_warning(request):
    if request.app.state.group_service.active_warnings():
        raise HTTPException(
            409, "Finish or cancel the movement warning before changing the board assignment."
        )


@router.post("/login")
def sign_in(data: Credentials, request: Request, response: Response):
    wait_for_warning(request)
    token, expiry = accounts.login(
        data.username, data.password, request.cookies.get(accounts.COOKIE)
    )
    response.set_cookie(
        accounts.COOKIE,
        token,
        httponly=True,
        samesite="strict",
        expires=expiry.astimezone(timezone.utc),
    )
    return {"signed_in": True}


@router.post("/logout")
def sign_out(request: Request, response: Response, account=Depends(accounts.current_account)):
    wait_for_warning(request)
    with transaction() as cur:
        cur.execute("DELETE FROM office_sessions WHERE token_hash=%s", (account["session_token"],))
    response.delete_cookie(accounts.COOKIE)
    return {"signed_in": False}


@router.post("/accounts", status_code=201, dependencies=[Depends(accounts.admin)])
def add_account(data: AccountRequest):
    try:
        accounts.create_account(data.username, data.password, data.role)
    except ValueError as exc:
        raise HTTPException(409 if "exists" in str(exc) else 422, str(exc)) from exc
    return {"username": data.username.strip().lower(), "role": data.role}


@router.get("/me")
def profile(request: Request, account=Depends(accounts.current_account)):
    from .pico_bridge import pico_status

    with transaction() as cur:
        owner = workplace.board_assignment(cur)
        bout = workplace.current_bout(cur, account["claim_id"])
    assignment = "Unassigned"
    if owner:
        if owner[1] == "admin":
            assignment = "Admin room"
        elif owner[2]:
            assignment = "User desk " + owner[2]
    return {
        k: v for k, v in account.items() if k not in ("account_id", "session_token", "claim_id")
    } | {
        "posture": bout[1] if bout else "unknown",
        "sitting_seconds": bout[2] if bout and bout[1] == "sitting" else 0,
        "reminder_active": bool(bout and bout[3]),
        "pico": {**pico_status(), "assignment": assignment},
    }


def user_only(account=Depends(accounts.current_account)):
    if account["role"] != "user":
        raise HTTPException(403, "A User account is required.")
    return account


@router.get("/available-desks")
def available_desks(request: Request, account=Depends(user_only)):
    with transaction() as cur:
        cur.execute(
            """SELECT c.desk_id FROM desk_claims c JOIN office_sessions s ON s.token_hash=c.session_token
                       WHERE s.expires_at>now() AND s.account_id<>%s""",
            (account["account_id"],),
        )
        taken = {row[0] for row in cur.fetchall()}
    return [
        {key: row[key] for key in ("desk_id", "name", "online")}
        | {"available": row["online"] and row["desk_id"] not in taken}
        for row in request.app.state.fleet.snapshot()
    ]


@router.put("/claim")
def claim(data: ClaimRequest, request: Request, account=Depends(user_only)):
    wait_for_warning(request)
    if not any(
        d["desk_id"] == data.desk_id and d["online"] for d in request.app.state.fleet.snapshot()
    ):
        raise HTTPException(409, "Choose an online desk.")
    with transaction() as cur:
        cur.execute("DELETE FROM office_sessions WHERE expires_at<=now()")
        cur.execute(
            "SELECT token_hash FROM office_sessions WHERE token_hash=%s FOR UPDATE",
            (account["session_token"],),
        )
        if not cur.fetchone():
            raise HTTPException(401, "Sign in again.")
        cur.execute("SELECT desk_id FROM desk WHERE desk_id=%s FOR UPDATE", (data.desk_id,))
        if not cur.fetchone():
            raise HTTPException(409, "Desk synchronization is pending.")
        cur.execute("SELECT session_token FROM desk_claims WHERE desk_id=%s", (data.desk_id,))
        existing = cur.fetchone()
        if existing and existing[0] != account["session_token"]:
            raise HTTPException(409, "Another user claimed this desk.")
        cur.execute(
            "DELETE FROM desk_claims WHERE session_token=%s AND desk_id<>%s",
            (account["session_token"], data.desk_id),
        )
        cur.execute(
            """INSERT INTO desk_claims(session_token,desk_id) VALUES (%s,%s)
                       ON CONFLICT(session_token) DO NOTHING""",
            (account["session_token"], data.desk_id),
        )
        cur.execute(
            """UPDATE office_accounts SET last_desk_id=%s,sitting_mm=%s,standing_mm=%s,reminder_minutes=%s
                       WHERE account_id=%s""",
            (
                data.desk_id,
                data.sitting_mm,
                data.standing_mm,
                data.reminder_minutes,
                account["account_id"],
            ),
        )
    return {"desk_id": data.desk_id}


@router.delete("/claim")
def release(request: Request, account=Depends(user_only)):
    wait_for_warning(request)
    with transaction() as cur:
        cur.execute("DELETE FROM desk_claims WHERE session_token=%s", (account["session_token"],))
    return {"desk_id": None}


@router.post("/reminder/{action}")
def reminder(action: Literal["snooze", "acknowledge"], account=Depends(user_only)):
    with transaction() as cur:
        bout = workplace.current_bout(cur, account["claim_id"])
        if not bout or not workplace.respond(cur, account["claim_id"], bout[0], action):
            raise HTTPException(409, "This reminder has ended.")
    return {"action": action}


@router.get("/my-warnings")
def warnings(request: Request, account=Depends(accounts.current_account)):
    return [
        {
            "operation_id": op.operation_id,
            "reason": op.reason,
            "desk_ids": [account["desk_id"]] if account["role"] == "user" else list(op.desk_ids),
            "state": op.state,
            "warning_deadline": op.warning_deadline,
            "acknowledgement_deadline": op.acknowledgement_deadline,
            "seconds_remaining": op.seconds_remaining,
            "cancellable": op.cancellable,
        }
        for op in request.app.state.group_service.active_warnings()
        if account["role"] == "admin" or account["desk_id"] in op.desk_ids
    ]


@router.post("/my-warnings/{operation_id}/cancel")
def cancel(operation_id: str, request: Request, account=Depends(accounts.current_account)):
    service = request.app.state.group_service
    if not any(op["operation_id"] == operation_id for op in warnings(request, account)):
        raise HTTPException(404, "No such warning for this desk.")
    try:
        service.cancel(operation_id)
    except GroupOperationError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"cancelled": True}


@router.get("/office", dependencies=[Depends(accounts.admin)])
def office():
    return workplace.office_report()


@router.put("/office/{desk_id}/position", dependencies=[Depends(accounts.admin)])
def place_desk(desk_id: str, data: Position):
    with transaction() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(7421064)")
        cur.execute(
            "SELECT desk_id FROM desk WHERE floor_x=%s AND floor_y=%s AND desk_id<>%s",
            (data.x, data.y, desk_id),
        )
        if cur.fetchone():
            raise HTTPException(409, "That floor position is occupied.")
        cur.execute(
            "UPDATE desk SET floor_x=%s,floor_y=%s WHERE desk_id=%s RETURNING desk_id",
            (data.x, data.y, desk_id),
        )
        if not cur.fetchone():
            raise HTTPException(404, "Unknown desk.")
    return data
