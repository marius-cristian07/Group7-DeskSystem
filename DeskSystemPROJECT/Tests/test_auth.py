import hashlib

import pytest

from DeskSystemPROJECT.Domain import auth_service as auth_module
from DeskSystemPROJECT.Domain.auth_service import AuthService, verify_password
from DeskSystemPROJECT.Domain.errors import Conflict, Forbidden, Invalid, Unauthorized
from DeskSystemPROJECT.Domain.models import Role

PASSWORD = "correct horse"


@pytest.fixture
def auth(uow_factory, clock):
    return AuthService(uow_factory, clock, session_hours=12)


@pytest.fixture
def users(uow_factory):
    return uow_factory.user_repository


@pytest.fixture
def ada(auth):
    return auth.create_user(None, "Ada", "Ada@Example.com", PASSWORD, Role.USER)


def test_hash_differs_per_user_and_has_the_stored_format(auth, users):
    first = auth.create_user(None, "Ada", "ada@example.com", PASSWORD, Role.USER)
    second = auth.create_user(None, "Bob", "bob@example.com", PASSWORD, Role.USER)
    hash_a, hash_b = users.password_hashes[first.user_id], users.password_hashes[second.user_id]
    assert hash_a != hash_b
    for stored in (hash_a, hash_b):
        scheme, salt, digest = stored.split("$")
        assert scheme == "scrypt" and len(bytes.fromhex(salt)) == 16 and len(digest) > 0
        assert PASSWORD not in stored
        assert verify_password(PASSWORD, stored)
        assert not verify_password(PASSWORD + "x", stored)


def test_email_is_stored_lower_case_and_login_ignores_case(auth, ada):
    assert ada.email == "ada@example.com"
    _, user = auth.login("  ADA@example.COM ", PASSWORD)
    assert user.user_id == ada.user_id


def test_duplicate_email_in_other_case_is_rejected(auth, ada):
    with pytest.raises(Conflict) as caught:
        auth.create_user(None, "Ada 2", "ADA@example.com", PASSWORD, Role.USER)
    assert caught.value.code == "email_taken"


@pytest.mark.parametrize("password", ["x" * 7, "x" * 129])
def test_password_length_limits(auth, password):
    with pytest.raises(Invalid):
        auth.create_user(None, "Ada", "ada@example.com", password, Role.USER)


def test_password_length_bounds_are_accepted(auth):
    auth.create_user(None, "Ada", "ada@example.com", "x" * 8, Role.USER)
    auth.create_user(None, "Bob", "bob@example.com", "x" * 128, Role.USER)


def test_only_a_manager_or_the_command_line_creates_accounts(auth, ada):
    with pytest.raises(Forbidden):
        auth.create_user(ada, "Eve", "eve@example.com", PASSWORD, Role.MANAGER)
    boss = auth.create_user(None, "Boss", "boss@example.com", PASSWORD, Role.MANAGER)
    assert auth.create_user(boss, "Eve", "eve@example.com", PASSWORD, Role.USER).role == Role.USER


def test_wrong_password_and_unknown_email_give_the_same_error_and_the_same_work(
    auth, ada, monkeypatch
):
    calls = []
    real = auth_module._scrypt
    monkeypatch.setattr(auth_module, "_scrypt", lambda pw, salt: calls.append(1) or real(pw, salt))

    with pytest.raises(Unauthorized) as wrong:
        auth.login("ada@example.com", "wrong password")
    work_for_wrong = len(calls)
    with pytest.raises(Unauthorized) as unknown:
        auth.login("nobody@example.com", PASSWORD)
    work_for_unknown = len(calls) - work_for_wrong

    assert (wrong.value.code, wrong.value.message) == (unknown.value.code, unknown.value.message)
    assert wrong.value.code == "invalid_credentials"
    assert work_for_wrong == work_for_unknown == 1


def test_only_the_token_hash_is_stored(auth, users, ada):
    token, _ = auth.login("ada@example.com", PASSWORD)
    assert token not in users.sessions
    assert hashlib.sha256(token.encode()).hexdigest() in users.sessions
    assert auth.user_for_token(token).user_id == ada.user_id


def test_session_expires_after_session_hours(auth, users, clock, ada):
    token, _ = auth.login("ada@example.com", PASSWORD)
    clock.advance(12 * 3600 - 1)
    assert auth.user_for_token(token).user_id == ada.user_id
    clock.advance(1)
    with pytest.raises(Unauthorized):
        auth.user_for_token(token)
    assert users.sessions == {}


def test_logout_invalidates_only_that_session(auth, ada):
    first, _ = auth.login("ada@example.com", PASSWORD)
    second, _ = auth.login("ada@example.com", PASSWORD)
    auth.logout(first)
    with pytest.raises(Unauthorized):
        auth.user_for_token(first)
    assert auth.user_for_token(second).user_id == ada.user_id


@pytest.mark.parametrize("token", [None, "", "not-a-real-token"])
def test_missing_or_unknown_token_is_rejected(auth, token):
    with pytest.raises(Unauthorized):
        auth.user_for_token(token)


def test_preferences_partial_update_keeps_other_values(auth, ada):
    updated = auth.update_preferences(ada, stand_height_mm=1200)
    assert (updated.sit_height_mm, updated.stand_height_mm, updated.sit_limit_min) == (720, 1200, 45)


def test_stand_must_be_at_least_100_above_sit(auth, ada):
    assert auth.update_preferences(ada, sit_height_mm=800, stand_height_mm=900).stand_height_mm == 900
    with pytest.raises(Invalid) as caught:
        auth.update_preferences(ada, sit_height_mm=801)
    assert caught.value.code == "invalid_preferences"


@pytest.mark.parametrize("limit, ok", [(0, False), (1, True), (240, True), (241, False)])
def test_sit_limit_range(auth, ada, limit, ok):
    if ok:
        assert auth.update_preferences(ada, sit_limit_min=limit).sit_limit_min == limit
    else:
        with pytest.raises(Invalid):
            auth.update_preferences(ada, sit_limit_min=limit)


@pytest.mark.parametrize("changes", [{"sit_height_mm": 679}, {"stand_height_mm": 1321}])
def test_heights_stay_in_desk_range(auth, ada, changes):
    with pytest.raises(Invalid):
        auth.update_preferences(ada, **changes)


def test_list_users_is_for_managers(auth, ada):
    with pytest.raises(Forbidden):
        auth.list_users(ada)
    boss = auth.create_user(None, "Boss", "boss@example.com", PASSWORD, Role.MANAGER)
    assert [u.email for u in auth.list_users(boss)] == ["ada@example.com", "boss@example.com"]
