"""Optional real simulator HTTP check; PostgreSQL is replaced by test storage."""

import os
from pathlib import Path
import sys
import threading
import unittest
from http.server import HTTPServer
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from DeskSystemPROJECT.Domain.desk_workflow import DeskWorkflow
from DeskSystemPROJECT.server import app, get_movement_workflow, get_group_service
from DeskSystemPROJECT.Domain.group_operations import GroupOperationService


@unittest.skipUnless(os.environ.get("DESK_RUN_MOVEMENT_TESTS") == "1",
                     "Set DESK_RUN_MOVEMENT_TESTS=1 for the isolated simulator check")
class MovementIntegrationTests(unittest.TestCase):
    def test_http_request_moves_one_simulated_desk(self):
        simulator_path = Path(__file__).resolve().parents[2] / "wifi2ble-box-simulator/simulator"
        with patch.object(sys, "path", [str(simulator_path), *sys.path]):
            from desk import Desk
            from desk_manager import DeskManager
            from simple_rest_server import SimpleRESTServer

        # Avoid loading or changing the user's simulator data.
        with patch.object(DeskManager, "load_state"):
            manager = DeskManager(collision_chance=0, poweroff_chance=0)
        desk = Desk("desk-1", "Test desk", "Test", collision_chance=0)
        other = Desk("desk-2", "Other desk", "Test", collision_chance=0)
        manager.desks = {desk.desk_id: desk, other.desk_id: other}

        class Handler(SimpleRESTServer):
            API_KEYS = ["test-key"]

            def __init__(self, *args, **kwargs):
                super().__init__(manager, *args, **kwargs)

            def log_message(self, *args):
                pass

        with HTTPServer(("127.0.0.1", 0), Handler) as simulator:
            thread = threading.Thread(target=simulator.serve_forever, daemon=True)
            thread.start()
            try:
                from DeskSystemPROJECT.Data.desk_api_client import DeskAPIError, get_json

                base = f"http://127.0.0.1:{simulator.server_port}/api/v2/test-key/desks/desk-2"
                other.lastErrors = []
                self.assertEqual(get_json(base)["lastErrors"], [])
                with self.assertRaises(DeskAPIError) as missing_category:
                    get_json(base + "/lastErrors")
                self.assertEqual(missing_category.exception.status_code, 404)

                # A stationary collision persists across ticks until actual movement.
                other._generate_error()
                other.update()
                other.update()
                self.assertTrue(get_json(base)["state"]["isAntiCollision"])
                readings, commands = Mock(), Mock()
                readings.save_desk.return_value = 7
                commands.desk_exists.return_value = True
                commands.save_command.return_value = 8
                workflow = DeskWorkflow(
                    f"http://127.0.0.1:{simulator.server_port}", "test-key",
                    readings=readings, commands=commands, connect=Mock(),
                )
                groups = GroupOperationService(lambda: workflow)
                with patch.dict(os.environ, {"DATABASE_URL": ""}), patch.dict(
                    app.dependency_overrides, {get_group_service: lambda: groups, get_movement_workflow: lambda: workflow},
                ), TestClient(app) as client:
                    response = client.post("/api/desks/desk-1/height", json={"target_position_mm": 1000})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["status"], "accepted")
                self.assertEqual(response.json()["command_id"], 8)
                commands.save_command.assert_called_once_with("desk-1", 1000, "accepted")
                readings.save_desk.assert_called_once()
                self.assertEqual(desk.get_target_position(), 1000)
                # Acceptance precedes movement; advance the real simulator one tick.
                self.assertEqual(desk.state["position_mm"], 680)
                desk.update()
                self.assertGreater(desk.state["position_mm"], 680)
                self.assertEqual(other.get_target_position(), 680)
                # Recovery uses the real HTTP adapter and simulator state machine.
                # A normal command still cannot move the faulted desk.
                workflow.sleep = lambda seconds: other.update()
                with patch.dict(os.environ, {"DATABASE_URL": ""}), patch.dict(
                    app.dependency_overrides, {get_group_service: lambda: groups, get_movement_workflow: lambda: workflow},
                ), TestClient(app) as client:
                    blocked = client.post("/api/desks/desk-2/height", json={"target_position_mm": 690})
                    self.assertEqual(blocked.status_code, 409)
                    with groups.reserve_single("desk-2"):
                        busy = client.post("/api/desks/desk-2/height", json={
                            "target_position_mm": 690, "recover_collision": True})
                    self.assertEqual(busy.status_code, 409)
                    recovered = client.post("/api/desks/desk-2/height?wait_s=1", json={
                        "target_position_mm": 690, "recover_collision": True})
                self.assertEqual(recovered.status_code, 200)
                self.assertFalse(other.state["isAntiCollision"])
                self.assertEqual(other.state["status"], "Normal")
                self.assertEqual(other.state["position_mm"], 690)
                other.update()  # stationary on the following tick
                self.assertEqual(other.state["speed_mms"], 0)
            finally:
                simulator.shutdown()
                thread.join(timeout=5)
