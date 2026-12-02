"""Office refresh, degraded connectivity and authorization through the live routes."""

from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient
from DeskSystemPROJECT import accounts
from DeskSystemPROJECT.Data import desk_api_client
from DeskSystemPROJECT.fleet import Fleet
from DeskSystemPROJECT.server import app
from DeskSystemPROJECT.Tests.fixtures import sample_desk


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "")
    with TestClient(app) as browser:
        yield browser


def test_readiness_and_private_routes(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/api/readiness").json()["database"] is False
    for route in (
        "/api/desks",
        "/api/stored-desks",
        "/api/office",
        "/api/desk-incidents",
        "/api/me",
    ):
        assert client.get(route).status_code == 401


def test_fleet_keeps_healthy_desks_and_known_offline_desks(client):
    record = sample_desk()
    desk_id = record["desk_id"]

    def fetch(base, key, key_id):
        if key_id == desk_id:
            return record
        raise desk_api_client.DeskAPIError("missing", 404)

    with (
        patch.object(desk_api_client, "get_desk_ids", return_value=[desk_id, "other"]),
        patch.object(desk_api_client, "get_desk", side_effect=fetch),
    ):
        app.state.fleet.refresh(persist=False)
    with patch.dict(
        app.dependency_overrides, {accounts.current_account: lambda: {"role": "admin"}}
    ):
        rows = {r["desk_id"]: r for r in client.get("/api/desks").json()}
        assert rows[desk_id]["online"] and rows[desk_id]["name"] == record["config"]["name"]
        assert rows["other"]["online"] is False
        assert client.get("/api/desks/not-enrolled").status_code == 404
        assert (
            client.get(f"/api/desks/{desk_id}").json()["position_mm"]
            == record["state"]["position_mm"]
        )
        with patch.object(
            desk_api_client, "get_desk_ids", side_effect=desk_api_client.DeskAPIError("unavailable")
        ):
            app.state.fleet.refresh(persist=False)
        stale = client.get(f"/api/desks/{desk_id}").json()
        assert (
            stale["availability"] == "stale"
            and stale["last_seen_at"] == rows[desk_id]["last_seen_at"]
        )


def test_empty_fleet():
    fleet = Fleet()
    with patch.object(desk_api_client, "get_desk_ids", return_value=[]):
        fleet.refresh(persist=False)
    assert fleet.snapshot() == []
