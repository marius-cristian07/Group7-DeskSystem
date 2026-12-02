"""Run the WiFi2BLE API with persistent desks and command-driven movement."""

import argparse
import json
import logging
import os
import random
import signal
import sys
import time
from functools import partial
from http.server import HTTPServer
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
UPSTREAM = PROJECT / "wifi2ble-box-simulator"
sys.path.insert(0, str(UPSTREAM / "simulator"))
from desk import Desk
from simple_rest_server import SimpleRESTServer

# One draw per intentionally commanded trip. A fault stops that trip.
COLLISION_PROBABILITY = 0.005
POWER_LOSS_PROBABILITY = 0.001
COLLISION_RECOVERY_SECONDS = 20
POWER_RECOVERY_SECONDS = 45

DEFAULT_DESKS = (
    ("cd:fb:1a:53:fb:e6", "DESK 4486"),
    ("ee:62:5b:b8:73:1d", "DESK 6743"),
)


class OfficeDesks:
    def __init__(self, *, realistic=True, draw=random.random, clock=time.monotonic):
        self.desks = {}
        self.realistic = realistic
        self.draw = draw
        self.clock = clock
        self.pending_faults = {}
        self.recoveries = {}

    def add(self, desk_id, name, data=None):
        data = data or {}
        state = data.get("state", {})
        desk = Desk(desk_id, name, data.get("config", {}).get("manufacturer", "Desk-O-Matic Co."),
                    initial_position=state.get("position_mm", 680), collision_chance=0)
        desk.usage = data.get("usage", {"activationsCounter": 0, "sitStandCounter": 0})
        desk.lastErrors = data.get("lastErrors", [])
        desk.clock_s = data.get("clock_s", 0)
        # Imported running/collision states never replay the old movement on boot.
        desk.state.update(state)
        desk.state["speed_mms"] = 0
        if desk.state.get("isAntiCollision") or desk.state.get("status") == "Collision":
            self.recoveries[desk_id] = ("collision", self.clock() + COLLISION_RECOVERY_SECONDS)
        self.desks[desk_id] = desk

    def get_desk_ids(self):
        return [desk_id for desk_id in self.desks if self.get_desk(desk_id) is not None]

    def get_desk(self, desk_id):
        recovery = self.recoveries.get(desk_id)
        if recovery and recovery[0] == "power":
            return None
        return self.desks.get(desk_id)

    def get_desk_data(self, desk_id):
        desk = self.get_desk(desk_id)
        return desk.get_data() if desk else None

    def get_desk_category(self, desk_id, category):
        data = self.get_desk_data(desk_id)
        return data.get(category) if data else None

    def update_desk_category(self, desk_id, category, data):
        desk = self.get_desk(desk_id)
        if not desk or desk_id in self.recoveries or category != "state" or not isinstance(data, dict):
            return False
        target = data.get("position_mm")
        if type(target) is not int or not desk.min_position <= target <= desk.max_position:
            return False
        if desk.get_target_position() == target:
            return True

        desk.set_target_position(target)
        self.pending_faults.pop(desk_id, None)
        if self.realistic and target != desk.state["position_mm"]:
            chance = self.draw()
            if chance < COLLISION_PROBABILITY:
                self.pending_faults[desk_id] = "collision"
            elif chance < COLLISION_PROBABILITY + POWER_LOSS_PROBABILITY:
                self.pending_faults[desk_id] = "power"
        return True

    def tick(self):
        now = self.clock()
        for desk_id, desk in self.desks.items():
            recovery = self.recoveries.get(desk_id)
            if recovery:
                if now >= recovery[1]:
                    if recovery[0] == "collision":
                        desk.state["isAntiCollision"] = False
                        desk.state["status"] = "Normal"
                    del self.recoveries[desk_id]
                continue
            fault = self.pending_faults.pop(desk_id, None)
            desk.update()
            if fault:
                # The stop is final for this command, including after power returns.
                desk.target_position_mm = desk.state["position_mm"]
                desk.state["speed_mms"] = 0
                if fault == "collision":
                    desk._generate_error()
                    duration = COLLISION_RECOVERY_SECONDS
                else:
                    duration = POWER_RECOVERY_SECONDS
                self.recoveries[desk_id] = (fault, now + duration)

    def load(self, source, count):
        if source and source.exists():
            for desk_id, entry in json.loads(source.read_text(encoding="utf-8-sig")).items():
                if isinstance(entry, dict) and "desk_data" in entry:
                    data = entry["desk_data"]
                    self.add(desk_id, data["config"]["name"], data)
        for desk_id, name in DEFAULT_DESKS:
            if desk_id not in self.desks:
                self.add(desk_id, name)
        index = 1
        while len(self.desks) < count:
            desk_id = f"02:00:00:00:00:{index:02x}"
            if desk_id not in self.desks:
                self.add(desk_id, f"DESK {index + 7000}")
            index += 1

    def save(self, path):
        data = {desk_id: {"desk_data": {**desk.get_data(), "clock_s": desk.clock_s}}
                for desk_id, desk in self.desks.items()}
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(data), encoding="utf-8")
        temporary.replace(path)


class OfficeAPI(SimpleRESTServer):
    def do_GET(self):
        # The upstream handler treats a valid empty error list as a missing category.
        if not self.path.rstrip("/").endswith("/lastErrors"):
            return super().do_GET()
        if not self._is_valid_path():
            return
        if len(self.path_parts) != 6 or self.path_parts[3] != "desks":
            self._send_response(400, {"error": "Invalid endpoint"})
            return
        errors = self.desk_manager.get_desk_category(self.path_parts[4], "lastErrors")
        if errors is None:
            self._send_response(404, {"error": "Desk not found"})
        else:
            self._send_response(200, errors)


class OfficeServer(HTTPServer):
    def __init__(self, address, handler, office):
        self.office = office
        self.next_tick = time.monotonic() + 1
        super().__init__(address, handler)

    def service_actions(self):
        now = time.monotonic()
        if now >= self.next_tick:
            self.office.tick()
            self.next_tick = now + 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--desks", type=int, default=2)
    parser.add_argument("--stable-simulator", action="store_true")
    args = parser.parse_args()
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, signal.default_int_handler)
    logging.basicConfig(level=logging.WARNING)
    office = OfficeDesks(realistic=not args.stable_simulator)
    state_root = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share")
    state_path = Path(os.environ.get("DESK_SIMULATOR_STATE", state_root / "Group7DeskSystem" / "desks.json"))
    if args.stable_simulator:
        office.load(None, args.desks)
    else:
        source = state_path if state_path.exists() else Path("data/desks_state.json")
        office.load(source, args.desks)
    OfficeAPI.initialize_api_keys()
    with OfficeServer(("127.0.0.1", args.port), partial(OfficeAPI, office), office) as server:
        try:
            server.serve_forever(poll_interval=0.1)
        except KeyboardInterrupt:
            pass
        finally:
            if not args.stable_simulator:
                office.save(state_path)
                print("Simulator state saved.", flush=True)


if __name__ == "__main__":
    main()
