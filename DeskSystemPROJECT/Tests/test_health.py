from fastapi.testclient import TestClient

from DeskSystemPROJECT.main import create_app
from DeskSystemPROJECT.UI.routes.health import HealthChecks


def client_with(database_ok: bool, simulator_ok: bool) -> TestClient:
    checks = HealthChecks(database=lambda: database_ok, simulator=lambda: simulator_ok)
    return TestClient(create_app(checks=checks))


def test_all_ok():
    response = client_with(database_ok=True, simulator_ok=True).get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok", "simulator": "ok"}


def test_database_failing_answers_503():
    response = client_with(database_ok=False, simulator_ok=True).get("/api/health")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "database": "unreachable", "simulator": "ok"}


def test_simulator_failing_is_still_200():
    response = client_with(database_ok=True, simulator_ok=False).get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok", "simulator": "unreachable"}
