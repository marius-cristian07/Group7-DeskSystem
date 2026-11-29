import threading
from unittest.mock import Mock, patch

import pytest
from fastapi.testclient import TestClient

from DeskSystemPROJECT import server
from DeskSystemPROJECT.Data.database import BackendAlreadyRunning, transaction
from DeskSystemPROJECT.Domain.group_operations import GroupOperationService
from DeskSystemPROJECT.Tests.test_s6_2_persistence import Clock, SETTINGS, make_workflow
from DeskSystemPROJECT.UI import cli


def test_cli_and_api_refuse_reserved_desk(monkeypatch):
    workflow = make_workflow([])
    service = GroupOperationService(lambda: workflow)
    warning = service.create(["desk-a"], 980)
    with patch.dict(server.app.dependency_overrides, {
        server.get_group_service: lambda: service, server.get_movement_workflow: lambda: workflow,
    }), TestClient(server.app) as client:
        connection = Mock()
        def post(method, path, body, headers):
            response = client.request(method, path, content=body, headers=headers)
            connection.getresponse.return_value = Mock(status=response.status_code, read=lambda: response.content)
        connection.request.side_effect = post
        monkeypatch.setattr("DeskSystemPROJECT.UI.movement_client.HTTPConnection", lambda *a, **k: connection)
        assert cli.main(["move", "desk-a", "990", "--wait", "0"]) == 1
        assert client.post("/api/desks/desk-a/height", json={"target_position_mm": 990}).status_code == 409
        workflow.request_height.assert_not_called()
        assert service.get(warning.operation_id).state == "pending_warning"


def test_second_backend_cannot_recover_live_owner(postgres_test_db, monkeypatch):
    monkeypatch.setattr(server, "_collect_history", lambda stop, interval: stop.wait())
    with TestClient(server.app):
        from DeskSystemPROJECT.Data.desk_repository import save_desk
        from DeskSystemPROJECT.Tests.fixtures import sample_desk
        save_desk(sample_desk())
        with transaction() as cursor:
            cursor.execute("""INSERT INTO group_operations
                (operation_id, reason, target_position_mm, state, required_channels, created_at)
                VALUES ('active', 'test', 900, 'countdown', '{}', now())""")
        from fastapi import FastAPI
        with pytest.raises(BackendAlreadyRunning), TestClient(FastAPI(lifespan=server.lifespan)):
            pass
        with transaction() as cursor:
            cursor.execute("SELECT state FROM group_operations")
            assert cursor.fetchone() == ("countdown",)


@pytest.mark.parametrize("phase", ["preflight", "dispatch", "monitor"])
def test_shutdown_joins_worker_and_skips_queued_sends(phase):
    from dataclasses import replace
    from DeskSystemPROJECT.Tests.test_s6_2_persistence import at_target_record

    entered, release = threading.Event(), threading.Event()
    clock = Clock()
    workflow = make_workflow([])
    settings = replace(SETTINGS, max_parallel_sends=1)
    service = GroupOperationService(lambda: workflow, settings, clock=clock)
    op = service.create(["desk-a", "desk-b"], 1000)
    service.acknowledge(op.operation_id, "dashboard")
    send = workflow.request_height.side_effect

    def read(desk_id, **kwargs):
        if phase == "preflight" or phase == "monitor" and workflow.request_height.call_count == 2:
            entered.set()
            assert release.wait(5)
        return at_target_record(desk_id)

    def send_or_wait(*args, **kwargs):
        if phase == "dispatch":
            entered.set()
            assert release.wait(5)
        return send(*args, **kwargs)

    workflow.observations.read.side_effect = read
    workflow.request_height.side_effect = send_or_wait
    clock.now = 10
    service.tick()
    assert entered.wait(5)
    stopping = threading.Thread(target=service.stop)
    stopping.start()
    try:
        assert service._stop.wait(5)
        assert stopping.is_alive()
    finally:
        release.set()
        stopping.join(5)
    assert not stopping.is_alive()
    assert workflow.request_height.call_count == {"preflight": 0, "dispatch": 1, "monitor": 2}[phase]
    assert service.get(op.operation_id).state == "interrupted"


def test_invalid_startup_settings_never_start_collector(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "unreachable")
    monkeypatch.setenv("GROUP_WARNING_COUNTDOWN_SECONDS", "invalid")
    import asyncio

    async def startup():
        async with server.lifespan(server.app):
            pass
    with patch.object(threading.Thread, "start") as start, pytest.raises(ValueError):
        asyncio.run(startup())
    start.assert_not_called()


def test_slow_countdown_save_keeps_unrelated_warning_controllable():
    from concurrent.futures import ThreadPoolExecutor
    from DeskSystemPROJECT.Tests.test_s6_2_persistence import MemoryStore, make_service

    entered, release = threading.Event(), threading.Event()
    store = MemoryStore()
    service, _, _ = make_service(store, make_workflow([]))
    first = service.create(["desk-a"], 1000).operation_id
    second = service.create(["desk-b"], 1000).operation_id
    save = store.save_operation

    def stalled_save(row, desks):
        if row["operation_id"] == first and row["state"] == "countdown":
            entered.set()
            assert release.wait(5)
        save(row, desks)

    store.save_operation = stalled_save
    with ThreadPoolExecutor(max_workers=2) as pool:
        waiting = pool.submit(service.acknowledge, first, "dashboard")
        try:
            assert entered.wait(5)
            assert pool.submit(service.get, first).result(timeout=2).state == "pending_warning"
            assert pool.submit(service.cancel, second).result(timeout=2).state == "cancelled"
        finally:
            release.set()
        assert waiting.result(timeout=2).state == "countdown"


def test_monitor_gives_each_desk_only_remaining_time():
    from DeskSystemPROJECT.Tests.test_s6_2_persistence import (
        MemoryStore, at_target_record, make_service, run_to_dispatch,
    )

    store = MemoryStore()
    workflow = make_workflow(store.log)
    service, clock, spawn = make_service(store, workflow)
    samples = []

    def read(desk_id, timeout=5):
        if workflow.request_height.call_count == 3:
            samples.append((desk_id, timeout))
            clock.now += min(3, timeout)
        return at_target_record(desk_id, position=700)

    workflow.observations.read.side_effect = read
    ident = run_to_dispatch(service, clock, spawn, ("desk-a", "desk-b", "desk-c"))
    assert samples == [("desk-a", 5), ("desk-b", 2)]
    assert clock.now == 15
    assert all(d.result != "reached" for d in service.get(ident).desks)


def test_intermediate_failure_is_visible_and_next_write_flushes_every_desk():
    from DeskSystemPROJECT.Data.database import DatabaseError
    from DeskSystemPROJECT.Tests.test_s6_2_persistence import MemoryStore, make_service, run_to_dispatch

    store = MemoryStore()
    workflow = make_workflow(store.log)
    service, clock, spawn = make_service(store, workflow)
    written_after_failure = []
    saved = store.save_operation
    failed = False

    def save(row, desks):
        nonlocal failed
        if not failed and row["state"] == "dispatching" and len(desks) == 1:
            failed = True
            raise DatabaseError("temporary outage")
        if failed and not written_after_failure:
            assert "storage retry" in service.get(row["operation_id"]).message
            written_after_failure.extend(sorted(desk["desk_id"] for desk in desks))
        saved(row, desks)

    store.save_operation = save
    ident = run_to_dispatch(service, clock, spawn)
    assert written_after_failure == ["desk-a", "desk-b"]
    assert service.get(ident).state == "completed"
    assert "storage retry" not in service.get(ident).message
