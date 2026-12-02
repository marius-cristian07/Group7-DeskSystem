"""Named local accounts, opaque sessions and backend role/desk authorization."""

import getpass
import hashlib
import hmac
import secrets
import sys
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import Depends, HTTPException, Request
from .Data.database import transaction

COOKIE = "desk_session"
OFFICE_ZONE = ZoneInfo("Europe/Copenhagen")


def password_digest(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1).hex()


def create_account(username, password, role, first=False):
    username = username.strip().lower()
    if (
        not 1 <= len(username) <= 64
        or not 8 <= len(password) <= 128
        or role not in ("admin", "user")
    ):
        raise ValueError("Use a username of 1–64 characters and a password of 8–128 characters.")
    salt = secrets.token_bytes(16)
    encoded = salt.hex() + ":" + password_digest(password, salt)
    with transaction() as cur:
        if first:
            cur.execute("SELECT pg_advisory_xact_lock(7421063)")
            cur.execute("SELECT EXISTS(SELECT 1 FROM office_accounts WHERE role='admin')")
            if cur.fetchone()[0]:
                raise ValueError(
                    "An Admin already exists. Create additional accounts from the dashboard."
                )
        cur.execute(
            """INSERT INTO office_accounts(username,password_hash,role) VALUES (%s,%s,%s)
                       ON CONFLICT(username) DO NOTHING RETURNING account_id""",
            (username, encoded, role),
        )
        if cur.fetchone() is None:
            raise ValueError("This username already exists.")


def session_key(token):
    return hashlib.sha256(token.encode()).hexdigest()


def login(username, password, previous_session=None):
    token = secrets.token_urlsafe(32)
    now = datetime.now(OFFICE_ZONE)
    expiry = datetime.combine(now.date(), time(18), tzinfo=OFFICE_ZONE)
    if now >= expiry:
        expiry = datetime.combine(now.date() + timedelta(days=1), time.min, tzinfo=OFFICE_ZONE)
    with transaction() as cur:
        cur.execute(
            "SELECT account_id,password_hash FROM office_accounts WHERE username=%s FOR UPDATE",
            (username.strip().lower(),),
        )
        account = cur.fetchone()
        salt, expected = account[1].split(":") if account else ("00" * 16, "00" * 64)
        if (
            not hmac.compare_digest(password_digest(password, bytes.fromhex(salt)), expected)
            or not account
        ):
            raise HTTPException(401, "Incorrect username or password.")
        cur.execute(
            """DELETE FROM office_sessions WHERE account_id=%s OR expires_at<=now() OR token_hash=%s""",
            (account[0], session_key(previous_session) if previous_session else None),
        )
        cur.execute(
            "INSERT INTO office_sessions(token_hash,account_id,expires_at) VALUES (%s,%s,%s)",
            (session_key(token), account[0], expiry),
        )
    return token, expiry


def current_account(request: Request):
    token = request.cookies.get(COOKIE)
    if not token:
        raise HTTPException(401, "Sign in to continue.")
    key = session_key(token)
    with transaction() as cur:
        cur.execute(
            """SELECT a.account_id,a.username,a.role,a.last_desk_id,a.sitting_mm,a.standing_mm,
                              a.reminder_minutes,c.claim_id,c.desk_id
                       FROM office_sessions s JOIN office_accounts a USING(account_id)
                       LEFT JOIN desk_claims c ON c.session_token=s.token_hash
                       WHERE s.token_hash=%s AND s.expires_at>now()""",
            (key,),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(401, "Your session has ended. Sign in again.")
        return dict(zip([col.name for col in cur.description], row), session_token=key)


def admin(account=Depends(current_account)):
    if account["role"] != "admin":
        raise HTTPException(403, "Admin access is required.")
    return account


def desk_access(desk_id: str, account=Depends(current_account)):
    if account["role"] != "admin" and account["desk_id"] != desk_id:
        raise HTTPException(403, "Claim this desk before accessing it.")
    return account


def setup_admin(username):
    from .Data.migrations import migrate

    if not (sys.stdin.isatty() and sys.stderr.isatty()):
        raise ValueError("Open an interactive terminal to enter the initial Admin password privately.")
    migrate()
    password = getpass.getpass("Initial Admin password (8–128 characters): ")
    if password != getpass.getpass("Confirm password: "):
        raise ValueError("Passwords differ.")
    create_account(username, password, "admin", first=True)
