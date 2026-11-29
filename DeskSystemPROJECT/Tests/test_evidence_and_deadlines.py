from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

import pytest
from fastapi.testclient import TestClient

from DeskSystemPROJECT import indicator
from DeskSystemPROJECT.Data import desk_repository, review_repository
from DeskSystemPROJECT.Domain.cleaning_scheduler import CleaningScheduler
from DeskSystemPROJECT.Domain.desk_workflow import DeskWorkflow, WorkflowError
from DeskSystemPROJECT.Domain.group_operations import GroupOperationError
from DeskSystemPROJECT.Tests.test_s6_2_persistence import at_target_record
from DeskSystemPROJECT.UI.cli import main


@pytest.mark.parametrize("old_fault,new_fault", [(False, True), (True, False)])
def test_delayed_observation_does_not_replace_current_evidence(query_test_db, old_fault, new_fault):
    now = datetime.now(timezone.utc)
    def observe(at, fault):
        record = at_target_record("desk-a")
        record["observed_at"] = at
        record["state"]["isAntiCollision"] = fault
        return desk_repository.save_desk(record)

    latest = observe(now, new_fault)
    older = observe(now - timedelta(seconds=10), old_fault)
    assert query_test_db("SELECT count(*) FROM desk_readings") == [(2,)]
    assert query_test_db("SELECT count(*) FROM desk_incidents WHERE cleared_at IS NULL") == [(int(new_fault),)]
    from DeskSystemPROJECT.Data.database import transaction
    with transaction() as cursor:
        with pytest.raises(review_repository.ReviewError, match="superseded"):
            review_repository._require_checked(cursor, ["desk-a"], {"desk-a": {"reading_id": older}})
        review_repository._require_checked(cursor, ["desk-a"], {"desk-a": {"reading_id": latest}})


@pytest.mark.parametrize("value", [float("inf"), float("-inf"), float("nan")])
def test_wait_is_rejected_before_any_io(value):
    api = Mock()
    workflow = DeskWorkflow("test", "test", api=api, connect=Mock())
    with pytest.raises(WorkflowError):
        workflow.request_height("desk-a", 900, wait_s=value)
    assert not api.mock_calls
    with pytest.raises(SystemExit) as error:
        main(["move", "desk-a", "900", f"--wait={value}"])
    assert error.value.code == 2


def test_lan_listener_exposes_only_backend_health():
    assert [(r.path, r.methods) for r in indicator.app.routes] == [("/api/health", {"GET"})]
    with TestClient(indicator.app) as client, patch.object(indicator, "HTTPConnection") as local:
        response = local.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"status":"ok"}'
        assert client.get("/api/health").json() == {"status": "ok"}
        local.assert_called_once_with("127.0.0.1", 8080, timeout=2)
        local.return_value.request.assert_called_once_with("GET", "/api/health")
        response.status = 503
        assert client.get("/api/health").status_code == 503
        assert client.post("/api/desks/desk-a/height", json={"target_position_mm": 900}).status_code == 404


def test_transient_lookup_keeps_tracking_and_overdue_terminal_requires_review():
    from DeskSystemPROJECT.Domain import cleaning_scheduler as module
    run = {"run_id": 7, "status": "returning", "return_operation_id": "op", "overdue_review": True}
    service = Mock()
    service.get.side_effect = GroupOperationError("Storage offline", "unavailable")
    with (patch.object(module.repository, "get_active_movement_runs", return_value=[run]),
          patch.object(module.repository, "set_run_status") as transition):
        CleaningScheduler().check_operations(service)
        transition.assert_not_called()
        service.get.side_effect = None
        service.get.return_value.state = "completed"
        CleaningScheduler().check_operations(service)
        transition.assert_called_once_with(7, "returning", "needs_review")
