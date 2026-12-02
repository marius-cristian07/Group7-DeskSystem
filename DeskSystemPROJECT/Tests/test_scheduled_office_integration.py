"""Exercise scheduled movements through HTTP, the real PostgreSQL stores and the USB protocol."""
from datetime import datetime, time, timedelta, timezone
from functools import partial
from http.server import HTTPServer
import threading
from unittest.mock import Mock
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
import pytest

from DeskSystemPROJECT import accounts, cleaning_schedules_api, workplace_api
from DeskSystemPROJECT.Data import cleaning_schedule_repository as schedules
from DeskSystemPROJECT.Data import group_operation_repository as operations
from DeskSystemPROJECT.Domain.cleaning_scheduler import CleaningScheduler
from DeskSystemPROJECT.Domain.desk_workflow import DeskWorkflow
from DeskSystemPROJECT.Domain.group_operations import GroupOperationService, GroupOperationSettings
from DeskSystemPROJECT.dev_simulator import OfficeAPI, OfficeDesks
from DeskSystemPROJECT.fleet import Fleet
from DeskSystemPROJECT.pico_bridge import warn_before_movement

ZONE = ZoneInfo("Europe/Copenhagen")


class USBBoard:
    """Only this fake peripheral can emit CLEAR/CANCEL. Everything upstream is real."""
    def __init__(self, cancel):
        self.cancel = cancel
        self.commands = []

    def write(self, payload):
        command, token = payload.decode().split()
        self.commands.append(command)
        if command == "FINISH":
            response = "CANCEL" if self.cancel else "CLEAR"
        else:
            assert command in ("START", "POLL")
            response = "ACTIVE"
        self.reply = f"{response} {token}\n".encode()

    def read_until(self, *_):
        return self.reply


class ScheduledOffice:
    def __init__(self, desks, url):
        self.desks = desks
        self.ids = desks.get_desk_ids()
        self.workflow = DeskWorkflow(url, "test")
        self.sent = Mock(wraps=desks.update_desk_category)
        desks.update_desk_category = self.sent
        self.start = datetime.combine(datetime.now(ZONE).date() + timedelta(days=1), time(12), ZONE)
        self.end = self.start + timedelta(minutes=5)
        self.now = self.start
        self.elapsed = 0
        self.workers = []
        app = FastAPI()
        app.include_router(workplace_api.router)
        app.include_router(cleaning_schedules_api.router, dependencies=[Depends(accounts.admin)])
        app.state.fleet = Fleet()
        app.state.fleet.refresh()
        self.app = app
        self.restart()
        self.client = TestClient(app)

    def advance(self, seconds):
        self.elapsed += seconds
        self.now += timedelta(seconds=seconds)
        # Keep desk updates independent from real time during movement monitoring.
        for _ in range(int(seconds)):
            self.desks.tick()

    def restart(self):
        self.service = GroupOperationService(
            lambda: self.workflow, settings=GroupOperationSettings(countdown_s=1),
            clock=lambda: self.elapsed, wall_clock=lambda: self.now.timestamp(),
            sleep=self.advance, spawn=lambda fn, *args: self.workers.append((fn, args)), store=operations)
        self.service.recover_interrupted()
        schedules.mark_interrupted_runs()
        self.scheduler = CleaningScheduler()
        self.app.state.group_service = self.service

    def schedule_and_sign_in_user(self, kind):
        password = "test-password"
        accounts.create_account("manager", password, "admin")
        assert self.client.post("/api/login", json={"username": "manager", "password": password}).is_success
        assert self.client.post("/api/accounts", json={"username": "worker", "password": password, "role": "user"}).is_success
        schedule = {"name": kind, "kind": kind, "desk_ids": self.ids, "start_time": "12:00",
                    "end_time": "12:05", "cleaning_height_mm": 800}
        if kind == "cleaning":
            schedule["return_height_mm"] = 700
        response = self.client.post("/api/cleaning-schedules", json=schedule)
        assert response.status_code == 201, response.text
        assert self.client.post("/api/login", json={"username": "worker", "password": password}).is_success
        assert self.client.put("/api/claim", json={"desk_id": self.ids[0], "sitting_mm": 700, "standing_mm": 800}).is_success
        assert self.client.get("/api/me").json()["role"] == "user"
        assert self.client.get("/api/cleaning-schedules").status_code == 403

    def tick(self, at=None):
        if at is not None:
            self.now = at
        self.scheduler.tick(self.service, self.now)

    def physical_warning(self, *, cancel=False):
        warning, = self.service.active_warnings()
        visible, = self.client.get("/api/my-warnings").json()
        assert visible["operation_id"] == warning.operation_id
        assert visible["desk_ids"] == [self.ids[0]]
        before = self.sent.call_count
        stop = Mock()
        stop.is_set.return_value = False
        stop.wait.side_effect = self.advance
        board = USBBoard(cancel)
        warn_before_movement(board, self.service, warning.operation_id, stop)
        assert board.commands[0] == "START" and board.commands[-1] == "FINISH"
        assert self.sent.call_count == before
        if cancel:
            assert not self.workers
            assert self.service.get(warning.operation_id).state == "cancelled"
        else:
            (worker, args), = self.workers
            self.workers.clear()
            worker(*args)
            assert self.service.get(warning.operation_id).state == "completed"

    def run_row(self):
        rows = [r for r in schedules.list_cleaning_runs() if r["occurrence_date"] == self.start.date()]
        row, = rows
        return row

    def assert_puts(self, heights):
        # Within a leg the desk PUTs run in parallel. Every raise precedes the return.
        sent = [(call.args[0], call.args[2]["position_mm"]) for call in self.sent.call_args_list]
        count = len(self.ids)
        assert len(sent) == count * len(heights)
        for index, height in enumerate(heights):
            leg = sent[index * count:(index + 1) * count]
            assert sorted(leg) == sorted((desk_id, height) for desk_id in self.ids)
        for desk_id in self.ids:
            state = self.desks.get_desk_data(desk_id)["state"]
            assert state["position_mm"] == (heights[-1] if heights else 680)
            assert state["speed_mms"] == 0


@pytest.fixture
def office(postgres_test_db, monkeypatch):
    desks = OfficeDesks(realistic=False)
    desks.load(None, 2)
    class Handler(OfficeAPI):
        API_KEYS = ["test"]
        def log_message(self, *_):
            pass
    with HTTPServer(("127.0.0.1", 0), partial(Handler, desks)) as server:
        listener = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        listener.start()
        url = f"http://127.0.0.1:{server.server_port}"
        monkeypatch.setenv("DESK_API_BASE_URL", url)
        monkeypatch.setenv("DESK_API_KEY", "test")
        try:
            yield ScheduledOffice(desks, url)
        finally:
            server.shutdown()
            listener.join()


@pytest.mark.parametrize("restart", [False, True])
def test_unattended_cleaning_raises_and_returns_once_with_user_signed_in(office, restart):
    office.schedule_and_sign_in_user("cleaning")
    office.tick()
    office.physical_warning()
    if restart:
        # The operation finished; the scheduler hasn't mirrored the result yet.
        office.restart()
    office.tick()
    assert office.run_row()["status"] == "cleaning"
    office.tick(office.end)
    office.physical_warning()
    office.tick()
    assert office.run_row()["status"] == "completed"
    office.restart()
    office.tick()
    office.assert_puts([800, 700])


@pytest.mark.parametrize("leg", ["raise", "return"])
def test_physical_cancel_on_either_cleaning_leg_prevents_dispatch_and_replay(office, leg):
    office.schedule_and_sign_in_user("cleaning")
    office.tick()
    office.physical_warning(cancel=leg == "raise")
    office.tick()
    office.tick(office.end)
    if leg == "return":
        office.physical_warning(cancel=True)
    office.tick()
    office.restart()
    office.tick()
    assert not office.service.active_warnings()
    assert office.run_row()["status"] == ("cancelled" if leg == "raise" else "needs_review")
    office.assert_puts([] if leg == "raise" else [800])


def test_standup_inside_window_raises_once_without_return(office):
    office.schedule_and_sign_in_user("standup")
    office.tick(office.start + timedelta(minutes=2))
    office.physical_warning()
    office.tick()
    office.restart()
    office.tick(office.end)
    assert office.run_row()["status"] == "completed"
    assert office.run_row()["return_operation_id"] is None
    office.assert_puts([800])
