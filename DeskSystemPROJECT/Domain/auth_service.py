import hashlib
import hmac
import secrets
from datetime import timedelta

from DeskSystemPROJECT.Domain.errors import Forbidden, Invalid, NotFound, Unauthorized
from DeskSystemPROJECT.Domain.models import Role, SessionRecord, User
from DeskSystemPROJECT.Domain.ports import Clock, UowFactory

PASSWORD_MIN = 8
PASSWORD_MAX = 128
NAME_MAX = 100
EMAIL_MAX = 254
HEIGHT_MIN_MM = 680
HEIGHT_MAX_MM = 1320
SIT_STAND_GAP_MM = 100
SIT_LIMIT_MIN = 1
SIT_LIMIT_MAX = 240

SCRYPT_N = 16384
SCRYPT_R = 8
SCRYPT_P = 1
SALT_BYTES = 16


def _scrypt(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(SALT_BYTES)
    return f"scrypt${salt.hex()}${_scrypt(password, salt).hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt_hex, hash_hex = stored.split("$")
        salt, expected = bytes.fromhex(salt_hex), bytes.fromhex(hash_hex)
    except ValueError:
        return False
    if scheme != "scrypt":
        return False
    return hmac.compare_digest(_scrypt(password, salt), expected)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def normalise_email(email: str) -> str:
    return email.strip().lower()


class AuthService:
    def __init__(self, uow_factory: UowFactory, clock: Clock, session_hours: float) -> None:
        self._uow_factory = uow_factory
        self._clock = clock
        self._session_length = timedelta(hours=session_hours)
        # Checked against for unknown emails, so a login costs one scrypt either way and the
        # answer time does not reveal which emails have accounts.
        self._dummy_hash = hash_password(secrets.token_urlsafe(16))

    def create_user(
        self, actor: User | None, name: str, email: str, password: str, role: Role
    ) -> User:
        """actor None is the server command line, which is how the first manager is made."""
        if actor is not None and actor.role != Role.MANAGER:
            raise Forbidden("forbidden", "Only a manager can create accounts.")
        name = name.strip()
        email = normalise_email(email)
        if not 1 <= len(name) <= NAME_MAX:
            raise Invalid("invalid_request", f"Name must be 1 to {NAME_MAX} characters.")
        local, _, domain = email.partition("@")
        if not local or not domain or len(email) > EMAIL_MAX or any(c.isspace() for c in email):
            raise Invalid("invalid_request", "Email address is not valid.")
        if not PASSWORD_MIN <= len(password) <= PASSWORD_MAX:
            raise Invalid(
                "invalid_request", f"Password must be {PASSWORD_MIN} to {PASSWORD_MAX} characters."
            )
        password_hash = hash_password(password)
        with self._uow_factory() as uow:
            return uow.users.add(name, email, password_hash, Role(role))

    def login(self, email: str, password: str) -> tuple[str, User]:
        with self._uow_factory() as uow:
            found = uow.users.get_credentials(normalise_email(email))
        # Hashing happens outside the transaction; it is slow on purpose.
        stored = found[1] if found else self._dummy_hash
        password_ok = verify_password(password, stored)
        if found is None or not password_ok:
            raise Unauthorized("invalid_credentials", "Email or password is wrong.")
        user = found[0]
        token = secrets.token_urlsafe(32)
        now = self._clock.now()
        with self._uow_factory() as uow:
            uow.users.delete_expired_sessions(now)
            uow.users.add_session(
                SessionRecord(token_hash(token), user.user_id, now, now + self._session_length)
            )
        return token, user

    def user_for_token(self, token: str | None) -> User:
        if not token:
            raise Unauthorized("unauthorized", "Sign in to continue.")
        key = token_hash(token)
        now = self._clock.now()
        with self._uow_factory() as uow:
            session = uow.users.get_session(key)
            if session is not None and session.expires_at <= now:
                uow.users.delete_session(key)
                session = None
            user = uow.users.get(session.user_id) if session else None
        if user is None:
            raise Unauthorized("unauthorized", "Your session has ended. Sign in again.")
        return user

    def logout(self, token: str | None) -> None:
        if not token:
            return
        with self._uow_factory() as uow:
            uow.users.delete_session(token_hash(token))

    def list_users(self, viewer: User) -> list[User]:
        if viewer.role != Role.MANAGER:
            raise Forbidden("forbidden", "Only a manager can list accounts.")
        with self._uow_factory() as uow:
            return uow.users.list()

    def update_preferences(
        self,
        user: User,
        sit_height_mm: int | None = None,
        stand_height_mm: int | None = None,
        sit_limit_min: int | None = None,
    ) -> User:
        with self._uow_factory() as uow:
            current = uow.users.get(user.user_id)
            if current is None:
                raise NotFound("user_not_found", "Account no longer exists.")
            sit = current.sit_height_mm if sit_height_mm is None else sit_height_mm
            stand = current.stand_height_mm if stand_height_mm is None else stand_height_mm
            limit = current.sit_limit_min if sit_limit_min is None else sit_limit_min
            if not (HEIGHT_MIN_MM <= sit <= HEIGHT_MAX_MM and HEIGHT_MIN_MM <= stand <= HEIGHT_MAX_MM):
                raise Invalid(
                    "invalid_preferences",
                    f"Heights must be between {HEIGHT_MIN_MM} and {HEIGHT_MAX_MM} mm.",
                )
            if stand - sit < SIT_STAND_GAP_MM:
                raise Invalid(
                    "invalid_preferences",
                    f"Standing height must be at least {SIT_STAND_GAP_MM} mm above sitting height.",
                )
            if not SIT_LIMIT_MIN <= limit <= SIT_LIMIT_MAX:
                raise Invalid(
                    "invalid_preferences",
                    f"Sitting limit must be {SIT_LIMIT_MIN} to {SIT_LIMIT_MAX} minutes.",
                )
            return uow.users.update_preferences(user.user_id, sit, stand, limit)
