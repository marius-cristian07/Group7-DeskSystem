# Optional end-to-end check of the launcher, simulator, and HTTP backend.
# It starts real services using temporary simulator data and checks that a height change
# reaches the backend. It does not test browser rendering or physical hardware.

"""Optional launcher smoke test using a temporary copy of the simulator."""

import json
import secrets
from http.cookiejar import CookieJar
from urllib.parse import urlsplit
from unittest.mock import patch
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from urllib.error import URLError
from urllib.request import urlopen, Request, HTTPCookieProcessor, build_opener

from DeskSystemPROJECT.Data.migrations import migrate
from DeskSystemPROJECT.accounts import create_account
from DeskSystemPROJECT.config import BACKEND_PORT

ROOT = Path(__file__).resolve().parents[2]


# This test starts real services, so it only runs when explicitly enabled.
@unittest.skipUnless(os.environ.get("DESK_RUN_LIVE_TESTS") == "1", "Set DESK_RUN_LIVE_TESTS=1 to start the local services")
class LauncherIntegrationTests(unittest.TestCase):
    def test_start_read_move_and_stop(self):
        for port in (8000, BACKEND_PORT, 5173):
            with socket.socket() as listener:
                try:
                    listener.bind(("127.0.0.1", port))
                except OSError:
                    self.skipTest(f"Port {port} is already in use")

        test_db = os.environ.get("TEST_DATABASE_URL", "")
        if not urlsplit(test_db).path.endswith("_test"):
            self.skipTest("An isolated TEST_DATABASE_URL ending in _test is required.")
        user, password = "launcher-" + secrets.token_hex(4), secrets.token_urlsafe(16)
        with patch.dict(os.environ, {"DATABASE_URL":test_db}):
            migrate()
            create_account(user,password,"admin")
        client = build_opener(HTTPCookieProcessor(CookieJar()))
        def api(path, payload=None):
            data = json.dumps(payload).encode() if payload is not None else None
            request = Request("http://127.0.0.1:5173/api" + path, data=data,
                              headers={"Content-Type":"application/json"})
            with client.open(request,timeout=20) as response:
                return json.load(response)
        with tempfile.TemporaryDirectory() as directory:
            temporary = Path(directory)
            simulator = temporary / "simulator-copy"
            shutil.copytree(ROOT / "wifi2ble-box-simulator/simulator", simulator / "simulator",
                            ignore=shutil.ignore_patterns("__pycache__"))
            (simulator / "config").mkdir()
            (simulator / "data").mkdir()
            key = "launcher-integration-test-key"
            (simulator / "config/api_keys.json").write_text(json.dumps([key]), encoding="utf-8")
            # Fresh, stable desks let this test move one without changing real data.
            state = {"current_time_s": 0, "simulation_speed": 60, "collision_chance": 0, "poweroff_chance": 0}
            (simulator / "data/desks_state.json").write_text(json.dumps(state), encoding="utf-8")
            env = os.environ.copy()
            env.pop("DESK_API_KEY", None)
            env["DATABASE_URL"] = test_db
            env["DESK_SIMULATOR_STATE"] = str(temporary/"state.json")
            env["DESK_PICO_PORT"] = "NO_PHYSICAL_BOARD_IN_TEST"
            env["CLEANING_SCHEDULER_ENABLED"] = "0"
            options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
            command = [sys.executable, "-c",
                       "import run, sys; from pathlib import Path; run.SIMULATOR = Path(sys.argv[1]); raise SystemExit(run.main(stable_simulator=True))",
                       str(simulator)]
            log_path = temporary / "launcher.log"
            # Write logs to a file so unread pipe output cannot stall a child process.
            with log_path.open("w", encoding="utf-8") as log:
                process = subprocess.Popen(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, **options)
                try:
                    deadline = time.monotonic() + 30
                    while True:
                        self.assertIsNone(process.poll(), "Launcher exited before the frontend was ready")
                        try:
                            with urlopen("http://127.0.0.1:5173", timeout=1) as response:
                                self.assertIn('id="root"', response.read().decode())
                            break
                        except (OSError, URLError):
                            if time.monotonic() >= deadline:
                                self.fail("Frontend did not become ready")
                            time.sleep(0.2)

                    api("/login", {"username":user, "password":password})
                    deadline = time.monotonic() + 10
                    while True:
                        online = [desk for desk in api("/desks") if desk["online"]]
                        if len(online) == 2:
                            break
                        self.assertLess(time.monotonic(), deadline, "Expected two simulator desks")
                        time.sleep(0.2)
                    desk = online[0]
                    target = 712 if desk["position_mm"] != 712 else 740
                    result = api(f"/desks/{desk['desk_id']}/height", {"target_position_mm":target})
                    self.assertEqual(result["status"], "accepted")
                    deadline = time.monotonic() + 15
                    while api(f"/desks/{desk['desk_id']}")["position_mm"] != target:
                        self.assertLess(time.monotonic(), deadline, "Target did not reach dashboard")
                        time.sleep(0.2)
                # Stop the launcher and its children even when an assertion fails.
                finally:
                    if process.poll() is None:
                        if os.name == "nt":
                            process.send_signal(signal.CTRL_BREAK_EVENT)
                        else:
                            os.killpg(process.pid, signal.SIGINT)
                        try:
                            process.wait(timeout=15)
                        except subprocess.TimeoutExpired:
                            if os.name == "nt":
                                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
                            else:
                                process.kill()
                            process.wait()

            output = log_path.read_text(encoding="utf-8")
            self.assertEqual(process.returncode, 0, output)
            self.assertNotIn(key, output)
            self.assertIn("[redacted]", output)
            self.assertFalse((temporary / "state.json").exists(), "Stable mode must not replace persistent desk state")
            self.assertNotIn("Traceback", output)
            for port in (8000, BACKEND_PORT, 5173):
                with socket.socket() as connection:
                    connection.settimeout(0.2)
                    self.assertNotEqual(connection.connect_ex(("127.0.0.1", port)), 0, f"Port {port} was left open")
