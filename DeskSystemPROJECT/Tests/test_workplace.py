"""Role, exclusive claim, posture, reminder, and reporting acceptance checks."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient
import pytest

from DeskSystemPROJECT import accounts, workplace
from DeskSystemPROJECT.Data.database import transaction
from DeskSystemPROJECT.Data.desk_repository import save_desk
from DeskSystemPROJECT.server import app
from DeskSystemPROJECT.Tests.fixtures import sample_desk


@pytest.fixture
def office(postgres_test_db, monkeypatch):
    monkeypatch.setenv("CLEANING_SCHEDULER_ENABLED", "0")
    record = sample_desk()
    record["state"].update(position_mm=740, speed_mms=0)
    save_desk(record)
    accounts.create_account("manager", "initial secret", "admin", first=True)
    rows = [{"desk_id": record["desk_id"], "name": "Test", "online": True}]
    with (
        patch("DeskSystemPROJECT.server.Fleet.collect"),
        patch("DeskSystemPROJECT.server.run_pico_warning"),
        patch("DeskSystemPROJECT.server.Fleet.snapshot", return_value=rows),
        TestClient(app) as admin,
    ):
        assert admin.post(
            "/api/login", json={"username": "manager", "password": "initial secret"}
        ).is_success
        for username in ("first", "second"):
            assert (
                admin.post(
                    "/api/accounts",
                    json={"username": username, "password": "user secret", "role": "user"},
                ).status_code
                == 201
            )
        yield admin, record


def login(client, username):
    return client.post("/api/login", json={"username": username, "password": "user secret"})


def test_claim_contention_authorization_and_expiry(office):
    admin, record = office
    # Separate cookie jars share the application's running lifespan.
    clients = [TestClient(app), TestClient(app)]
    for browser, name in zip(clients, ("first", "second")):
        assert login(browser, name).is_success
    desk_id = record["desk_id"]
    settings = dict(desk_id=desk_id, sitting_mm=730, standing_mm=1090, reminder_minutes=45)
    with ThreadPoolExecutor(max_workers=2) as workers:
        responses = list(workers.map(lambda c: c.put("/api/claim", json=settings), clients))
    assert sorted(r.status_code for r in responses) == [200, 409]
    owner, other = clients if responses[0].is_success else clients[::-1]
    assert owner.get("/api/me").json()["desk_id"] == desk_id
    assert owner.get("/api/me").json()["sitting_mm"] == 730
    for route in (
        "/api/desks",
        "/api/stored-desks",
        "/api/office",
        "/api/group-operations",
        "/api/desk-incidents",
    ):
        assert owner.get(route).status_code == 403
    for route in ("", "/history"):
        assert other.get(f"/api/desks/{desk_id}" + route).status_code == 403
    assert (
        other.post(f"/api/desks/{desk_id}/height", json={"target_position_mm": 740}).status_code
        == 403
    )
    assert admin.put(f"/api/office/{desk_id}/position", json={"x": 3, "y": 2}).is_success
    assert admin.get("/api/office").json()[0]["x"] == 3
    assert owner.delete("/api/claim").is_success
    assert owner.get("/api/me").json()["last_desk_id"] == desk_id
    assert other.put("/api/claim", json=settings).is_success
    assert other.post("/api/logout").is_success
    assert owner.put("/api/claim", json=settings).is_success
    with transaction() as cur:
        cur.execute(
            "UPDATE office_sessions SET expires_at=now()-interval '1 second' WHERE token_hash=%s",
            (accounts.session_key(owner.cookies[accounts.COOKIE]),),
        )
    assert owner.get("/api/me").status_code == 401
    assert login(other, "second").is_success
    assert other.put("/api/claim", json=settings).is_success
    for client in clients:
        client.close()


def test_reminder_uses_only_contiguous_observed_claimed_time(office):
    admin, record = office
    desk = record["desk_id"]
    with TestClient(app, raise_server_exceptions=True) as user:
        assert login(user, "first").is_success
        settings = dict(desk_id=desk, sitting_mm=740, standing_mm=1100, reminder_minutes=1)
        assert user.put("/api/claim", json=settings).is_success
        now = datetime.now(timezone.utc)
        for seconds in range(-65, 1, 5):
            workplace.observe(desk, record["state"], observed_at=now + timedelta(seconds=seconds))
        me = user.get("/api/me").json()
        assert me["reminder_active"] and me["sitting_seconds"] == 65
        token = workplace.next_reminder()
        assert token and workplace.handle_reminder(token, "snooze")
        assert workplace.next_reminder() is None
        with transaction() as cur:
            cur.execute("UPDATE desk_claims SET snooze_until=now()-interval '1 second'")
        assert user.post("/api/reminder/acknowledge").is_success
        assert workplace.next_reminder() is None
        workplace.observe(desk, record["state"], cleaning=True)
        assert user.get("/api/me").json()["posture"] == "unknown"
        workplace.observe(desk, record["state"])
        assert user.get("/api/me").json()["sitting_seconds"] == 0
        workplace.observe(desk, None)
        assert not workplace.handle_reminder(token, "acknowledge")
        assert admin.get("/api/office").json()[0]["sitting_seconds"] == 65
        assert admin.post(
            "/api/login", json={"username": "manager", "password": "initial secret"}
        ).is_success
        assert admin.get("/api/me").json()["pico"]["assignment"] == "Admin room"
        assert workplace.next_reminder() is None
