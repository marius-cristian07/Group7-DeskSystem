"""Start the untouched upstream simulator inside a container.

Upstream binds to localhost, ignores SIGTERM, lets a saved state file override
command line flags, and generates random IDs for extra desks. This wrapper fixes
those four things without editing the submodule.
"""
import http.server
import os
import random
import runpy
import signal
import sys

SIM_ROOT = os.environ.get("SIM_ROOT", "/sim")


class AllInterfacesServer(http.server.HTTPServer):
    def __init__(self, address, handler):
        super().__init__(("0.0.0.0", address[1]), handler)


# main.py does `from http.server import HTTPServer`, so patch before it runs.
http.server.HTTPServer = AllInterfacesServer
# `docker stop` sends SIGTERM; upstream only shuts down cleanly on KeyboardInterrupt.
signal.signal(signal.SIGTERM, signal.default_int_handler)

os.chdir(SIM_ROOT)  # upstream uses relative paths for config/ and data/
state_file = os.path.join("data", "desks_state.json")
if os.path.exists(state_file):
    os.remove(state_file)  # start fresh so that command line flags are honoured

random.seed(int(os.environ.get("SIM_SEED", "7")))  # same extra desk IDs every start
if os.environ.get("SIM_USER_SIMULATION", "0") != "1":
    sys.argv.append("--no-user-simulation")

main_py = os.path.join(SIM_ROOT, "simulator", "main.py")
sys.path.insert(0, os.path.dirname(main_py))
sys.argv[0] = main_py
runpy.run_path(main_py, run_name="__main__")
