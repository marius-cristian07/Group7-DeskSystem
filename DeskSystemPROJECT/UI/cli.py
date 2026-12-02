# Terminal interface for show, sync, and move, called by DeskSystemPROJECT.py.
# Parse arguments, call DeskWorkflow, then print results and return an exit code.
# A zero exit code means success; one reports a failure, including partial failures.

"""
    python DeskSystemPROJECT.py                  show the help, does nothing else
    python DeskSystemPROJECT.py show             print current desk data (read-only)
    python DeskSystemPROJECT.py sync             fetch all desks and save readings
    python DeskSystemPROJECT.py move DESK_ID MM  request a height for one desk
"""

import argparse
import sys
import os
import getpass
import json
from http.cookiejar import CookieJar
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import build_opener, HTTPCookieProcessor, Request

from ..config import BACKEND_PORT, DEFAULT_BASE_URL, get_simulator_config
from ..Domain.desk_workflow import DeskWorkflow, WorkflowError, validate_movement

EPILOG = f"""\
environment variables:
  DESK_API_KEY        Simulator key for show/sync
  DESK_API_BASE_URL   simulator address (default: {DEFAULT_BASE_URL})
  DATABASE_URL        PostgreSQL connection URL for sync
  DESK_SESSION_TOKEN  Existing signed-in session for move (optional)
  DESK_BACKEND_URL    Application address for move (default http://127.0.0.1:{BACKEND_PORT})

examples:
  python DeskSystemPROJECT.py sync
  python DeskSystemPROJECT.py move cd:fb:1a:53:fb:e6 1000
"""


def positive_height(text):
    """argparse type for the target height in millimetres."""
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"'{text}' is not a whole number of millimetres"
        ) from None
    if value <= 0:
        raise argparse.ArgumentTypeError("the height must be greater than 0 mm")
    return value


def build_parser():
    parser = argparse.ArgumentParser(
        prog="DeskSystemPROJECT.py",
        description="Desk system: synchronise desk data and request desk heights.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    # Subcommands select the workflow; move also needs a desk ID and target height.
    commands = parser.add_subparsers(dest="command", metavar="command")

    commands.add_parser(
        "show",
        help="print the current data of every desk (read-only, nothing is saved)",
    )
    commands.add_parser(
        "sync",
        help="fetch all available desks and save a new reading for each",
    )
    move = commands.add_parser(
        "move",
        help="request a height for ONE desk (this moves the desk)",
        description="Sign in and request a target between 680 and 1320 mm.",
    )
    move.add_argument("desk_id", metavar="DESK_ID", help="ID of the desk, e.g. cd:fb:1a:53:fb:e6")
    move.add_argument(
        "height_mm",
        metavar="HEIGHT_MM",
        type=positive_height,
        help="target height in millimetres",
    )
    move.add_argument("--username", help="application username (prompted if omitted)")
    return parser


def _error(message):
    print(message, file=sys.stderr)


# These handlers format workflow results and return the terminal exit code.
def run_show(workflow):
    fetched = workflow.fetch_all()
    print(f"Found {len(fetched)} available desk(s).")
    failed = False
    for item in fetched:
        if item.error:
            _error(f"Cannot retrieve desk {item.desk_id}: {item.error}")
            failed = True
            continue
        desk = item.record
        print(
            f"{desk['config']['name']} | ID: {item.desk_id} | "
            f"Height: {desk['state']['position_mm']} mm | "
            f"Status: {desk['state']['status']}"
        )
        print(f"  Manufacturer: {desk['config']['manufacturer']}")
        print(f"  State: {desk['state']}")
        print(f"  Usage: {desk['usage']}")
        print(f"  Last errors: {desk['lastErrors']}")
    return 1 if failed else 0


def run_sync(workflow, base_url):
    print(f"Synchronising desks from {base_url} ...")
    report = workflow.sync_all()
    if not report.items:
        print("The API returned no desks, so nothing was saved.")
        return 0
    print(f"Found {len(report.items)} available desk(s).")
    for item in report.items:
        if item.reading:
            r = item.reading
            print(
                f"  [saved]  {r.name} | {r.desk_id} | {r.position_mm} mm | "
                f"{r.status} | reading #{r.reading_id}"
            )
        else:
            _error(f"  [FAILED] {item.desk_id} | {item.error}")
    print(f"Sync finished: {report.saved} saved, {report.failed} failed.")
    return 0 if report.failed == 0 else 1


def run_move(desk_id, height_mm, username, env):
    validate_movement(desk_id, height_mm)
    base_url = env.get("DESK_BACKEND_URL", f"http://127.0.0.1:{BACKEND_PORT}").rstrip("/")
    client = build_opener(HTTPCookieProcessor(CookieJar()))
    existing_session = env.get("DESK_SESSION_TOKEN")
    signed_in = False

    def post(path, payload):
        request = Request(base_url + path, data=json.dumps(payload).encode(),
                          headers={"Content-Type": "application/json"}, method="POST")
        if existing_session:
            request.add_unredirected_header("Cookie", "desk_session=" + existing_session)
        with client.open(request, timeout=15) as response:
            return json.load(response)

    try:
        if not existing_session:
            username = username or input("Username: ").strip()
            post("/api/login", {"username": username, "password": getpass.getpass("Password: ")})
            signed_in = True
        result = post(f"/api/desks/{quote(desk_id, safe='')}/height", {"target_position_mm": height_mm})
    except HTTPError as error:
        if error.code == 403:
            _error("Use an existing session for your claimed desk or sign in as Admin.")
        else:
            _error(f"Request refused by the application (HTTP {error.code}).")
        return 1
    except (OSError, URLError, ValueError, EOFError):
        _error("Could not confirm the request. Check the desk before requesting another movement.")
        return 1
    finally:
        if signed_in:
            try:
                post("/api/logout", {})
            except (OSError, ValueError):
                _error("The temporary session could not be signed out.")
    print(f"{desk_id}: {result['status']} ({result['movement_outcome']})")
    if result.get("error"):
        _error(result["error"])
    return 0 if result["status"] == "accepted" and not result.get("error") else 1


def main(argv=None, env=None, workflow_factory=DeskWorkflow):
    parser = build_parser()
    args = parser.parse_args(argv)

    # Starting the application without a command only explains the commands.
    if args.command is None:
        parser.print_help()
        return 0

    if args.command == "move":
        try:
            return run_move(args.desk_id, args.height_mm, args.username, os.environ if env is None else env)
        except WorkflowError as error:
            _error(str(error))
            return 1

    base_url, api_key = get_simulator_config(env)
    if not api_key:
        _error("Set DESK_API_KEY before starting the application.")
        return 1

    workflow = workflow_factory(base_url, api_key)
    try:
        if args.command == "show":
            return run_show(workflow)
        return run_sync(workflow, base_url)
    except WorkflowError as error:
        _error(f"Error: {error}")
        return 1
