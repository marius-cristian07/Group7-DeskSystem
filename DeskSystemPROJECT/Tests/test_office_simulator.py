import json
from functools import partial
from http.server import HTTPServer
from pathlib import Path
from threading import Thread
from urllib.request import urlopen
import tempfile
import unittest
from unittest.mock import Mock

from DeskSystemPROJECT.dev_simulator import OfficeAPI, OfficeDesks


class OfficeSimulatorTests(unittest.TestCase):
    def setUp(self):
        self.draw = Mock(return_value=0.8)
        self.now = 0
        self.office = OfficeDesks(draw=self.draw, clock=lambda: self.now)
        self.office.add("desk", "Desk 1")

    def move(self, target):
        return self.office.update_desk_category("desk", "state", {"position_mm": target})

    def test_idle_and_duplicate_commands_never_choose_new_targets_or_faults(self):
        for _ in range(120):
            self.office.tick()
        self.assertEqual(self.office.get_desk_data("desk")["state"]["position_mm"], 680)
        self.draw.assert_not_called()
        self.assertTrue(self.move(1000))
        self.assertTrue(self.move(1000))
        for _ in range(90):
            self.office.tick()
        self.draw.assert_called_once()
        self.assertTrue(self.move(1000))
        self.assertEqual(self.office.get_desk_data("desk")["state"]["position_mm"], 1000)
        self.draw.assert_called_once()

    def test_collision_remains_observable_then_clears_without_further_movement(self):
        self.draw.return_value = 0.00499
        self.move(1200)
        self.office.tick()
        data = self.office.get_desk_data("desk")
        stop_at = data["state"]["position_mm"]
        self.assertTrue(data["state"]["isAntiCollision"])
        self.assertEqual(data["lastErrors"][0]["errorCode"], 93)
        self.assertFalse(self.move(1100))
        self.now = 20
        self.office.tick()
        for _ in range(50):
            self.office.tick()
        self.assertFalse(data["state"]["isAntiCollision"])
        self.assertEqual(data["state"]["position_mm"], stop_at)
        self.assertTrue(self.move(1000))

    def test_power_loss_drops_out_and_recovery_discards_old_target(self):
        self.draw.return_value = 0.00599
        self.move(1200)
        self.office.tick()
        self.assertEqual(self.office.get_desk_ids(), [])
        self.assertIsNone(self.office.get_desk_data("desk"))
        self.assertFalse(self.move(1200))
        self.now = 45
        self.office.tick()
        self.assertEqual(self.office.get_desk_ids(), ["desk"])
        stopped = self.office.get_desk_data("desk")["state"]["position_mm"]
        for _ in range(60):
            self.office.tick()
        self.assertLess(stopped, 1200)
        self.assertEqual(self.office.get_desk_data("desk")["state"]["position_mm"], stopped)

    def test_stable_profile_never_injects_faults_and_keeps_fixture_ids(self):
        office = OfficeDesks(realistic=False, draw=self.draw)
        office.load(None, 4)
        ids = office.get_desk_ids()
        for desk_id in ids:
            self.assertTrue(office.update_desk_category(desk_id, "state", {"position_mm": 1320}))
        for _ in range(25):
            office.tick()
        self.draw.assert_not_called()
        self.assertTrue(all(office.get_desk_data(i)["state"]["position_mm"] == 1320 for i in ids))
        another = OfficeDesks(realistic=False)
        another.load(None, 4)
        self.assertEqual(ids, another.get_desk_ids())

    def test_import_of_legacy_state_preserves_identity_and_ignores_old_rates(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "legacy.json"
            dest = Path(folder) / "office.json"
            self.move(800)
            self.office.tick()
            self.office.save(source)
            data = json.loads(source.read_text())
            data.update({"collision_chance": 1, "poweroff_chance": 1, "simulation_speed": 300})
            source.write_text(json.dumps(data))
            loaded = OfficeDesks(draw=self.draw)
            loaded.load(source, 2)
            stop_at = loaded.get_desk_data("desk")["state"]["position_mm"]
            for _ in range(10):
                loaded.tick()
            self.assertEqual(loaded.get_desk_data("desk")["state"]["position_mm"], stop_at)
            loaded.save(dest)
            self.assertIn("desk", json.loads(dest.read_text()))
            self.assertEqual(json.loads(source.read_text()), data)


    def test_api_returns_empty_history_for_new_healthy_desk(self):
        class Handler(OfficeAPI):
            API_KEYS = ["local-test"]
            def log_message(self, *_):
                pass

        with HTTPServer(("127.0.0.1", 0), partial(Handler, self.office)) as server:
            listener = Thread(target=server.handle_request, daemon=True)
            listener.start()
            url = f"http://127.0.0.1:{server.server_port}/api/v2/local-test/desks/desk/lastErrors"
            with urlopen(url, timeout=2) as response:
                self.assertEqual(json.load(response), [])
            listener.join(timeout=2)
