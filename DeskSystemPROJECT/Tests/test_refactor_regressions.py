"""Public entry points with real SQL and isolated, replaceable desk services."""
from datetime import datetime, time, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from DeskSystemPROJECT import cleaning_schedules_api, review_api
from DeskSystemPROJECT.Data import cleaning_schedule_repository as schedules, desk_repository
from DeskSystemPROJECT.Data.database import transaction
from DeskSystemPROJECT.Domain.cleaning_scheduler import CleaningScheduler
from DeskSystemPROJECT.Domain.review_workflow import ReviewWorkflow
from DeskSystemPROJECT.group_operations_api import get_group_service
from DeskSystemPROJECT.Tests.test_s6_2_persistence import at_target_record


def test_operation_review_returns_committed_resolution(query_test_db):
    with transaction() as cursor:
        cursor.execute("""INSERT INTO group_operations
            (operation_id, reason, target_position_mm, state, required_channels, created_at, review_state)
            VALUES ('review-me', 'test', 1000, 'interrupted', '{}', now(), 'needs_review')""")
        cursor.execute("""INSERT INTO group_operation_desks (operation_id, desk_id, result, detail)
                          VALUES ('review-me', 'desk-a', 'unknown', 'interrupted')""")

    desk = Mock(spec=["read", "validate", "save"])
    desk.save.side_effect = desk_repository.save_desk
    desk.read.return_value = at_target_record("desk-a")
    app = FastAPI()
    app.include_router(review_api.router)
    app.dependency_overrides[review_api.get_review_workflow] = lambda: ReviewWorkflow(lambda: desk)
    path = "/api/group-operations/review-me/resolve"
    payload = {"decision": "inspected_ok", "explanation": "Inspected the stationary desk."}
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post(path, json=payload)
        assert query_test_db("SELECT review_state FROM group_operations") == [("resolved",)]
        assert response.status_code == 200, response.text
        assert response.json()["resolved"] == {
            "cleaning_runs": [], "desk_incidents": [], "group_operations": ["review-me"],
        }
        assert client.post(path, json=payload).status_code == 409
    assert query_test_db("SELECT record_id, action FROM review_records") == [
        (response.json()["record_id"], "resolved")
    ]
    assert not hasattr(desk, "set_desk_height")


NOW = datetime(2031, 11, 17, 21, tzinfo=timezone.utc)


def night_schedule():
    for desk_id in ("old-desk", "new-desk"):
        desk_repository.save_desk(at_target_record(desk_id))
    return schedules.create_schedule("Night", 1200, 720, time(22), time(6),
                                     "Europe/Copenhagen", ["old-desk"])


@pytest.mark.parametrize("edited_start", [time(22), time(23)])
def test_tick_dispatches_only_current_claim(monkeypatch, query_test_db, edited_start):
    schedule_id = night_schedule()
    claim = schedules.claim_cleaning_start

    def edit_then_claim(*args, **kwargs):
        schedules.update_schedule(schedule_id, "Edited", 1100, 750, edited_start, time(6),
                                  "Europe/Copenhagen", ["new-desk"])
        result = claim(*args, **kwargs)
        if result is not None:
            with pytest.raises(schedules.ScheduleBusyError):
                schedules.update_schedule(schedule_id, "Later", 1150, 730, time(22), time(6),
                                          "Europe/Copenhagen", ["old-desk"])
        return result

    monkeypatch.setattr(schedules, "claim_cleaning_start", edit_then_claim)
    scheduler = CleaningScheduler()
    # The test prepares one future occurrence. Historical missed days are unrelated.
    monkeypatch.setattr(scheduler, "mark_missed_starts", lambda now, schedules: None)
    service = Mock()
    with transaction() as cursor:
        cursor.execute("""INSERT INTO group_operations
            (operation_id, reason, target_position_mm, state, required_channels, created_at)
            VALUES ('raised', 'fixture', 1100, 'completed', '{}', now())""")
    service.create.return_value.operation_id = "raised"
    scheduler.tick(service, NOW)
    if edited_start == time(23):
        service.create.assert_not_called()
        assert query_test_db("SELECT count(*) FROM cleaning_runs") == [(0,)]
    else:
        service.create.assert_called_once_with(["new-desk"], 1100,
                                               reason="Scheduled cleaning: raise desks", automatic=True,
                                               start_before=(NOW + timedelta(minutes=1)).timestamp())
        assert query_test_db("SELECT status, raise_operation_id FROM cleaning_runs") == [("raising", "raised")]


def test_return_cancellation_paths_agree(query_test_db):
    schedule_id = night_schedule()
    with transaction() as cursor:
        cursor.execute("""INSERT INTO group_operations
            (operation_id, reason, target_position_mm, state, required_channels, created_at)
            SELECT id, 'test', 720, 'cancelled', '{}', now()
            FROM unnest(ARRAY['warning-a','warning-b']) AS id""")
        cursor.execute("""INSERT INTO cleaning_runs (schedule_id, occurrence_date, status, return_operation_id)
                          VALUES (%s, '2031-11-17', 'returning', 'warning-a'),
                                 (%s, '2031-11-18', 'returning', 'warning-b')
                          RETURNING run_id""", (schedule_id, schedule_id))
        first, second = [row[0] for row in cursor.fetchall()]
    service = Mock()
    service.cancel.return_value = service.get.return_value = SimpleNamespace(state="cancelled")
    app = FastAPI()
    app.include_router(cleaning_schedules_api.router)
    app.dependency_overrides[get_group_service] = lambda: service
    with TestClient(app) as client:
        response = client.post(f"/api/cleaning-schedules/runs/{first}/cancel")
    assert response.status_code == 200
    CleaningScheduler().check_operations(service)
    group_path_state = schedules.get_cleaning_run(second)["status"]
    assert response.json()["status"] == schedules.get_cleaning_run(first)["status"] == group_path_state


@pytest.mark.parametrize("size", [1, 24])
def test_schedule_list_query_count_is_independent_of_size(postgres_test_db, monkeypatch, size):
    from contextlib import contextmanager

    desk_repository.save_desk(at_target_record("desk-a"))
    for index in range(size):
        schedules.create_schedule(f"Plan {index}", 1000, 750, time(12), time(13),
                                  "Europe/Copenhagen", ["desk-a"], is_enabled=False)
    queries = []

    @contextmanager
    def counting_transaction():
        with transaction() as cursor:
            class CountingCursor:
                def execute(self, statement, *args):
                    queries.append(statement.strip().split()[0].upper())
                    return cursor.execute(statement, *args)

                def __getattr__(self, name):
                    return getattr(cursor, name)

            yield CountingCursor()

    monkeypatch.setattr(schedules, "transaction", counting_transaction)
    app = FastAPI()
    app.include_router(cleaning_schedules_api.router)
    with TestClient(app) as client:
        response = client.get("/api/cleaning-schedules")
    assert response.status_code == 200, response.text
    assert len(response.json()) == size
    assert queries == ["SELECT", "SELECT"]


def test_expired_claim_never_publishes_warning(postgres_test_db, monkeypatch):
    night_schedule()
    clock = Mock(return_value=NOW)
    scheduler = CleaningScheduler(clock)
    monkeypatch.setattr(scheduler, "mark_missed_starts", lambda now, schedules: None)
    original = schedules.claim_cleaning_start

    def delayed_claim(*args):
        claim = original(*args)
        assert claim is not None
        clock.return_value = NOW + timedelta(minutes=1)
        return claim

    monkeypatch.setattr(schedules, "claim_cleaning_start", delayed_claim)
    service = Mock()
    scheduler.tick(service)
    service.create.assert_not_called()
    with transaction() as cursor:
        cursor.execute("SELECT status, blocked_reason FROM cleaning_runs")
        assert cursor.fetchone() == ("needs_review", "Scheduled minute elapsed before warning.")


def test_run_pages_batch_linked_operations_and_stop_on_full_last_page(postgres_test_db, monkeypatch):
    from DeskSystemPROJECT.Data import group_operation_repository as operations
    from DeskSystemPROJECT.Domain.group_operations import GroupOperationService

    schedule_id = night_schedule()
    with transaction() as cursor:
        for day in range(4):
            operation_id = f"completed-{day}"
            cursor.execute("""INSERT INTO group_operations
                (operation_id, reason, target_position_mm, state, required_channels, created_at)
                VALUES (%s, 'test', 1000, 'completed', '{}', now())""", (operation_id,))
            cursor.execute("""INSERT INTO cleaning_runs
                (schedule_id, occurrence_date, status, raise_operation_id)
                VALUES (%s, current_date - %s, 'completed', %s)""", (schedule_id, day, operation_id))
    batch = Mock(wraps=operations.load_operations)
    monkeypatch.setattr(operations, "load_operations", batch)
    service = GroupOperationService(lambda: None, store=operations)
    app = FastAPI()
    app.include_router(cleaning_schedules_api.router)
    app.dependency_overrides[get_group_service] = lambda: service
    with TestClient(app) as client:
        for offset, next_offset in [(0, 2), (2, None)]:
            response = client.get(f"/api/cleaning-schedules/runs?active=false&limit=2&offset={offset}")
            assert response.status_code == 200, response.text
            assert response.json()["next_offset"] == next_offset
            assert len(response.json()["runs"]) == 2
            assert all(run["operations"][0]["state"] == "completed" for run in response.json()["runs"])
            assert batch.call_args.args == ({f"completed-{offset}", f"completed-{offset + 1}"},)
        assert batch.call_count == 2
