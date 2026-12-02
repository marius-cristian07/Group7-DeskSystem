import pytest
from fastapi.testclient import TestClient

from DeskSystemPROJECT.config import Settings
from DeskSystemPROJECT.Domain.models import Connectivity, Desk, ErrorKind, Posture, Role
from DeskSystemPROJECT.main import create_app
from DeskSystemPROJECT.Tests.fakes import DESK_A, DESK_B
from DeskSystemPROJECT.Tests.test_desk_api import PASSWORD, assert_error
from DeskSystemPROJECT.UI.routes.health import HealthChecks

DESK_C = "aa:bb:cc:dd:ee:ff"


@pytest.fixture
def app(uow_factory, clock):
    settings = Settings(
        database_url="postgresql+psycopg://unused@localhost/unused_test",
        simulator_api_key="unused",
        stale_after_seconds=5,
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
    auth.create_user(None, "Bob", "bob@example.com", PASSWORD, Role.USER)
    repo = uow_factory.repository
    for desk_id, faulty in ((DESK_A, False), (DESK_B, False), (DESK_C, True)):
        repo.desks[desk_id] = Desk(
            desk_id=desk_id, name=desk_id, manufacturer="Desk-O-Matic Co.", connectivity=Connectivity.ONLINE,
            posture=Posture.SITTING, height_mm=720, speed_mms=0, status="Collision" if faulty else "Normal",
            is_anti_collision=faulty, last_seen_at=clock.now(),
        )
    repo.open_error(DESK_C, ErrorKind.ANTI_COLLISION, clock.now())
    return app


def client_for(app, email):
    client = TestClient(app)
    assert client.post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code == 200
    return client


@pytest.fixture
def ada(app):
    return client_for(app, "ada@example.com")


@pytest.fixture
def bob(app):
    return client_for(app, "bob@example.com")


@pytest.fixture
def maja(app):
    return client_for(app, "maja@example.com")


@pytest.mark.parametrize(
    "method, path",
    [
        ("post", f"/api/desks/{DESK_A}/claim"),
        ("delete", f"/api/desks/{DESK_A}/claim"),
        ("post", f"/api/desks/{DESK_A}/move"),
        ("get", "/api/movements"),
        ("get", "/api/movements/1"),
    ],
)
def test_signed_out_is_401(app, method, path):
    assert_error(getattr(TestClient(app), method)(path), 401, "unauthorized")


def test_claim_answers_201_with_the_desk(ada):
    response = ada.post(f"/api/desks/{DESK_A}/claim")
    assert response.status_code == 201
    assert response.json()["claim"] == {"claimed": True, "is_me": True, "user_name": "Ada"}
    assert response.json()["active_batch_id"] is None


def test_one_claim_per_desk_and_per_user(ada, bob):
    ada.post(f"/api/desks/{DESK_A}/claim")
    assert_error(bob.post(f"/api/desks/{DESK_A}/claim"), 409, "desk_already_claimed")
    assert_error(ada.post(f"/api/desks/{DESK_B}/claim"), 409, "user_already_has_claim")
    assert_error(ada.post("/api/desks/00:00:00:00:00:00/claim"), 404, "desk_not_found")


def test_others_see_claimed_without_a_name(ada, bob, maja):
    ada.post(f"/api/desks/{DESK_A}/claim")
    assert bob.get(f"/api/desks/{DESK_A}").json()["claim"] == {"claimed": True, "is_me": False, "user_name": None}
    assert maja.get(f"/api/desks/{DESK_A}").json()["claim"] == {"claimed": True, "is_me": False, "user_name": "Ada"}


def test_release_by_claimant_by_manager_and_not_by_others(ada, bob, maja):
    ada.post(f"/api/desks/{DESK_A}/claim")
    assert_error(bob.delete(f"/api/desks/{DESK_A}/claim"), 403, "forbidden")
    assert ada.delete(f"/api/desks/{DESK_A}/claim").status_code == 204
    assert_error(ada.delete(f"/api/desks/{DESK_A}/claim"), 409, "not_claimed")
    bob.post(f"/api/desks/{DESK_A}/claim")
    assert maja.delete(f"/api/desks/{DESK_A}/claim").status_code == 204
    assert ada.get(f"/api/desks/{DESK_A}").json()["claim"]["claimed"] is False


def test_claim_opens_own_history_and_errors(app, bob, clock):
    assert_error(bob.get(f"/api/desks/{DESK_C}/history"), 403, "forbidden")
    bob.post(f"/api/desks/{DESK_C}/claim")
    assert bob.get(f"/api/desks/{DESK_C}/history").status_code == 200
    assert [e["desk_id"] for e in bob.get("/api/errors").json()] == [DESK_C]


def test_move_answers_202_with_the_batch_contract(ada, uow_factory):
    ada.post(f"/api/desks/{DESK_A}/claim")
    response = ada.post(f"/api/desks/{DESK_A}/move", json={"target_height_mm": 1100})
    assert response.status_code == 202, response.text
    assert response.json() == {
        "batch_id": 1,
        "kind": "manual",
        "zone": "A",
        "state": "dispatching",
        "state_reason": None,
        "requires_warning": False,
        "seconds_remaining": None,
        "created_at": "2026-12-04T10:00:00Z",
        "commands": [
            {"command_id": 1, "desk_id": DESK_A, "target_height_mm": 1100, "state": "pending", "state_reason": None}
        ],
    }
    assert ada.get(f"/api/desks/{DESK_A}").json()["active_batch_id"] == 1
    assert [b["batch_id"] for b in ada.get("/api/movements?active=true").json()] == [1]
    assert ada.get("/api/movements/1").json()["state"] == "dispatching"


def test_other_user_cannot_move_a_claimed_desk(ada, bob, uow_factory):
    ada.post(f"/api/desks/{DESK_A}/claim")
    assert_error(bob.post(f"/api/desks/{DESK_A}/move", json={"target_height_mm": 1100}), 403, "not_your_desk")
    assert uow_factory.movement_repository.batches == {}


def test_manager_cannot_move_a_desk_they_have_not_claimed(ada, maja):
    ada.post(f"/api/desks/{DESK_A}/claim")
    assert_error(maja.post(f"/api/desks/{DESK_A}/move", json={"target_height_mm": 1100}), 403, "not_your_desk")


@pytest.mark.parametrize("target", [5000, 679, 1000.5])
def test_out_of_range_is_422_and_nothing_is_stored(ada, uow_factory, target):
    ada.post(f"/api/desks/{DESK_A}/claim")
    assert_error(ada.post(f"/api/desks/{DESK_A}/move", json={"target_height_mm": target}), 422, "height_out_of_range")
    assert uow_factory.movement_repository.batches == {}


@pytest.mark.parametrize("body", [{}, {"target_height_mm": "1000"}, {"target_height_mm": True}])
def test_malformed_body_is_invalid_request(ada, body):
    ada.post(f"/api/desks/{DESK_A}/claim")
    assert_error(ada.post(f"/api/desks/{DESK_A}/move", json=body), 422, "invalid_request")


def test_busy_unavailable_and_faulty(ada, bob, uow_factory, clock):
    ada.post(f"/api/desks/{DESK_A}/claim")
    ada.post(f"/api/desks/{DESK_A}/move", json={"target_height_mm": 1100})
    assert_error(ada.post(f"/api/desks/{DESK_A}/move", json={"target_height_mm": 900}), 409, "desk_busy")

    bob.post(f"/api/desks/{DESK_C}/claim")
    assert_error(bob.post(f"/api/desks/{DESK_C}/move", json={"target_height_mm": 900}), 409, "desk_faulty")

    bob.delete(f"/api/desks/{DESK_C}/claim")
    bob.post(f"/api/desks/{DESK_B}/claim")
    clock.advance(6)
    assert_error(bob.post(f"/api/desks/{DESK_B}/move", json={"target_height_mm": 900}), 409, "desk_unavailable")


def test_movement_visibility(ada, bob, maja):
    ada.post(f"/api/desks/{DESK_A}/claim")
    ada.post(f"/api/desks/{DESK_A}/move", json={"target_height_mm": 1100})
    assert bob.get("/api/movements").json() == []
    assert_error(bob.get("/api/movements/1"), 404, "batch_not_found")
    assert [b["batch_id"] for b in maja.get("/api/movements").json()] == [1]
    assert maja.get("/api/movements/1").json()["commands"][0]["desk_id"] == DESK_A
