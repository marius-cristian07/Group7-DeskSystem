from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from DeskSystemPROJECT.Data.unit_of_work import SqlUnitOfWork
from DeskSystemPROJECT.Domain.auth_service import AuthService
from DeskSystemPROJECT.Domain.errors import Conflict
from DeskSystemPROJECT.Domain.models import Connectivity, Desk, ErrorKind, Posture, Role, SessionRecord
from DeskSystemPROJECT.Tests.fakes import DESK_A, DESK_B, FakeClock

T0 = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)


@pytest.fixture
def uow(db):
    # The shared db fixture empties only the stage 02 tables.
    with db.engine.begin() as connection:
        connection.execute(text("TRUNCATE sessions, users RESTART IDENTITY CASCADE"))
    return lambda: SqlUnitOfWork(db.session_factory)


def test_duplicate_email_with_different_case_is_rejected(uow):
    with uow() as u:
        u.users.add("Ada", "ada@example.com", "scrypt$00$00", Role.USER)
    with pytest.raises(Conflict) as caught:
        with uow() as u:
            u.users.add("Ada again", "ADA@Example.COM", "scrypt$00$00", Role.USER)
    assert caught.value.code == "email_taken"
    with uow() as u:
        assert [user.email for user in u.users.list()] == ["ada@example.com"]


def test_user_round_trip_never_returns_the_hash_except_for_credentials(uow):
    with uow() as u:
        ada = u.users.add("Ada", "ada@example.com", "scrypt$aa$bb", Role.MANAGER)
    assert (ada.role, ada.sit_height_mm, ada.stand_height_mm, ada.sit_limit_min) == (Role.MANAGER, 720, 1100, 45)
    with uow() as u:
        assert u.users.get(ada.user_id) == ada
        assert u.users.get_credentials("ADA@example.com") == (ada, "scrypt$aa$bb")
        assert u.users.get_credentials("nobody@example.com") is None
        updated = u.users.update_preferences(ada.user_id, 700, 1200, 30)
    assert (updated.sit_height_mm, updated.stand_height_mm, updated.sit_limit_min) == (700, 1200, 30)


@pytest.mark.parametrize(
    "sit, stand, limit",
    [(700, 799, 45), (679, 1100, 45), (720, 1321, 45), (720, 1100, 0), (720, 1100, 241)],
)
def test_database_enforces_preference_limits(uow, sit, stand, limit):
    with uow() as u:
        ada = u.users.add("Ada", "ada@example.com", "h", Role.USER)
    with pytest.raises(IntegrityError):
        with uow() as u:
            u.users.update_preferences(ada.user_id, sit, stand, limit)


def test_sessions_round_trip_and_expiry_cleanup(uow):
    with uow() as u:
        ada = u.users.add("Ada", "ada@example.com", "h", Role.USER)
        u.users.add_session(SessionRecord("old", ada.user_id, T0, T0 + timedelta(hours=1)))
        u.users.add_session(SessionRecord("new", ada.user_id, T0, T0 + timedelta(hours=12)))
    with uow() as u:
        assert u.users.get_session("new") == SessionRecord("new", ada.user_id, T0, T0 + timedelta(hours=12))
        u.users.delete_expired_sessions(T0 + timedelta(hours=1))
        assert u.users.get_session("old") is None
        u.users.delete_session("new")
        assert u.users.get_session("new") is None


def test_login_survives_a_new_service_instance(uow, db):
    # A backend restart builds new services; the session lives only in the database.
    clock = FakeClock()
    first = AuthService(uow, clock, session_hours=12)
    first.create_user(None, "Ada", "ada@example.com", "correct horse", Role.USER)
    token, ada = first.login("ada@example.com", "correct horse")
    assert AuthService(uow, clock, session_hours=12).user_for_token(token) == ada
    with db.engine.connect() as connection:
        stored = connection.execute(text("SELECT password_hash FROM users")).scalar_one()
    assert stored.startswith("scrypt$") and "correct horse" not in stored


def _desk(desk_id: str, **changes) -> Desk:
    return Desk(desk_id, "DESK", "Desk-O-Matic Co.", Connectivity.ONLINE, Posture.SITTING, **changes)


def test_acknowledgement_references_the_user_and_unresolved_means_uncleared_or_unacknowledged(uow):
    with uow() as u:
        boss = u.users.add("Boss", "boss@example.com", "h", Role.MANAGER)
        u.desks.upsert(_desk(DESK_A))
        u.desks.open_error(DESK_A, ErrorKind.ANTI_COLLISION, T0)
    with uow() as u:
        [error] = u.desks.list_unresolved_errors(None)
        u.desks.acknowledge_error(error.error_id, boss.user_id, T0 + timedelta(seconds=1))
        u.desks.acknowledge_error(error.error_id, boss.user_id, T0 + timedelta(seconds=9))
    with uow() as u:
        stored = u.desks.get_error(error.error_id)
        assert (stored.acknowledged_at, stored.acknowledged_by) == (T0 + timedelta(seconds=1), boss.user_id)
        assert len(u.desks.list_unresolved_errors([DESK_A])) == 1
        assert u.desks.list_unresolved_errors([DESK_B]) == []
        u.desks.clear_error(DESK_A, ErrorKind.ANTI_COLLISION, T0 + timedelta(seconds=10))
    with uow() as u:
        assert u.desks.list_unresolved_errors(None) == []
        u.desks.open_error(DESK_A, ErrorKind.OFFLINE, T0)
    with uow() as u:
        [offline] = u.desks.list_unresolved_errors(None)
    with pytest.raises(IntegrityError):
        with uow() as u:
            u.desks.acknowledge_error(offline.error_id, 999, T0)


def test_layout_update_and_database_position_backstop(uow):
    with uow() as u:
        u.desks.upsert(_desk(DESK_A))
        u.desks.upsert(_desk(DESK_B))
        u.desks.update_layout(DESK_A, "B", 0, 0)
    with uow() as u:
        stored = u.desks.get(DESK_A)
        assert (stored.zone, stored.pos_x, stored.pos_y) == ("B", 0, 0)
    with pytest.raises(Conflict) as caught:
        with uow() as u:
            u.desks.update_layout(DESK_B, "A", 0, 0)
    assert caught.value.code == "position_taken"
