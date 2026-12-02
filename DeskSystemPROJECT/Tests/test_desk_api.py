from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from DeskSystemPROJECT.config import Settings
from DeskSystemPROJECT.Domain.models import Connectivity, Desk, ErrorKind, Posture, Reading, Role
from DeskSystemPROJECT.main import create_app
from DeskSystemPROJECT.Tests.fakes import DESK_A, DESK_B
from DeskSystemPROJECT.UI.routes.health import HealthChecks

PASSWORD = "correct horse"


@pytest.fixture
def app(uow_factory, clock):
    settings = Settings(
        database_url="postgresql+psycopg://unused@localhost/unused_test",
        simulator_api_key="unused",
        stale_after_seconds=5,
        session_hours=12,
    )
    app = create_app(
        settings=settings,
        checks=HealthChecks(database=lambda: True, simulator=lambda: True),
        start_workers=False,
        uow_factory=uow_factory,
        clock=clock,
    )
    auth = app.state.auth_service
    auth.create_user(None, "Maja", "maja@example.com", PASSWORD, Role.MANAGER)
    auth.create_user(None, "Ada", "ada@example.com", PASSWORD, Role.USER)

    repo = uow_factory.repository
    now = clock.now()
    repo.desks[DESK_A] = Desk(
        desk_id=DESK_A,
        name="DESK 4486",
        manufacturer="Desk-O-Matic Co.",
        connectivity=Connectivity.ONLINE,
        posture=Posture.SITTING,
        pos_x=0,
        pos_y=0,
        height_mm=720,
        speed_mms=0,
        status="Normal",
        last_seen_at=now,
    )
    repo.desks[DESK_B] = Desk(
        desk_id=DESK_B,
        name="DESK 9000",
        manufacturer="Desk-O-Matic Co.",
        connectivity=Connectivity.ONLINE,
        posture=Posture.STANDING,
        height_mm=1100,
        speed_mms=0,
        status="Collision",
        is_anti_collision=True,
        last_seen_at=now,
    )
    for seconds in (0, 1, 2):
        repo.add_reading(
            Reading(DESK_A, now + timedelta(seconds=seconds), 720 + seconds, 0, Posture.SITTING, "Normal", 25)
        )
    repo.open_error(DESK_B, ErrorKind.ANTI_COLLISION, now)
    return app


def signed_in(app, email: str) -> TestClient:
    client = TestClient(app)
    response = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return client


@pytest.fixture
def manager(app) -> TestClient:
    return signed_in(app, "maja@example.com")


@pytest.fixture
def user(app) -> TestClient:
    return signed_in(app, "ada@example.com")


def assert_error(response, status: int, code: str) -> None:
    assert response.status_code == status, response.text
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message"}
    assert body["error"]["code"] == code
    assert isinstance(body["error"]["message"], str) and body["error"]["message"]


@pytest.mark.parametrize(
    "method, path",
    [
        ("get", "/api/me"),
        ("get", "/api/desks"),
        ("get", f"/api/desks/{DESK_A}"),
        ("get", f"/api/desks/{DESK_A}/history"),
        ("get", "/api/errors"),
        ("get", "/api/users"),
        ("post", "/api/auth/logout"),
    ],
)
def test_no_cookie_is_401(app, method, path):
    assert_error(getattr(TestClient(app), method)(path), 401, "unauthorized")


def test_unknown_cookie_is_401(app):
    client = TestClient(app, cookies={"desk_session": "made-up"})
    assert_error(client.get("/api/me"), 401, "unauthorized")


def test_login_sets_a_session_cookie_with_the_contract_flags(app):
    response = TestClient(app).post(
        "/api/auth/login", json={"email": "ada@example.com", "password": PASSWORD}
    )
    assert response.status_code == 200
    cookie = response.headers["set-cookie"]
    attributes = [part.strip().lower() for part in cookie.split(";")]
    assert attributes[0].startswith("desk_session=")
    assert "httponly" in attributes
    assert "samesite=lax" in attributes
    assert "path=/" in attributes
    assert f"max-age={12 * 3600}" in attributes
    assert response.json() == {
        "user_id": 2,
        "name": "Ada",
        "email": "ada@example.com",
        "role": "user",
        "sit_height_mm": 720,
        "stand_height_mm": 1100,
        "sit_limit_min": 45,
    }


def test_wrong_login_is_invalid_credentials(app):
    client = TestClient(app)
    wrong = client.post("/api/auth/login", json={"email": "ada@example.com", "password": "nope nope"})
    unknown = client.post("/api/auth/login", json={"email": "who@example.com", "password": PASSWORD})
    assert_error(wrong, 401, "invalid_credentials")
    assert wrong.json() == unknown.json()
    assert "set-cookie" not in wrong.headers


def test_logout_ends_the_session(user):
    response = user.post("/api/auth/logout")
    assert response.status_code == 204
    assert 'desk_session=""' in response.headers["set-cookie"] or "max-age=0" in response.headers["set-cookie"].lower()
    assert_error(user.get("/api/me"), 401, "unauthorized")


def test_me_and_preferences(user):
    assert user.get("/api/me").json()["email"] == "ada@example.com"
    response = user.patch("/api/me/preferences", json={"stand_height_mm": 1150, "sit_limit_min": 30})
    assert response.status_code == 200
    assert (response.json()["sit_height_mm"], response.json()["stand_height_mm"]) == (720, 1150)
    assert user.get("/api/me").json()["sit_limit_min"] == 30
    assert_error(user.patch("/api/me/preferences", json={"sit_height_mm": 1100}), 422, "invalid_preferences")


def test_user_on_users_is_403(user):
    assert_error(user.get("/api/users"), 403, "forbidden")
    body = {"name": "Eve", "email": "eve@example.com", "password": PASSWORD, "role": "manager"}
    assert_error(user.post("/api/users", json=body), 403, "forbidden")


def test_manager_lists_and_creates_users(manager):
    assert [u["email"] for u in manager.get("/api/users").json()] == ["maja@example.com", "ada@example.com"]
    body = {"name": "Bob", "email": "Bob@Example.com", "password": PASSWORD, "role": "user"}
    created = manager.post("/api/users", json=body)
    assert created.status_code == 201
    assert created.json()["email"] == "bob@example.com"
    assert "password" not in str(created.json())
    assert_error(manager.post("/api/users", json=body | {"email": "BOB@example.com"}), 409, "email_taken")


def test_validation_errors_use_the_contract_shape(manager):
    bad_role = {"name": "Bob", "email": "bob@example.com", "password": PASSWORD, "role": "admin"}
    assert_error(manager.post("/api/users", json=bad_role), 422, "invalid_request")
    assert_error(manager.get(f"/api/desks/{DESK_A}/history?hours=abc"), 422, "invalid_request")
    assert_error(manager.get(f"/api/desks/{DESK_A}/history?hours=169"), 422, "invalid_request")
    assert_error(manager.get(f"/api/desks/{DESK_A}/history?limit=2001"), 422, "invalid_request")
    short = {"name": "Bob", "email": "bob@example.com", "password": "short", "role": "user"}
    assert_error(manager.post("/api/users", json=short), 422, "invalid_request")
    assert_error(manager.get("/api/no-such-route"), 404, "not_found")


def test_desk_json_matches_the_contract_field_for_field(user):
    response = user.get(f"/api/desks/{DESK_A}")
    assert response.status_code == 200
    assert response.json() == {
        "desk_id": DESK_A,
        "name": "DESK 4486",
        "zone": "A",
        "pos_x": 0,
        "pos_y": 0,
        "height_mm": 720,
        "speed_mms": 0,
        "posture": "sitting",
        "connectivity": "online",
        "stale": False,
        "faults": [],
        "min_height_mm": 680,
        "max_height_mm": 1320,
        "last_seen_at": "2026-12-04T10:00:00Z",
        "claim": {"claimed": False, "is_me": False, "user_name": None},
        "active_batch_id": None,
    }


def test_desk_list_shows_faults_and_staleness(user, clock):
    desks = {d["desk_id"]: d for d in user.get("/api/desks").json()}
    assert set(desks) == {DESK_A, DESK_B}
    assert desks[DESK_B]["faults"] == ["anti_collision"]
    assert desks[DESK_A]["stale"] is False
    clock.advance(5.5)
    assert all(d["stale"] for d in user.get("/api/desks").json())


def test_unknown_desk_is_404(user):
    assert_error(user.get("/api/desks/00:00:00:00:00:00"), 404, "desk_not_found")


def test_history_user_of_unclaimed_desk_is_403_manager_allowed(user, manager):
    assert_error(user.get(f"/api/desks/{DESK_A}/history"), 403, "forbidden")
    response = manager.get(f"/api/desks/{DESK_A}/history?hours=1&limit=2")
    assert response.status_code == 200
    assert response.json() == [
        {"recorded_at": "2026-12-04T10:00:02Z", "height_mm": 722, "speed_mms": 0, "posture": "sitting", "status": "Normal"},
        {"recorded_at": "2026-12-04T10:00:01Z", "height_mm": 721, "speed_mms": 0, "posture": "sitting", "status": "Normal"},
    ]


def test_layout_is_for_managers_and_positions_are_unique(user, manager):
    assert_error(user.patch(f"/api/desks/{DESK_B}", json={"pos_x": 1, "pos_y": 0}), 403, "forbidden")
    response = manager.patch(f"/api/desks/{DESK_B}", json={"pos_x": 1, "pos_y": 0, "zone": "B"})
    assert response.status_code == 200
    assert (response.json()["pos_x"], response.json()["pos_y"], response.json()["zone"]) == (1, 0, "B")
    assert_error(manager.patch(f"/api/desks/{DESK_B}", json={"pos_x": 0, "pos_y": 0}), 409, "position_taken")
    assert_error(manager.patch(f"/api/desks/{DESK_B}", json={"pos_x": 3}), 422, "invalid_request")
    # Zone alone keeps the position.
    assert manager.patch(f"/api/desks/{DESK_B}", json={"zone": "A"}).json()["pos_x"] == 1
    assert manager.patch(f"/api/desks/{DESK_B}", json={"pos_x": None, "pos_y": None}).json()["pos_x"] is None


def test_errors_for_manager_and_acknowledgement(user, manager):
    assert user.get("/api/errors").json() == []
    [error] = manager.get("/api/errors").json()
    assert error == {
        "error_id": 1,
        "desk_id": DESK_B,
        "kind": "anti_collision",
        "error_code": None,
        "first_seen_at": "2026-12-04T10:00:00Z",
        "cleared_at": None,
        "acknowledged_at": None,
    }
    assert_error(user.post("/api/errors/1/acknowledge"), 403, "forbidden")
    acknowledged = manager.post("/api/errors/1/acknowledge")
    assert acknowledged.status_code == 200
    assert acknowledged.json()["acknowledged_at"] == "2026-12-04T10:00:00Z"
    # Acknowledged but not cleared is still open.
    assert len(manager.get("/api/errors?open=true").json()) == 1
    assert_error(manager.post("/api/errors/99/acknowledge"), 404, "error_not_found")


def test_cleared_error_stays_open_until_acknowledged(app, manager, uow_factory, clock):
    uow_factory.repository.clear_error(DESK_B, ErrorKind.ANTI_COLLISION, clock.now())
    assert len(manager.get("/api/errors").json()) == 1
    manager.post("/api/errors/1/acknowledge")
    assert manager.get("/api/errors").json() == []
    assert len(manager.get("/api/errors?open=false").json()) == 1
