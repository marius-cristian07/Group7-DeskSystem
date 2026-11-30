"""
Edited by : Edris Fiazi
Edited on : 19.11.2026
Purpose   : KAN-30 Read the Pico's warning and button responses over USB before sending a movement command.
"""

# the backend serves live desk data and saves history in the background
# GET desk routes read live data; POST height runs the shared movement workflow.

from .read_models import Catalogue, LiveDesk, ReadingHistory, CommandHistory, IncidentHistory
import logging
import math
import os
import threading
import time
from .pico_warning import run_pico_warning
from .Data import group_operation_repository
from .Data.desk_incident_repository import list_incidents
from contextlib import ExitStack, asynccontextmanager

from datetime import datetime
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from .Data.desk_api_client import DeskAPIError, get_desk, get_desk_ids
from .config import FRONTEND_PORT, get_simulator_config
from .Domain.desk_workflow import DeskWorkflow, WorkflowError
from .Domain.desk_faults import classify_faults
from .Data.database import DatabaseError, acquire_backend_owner
from .Data.desk_command_repository import desk_exists
from .Data.desk_history_repository import get_desk_readings, get_desk_commands, list_stored_desks
from .Domain.group_operations import DeskBusyError, GroupOperationError, GroupOperationService, GroupOperationSettings, WARNING_STATES
from .group_operations_api import get_group_service, router as group_operations_router
from .movement_api import HeightRequest, HeightResponse
from .cleaning_schedules_api import router as cleaning_schedules_router
from .review_api import router as review_router
from .Domain.cleaning_scheduler import CleaningScheduler
from .Data.cleaning_schedule_repository import mark_interrupted_runs


logger = logging.getLogger(__name__)
DEFAULT_HISTORY_INTERVAL = 60


def _collect_history(stop_event, interval):
    # save readings without waiting for someone to open the dashboard
    base_url, api_key = get_simulator_config()
    workflow = DeskWorkflow(base_url, api_key)

    while not stop_event.is_set():
        try:
            report = workflow.sync_all()
            for item in report.items:
                if item.error:
                    logger.warning("desk %s history failed: %s", item.desk_id, item.error)
            logger.info("desk history saved %s readings; %s failed", report.saved, report.failed)
        except WorkflowError as error:
            logger.warning("desk history collection failed: %s", error)
        except Exception:
            logger.exception("desk history collection failed unexpectedly")
        stop_event.wait(interval)


def _run_cleaning_scheduler(group_service, stop_event, state):
    """Check cleaning schedules every five seconds."""

    scheduler = CleaningScheduler()

    while not stop_event.is_set():
        try:
            scheduler.tick(group_service)
            state.scheduler_status = "running" if group_service.movement_ready else "failed"
        except Exception:
            state.scheduler_status = "failed"
            logger.exception("Cleaning scheduler failed")

        stop_event.wait(5)

@asynccontextmanager
async def lifespan(_app):
    database_configured = bool(os.environ.get("DATABASE_URL", "").strip())
    configured = os.environ.get("CLEANING_SCHEDULER_ENABLED") == "1"
    settings = GroupOperationSettings.from_env()
    if configured and not database_configured:
        raise RuntimeError("DATABASE_URL is required for the cleaning scheduler")
    interval = float(os.environ.get("DESK_HISTORY_INTERVAL_SECONDS", DEFAULT_HISTORY_INTERVAL)) if database_configured else DEFAULT_HISTORY_INTERVAL
    if not math.isfinite(interval) or interval <= 0:
        raise ValueError("DESK_HISTORY_INTERVAL_SECONDS must be a positive number")

    stop_event = threading.Event()
    service = GroupOperationService(get_movement_workflow, settings, store=group_operation_repository)
    _app.state.group_service = service
    _app.state.scheduler_configured = configured
    _app.state.scheduler_status = "paused"

    with ExitStack() as stack:
        def start_thread(name, target, *args):
            thread = threading.Thread(name=name, target=target, args=args, daemon=True)
            thread.start()
            stack.callback(thread.join)

        owner = None
        if database_configured:
            try:
                owner = acquire_backend_owner()
            except DatabaseError:
                logger.exception("Could not acquire database ownership. Movement is disabled.")
            if owner is not None:
                stack.callback(owner.close)
        try:
            if owner is not None:
                try:
                    service.recover_interrupted()
                    mark_interrupted_runs()
                except DatabaseError:
                    service.disable_movements()
                    logger.exception("Storage recovery failed. Movement is disabled until restart.")
                else:
                    service.start()
                    start_thread("desk_history_collector", _collect_history, stop_event, interval)
                    if port := os.environ.get("DESK_PICO_PORT"):
                        start_thread("pico_warning", run_pico_warning, port, service, stop_event)
                    if configured:
                        _app.state.scheduler_status = "running"
                        start_thread("cleaning_scheduler", _run_cleaning_scheduler, service, stop_event, _app.state)
            if configured and not service.movement_ready:
                _app.state.scheduler_status = "failed"
            yield
        finally:
            stop_event.set()
            service.stop()


app = FastAPI(lifespan=lifespan)
app.include_router(group_operations_router)
app.include_router(cleaning_schedules_router)
app.include_router(review_router)


def get_movement_workflow():
    """Provide the same workflow used by the CLI; replaceable in API tests."""
    return DeskWorkflow(*get_simulator_config())


@app.post("/api/desks/{desk_id}/height", response_model=HeightResponse)
def request_desk_height(
    desk_id: str,
    request: HeightRequest,
    wait_s: float = Query(default=0, ge=0, allow_inf_nan=False),
    workflow: DeskWorkflow = Depends(get_movement_workflow),
    groups: GroupOperationService = Depends(get_group_service),
):
    """Request one movement. Acceptance does not mean movement has completed.

    Attempted commands return 200 with accepted, failed (rejected), or unknown
    status, including any separate storage/follow-up failure. Never auto-retry.
    """
    try:
        # A desk that is part of a group movement cannot also take a single command.
        with groups.reserve_single(desk_id):
            options = {"recover_collision": True} if request.recover_collision else {}
            result = workflow.request_height(desk_id, request.target_position_mm, wait_s=wait_s, **options)
    except DeskBusyError as error:
        raise HTTPException(status_code=409, detail=error.detail) from None
    except GroupOperationError as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
    except WorkflowError as error:
        errors = {
            "recovery_unavailable": (409, "Recovery requires a stationary desk with only a collision fault and a target within 10 mm of its current height. Refresh the desk before trying again. Nothing was sent."),
            "invalid_input": (422, "Invalid desk identifier or height. Nothing was sent."),
            "desk_not_found": (404, "Desk not found or unavailable. Nothing was sent."),
            "desk_fault": (409, "The desk reports a current fault. Nothing was sent."),
            "desk_uncertain": (409, "The desk state is uncertain. Nothing was sent."),
            "simulator_unavailable": (502, "Could not verify the desk with the simulator. Nothing was sent."),
            "unavailable": (503, "Movement configuration or database is unavailable. Nothing was sent."),
        }
        status_code, message = errors[error.reason]
        raise HTTPException(status_code=status_code, detail=message) from None
    return HeightResponse.from_result(result)

# Let the React development servers call this backend from another origin.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        f"http://localhost:{FRONTEND_PORT}",
        f"http://127.0.0.1:{FRONTEND_PORT}",
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)


# This only confirms the HTTP server is up; it does not contact the simulator or DB.
@app.get("/api/health")
def get_health():
    return {"status": "ok"}


def get_api_config():
    base_url, api_key = get_simulator_config()
    if not api_key:
        raise HTTPException(status_code=503, detail="Simulator API key is not configured")
    return base_url, api_key


# Flatten config/state into the fields React expects; see docs/backend-api-contract.md.
def format_desk(desk_record):
    """Convert simulator data to the backend API format"""

    config = desk_record["config"]
    state = desk_record["state"]
    health = classify_faults(state)

    return {
        "desk_id": desk_record["desk_id"],
        "name": config["name"],
        "position_mm": state["position_mm"],
        "speed_mms": state["speed_mms"],
        "status": state["status"],
        "is_anti_collision": state["isAntiCollision"],
        "is_position_lost": state["isPositionLost"],
        "is_overload_protection_up": state["isOverloadProtectionUp"],
        "is_overload_protection_down": state["isOverloadProtectionDown"],
        "health": health.classification,
        "fault_codes": list(health.faults),
        "last_errors": desk_record["lastErrors"],
    }


@app.get("/api/stored-desks", response_model=Catalogue)
def stored_desk_catalogue():
    """PostgreSQL identities and last saved timestamps for the offline history picker."""
    try:
        return {"desks": list_stored_desks()}
    except DatabaseError:
        raise HTTPException(503, "Database unavailable while loading stored desks") from None


@app.get("/api/desks", response_model=list[LiveDesk])
def list_desks():
    """Return the current state of all available desks"""

    base_url, api_key = get_api_config()
    try:
        # The simulator lists IDs first; fetch each desk to build the frontend list.
        deadline = time.monotonic() + 4
        desk_ids = get_desk_ids(base_url, api_key, timeout=4)

        desks = []
        for desk_id in desk_ids:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise DeskAPIError("Live desk list exceeded the refresh deadline")
            desk_record = get_desk(base_url, api_key, desk_id, timeout=remaining)
            desks.append(format_desk(desk_record))

        return desks

    except DeskAPIError as error:
        # Fail the whole list if any read fails, rather than return an incomplete success.
        raise HTTPException(status_code=502, detail=str(error)) from error


@app.get("/api/desks/{desk_id}", response_model=LiveDesk)
def get_desk_state(desk_id: str):
    """Return the current state of a specific desk"""

    base_url, api_key = get_api_config()
    try:
        desk_record = get_desk(base_url, api_key, desk_id)
        return format_desk(desk_record)

    except DeskAPIError as error:
        # A missing desk is different from an unavailable simulator.
        if error.status_code == 404:
            raise HTTPException(status_code=404, detail=f"Desk {desk_id} not found") from error
        raise HTTPException(status_code=502, detail=str(error)) from error

def validate_history_window(start, end):
    if start is not None and start.utcoffset() is None:
        raise HTTPException(status_code=422, detail="start must be timezone-aware")
    if end is not None and end.utcoffset() is None:
        raise HTTPException(status_code=422, detail="end must be timezone-aware")

    if start is not None and end is not None and start > end:
        raise HTTPException(status_code=422, detail="start must be before end")


@app.get("/api/desks/{desk_id}/history", response_model=ReadingHistory)
def get_desk_history(
    desk_id: str,
    start: datetime | None = Query(
        default=None,
    ),
    end: datetime | None = Query(
        default=None,
    ),
    limit: int = Query(
        default=50,
        ge=1,
        le=1000,
    ),
):
    """Return saved readings for a desk, from PostgreSQL"""
    validate_history_window(start, end)
    try:
        if not desk_exists(desk_id):
            raise HTTPException(status_code=404, detail=f"Desk {desk_id} not found")
        readings = get_desk_readings(desk_id, start=start, end=end, limit=limit)

    except DatabaseError:
        logger.exception("database error while fetching desk history")
        raise HTTPException(status_code=503, detail="Database error while fetching desk history") from None
    return{
        "desk_id": desk_id,
        "readings": readings,
    }


@app.get("/api/desks/{desk_id}/commands", response_model=CommandHistory)
def get_desk_command_history(
    desk_id: str,
    start: datetime | None = Query(
        default=None,
    ),
    end: datetime | None = Query(
        default=None,
    ),
    limit: int = Query(
        default=50,
        ge=1,
        le=1000,
    ),
):
    """Return saved command history for a desk, from PostgreSQL"""
    validate_history_window(start, end)
    try:
        if not desk_exists(desk_id):
            raise HTTPException(status_code=404, detail=f"Desk {desk_id} not found")
        commands = get_desk_commands(desk_id, start=start, end=end, limit=limit)

    except DatabaseError:
        logger.exception("database error while fetching desk command history")
        raise HTTPException(status_code=503, detail="Database error while fetching desk command history") from None
    return{
        "desk_id": desk_id,
        "commands": commands,
    }


@app.get("/api/desk-incidents", response_model=IncidentHistory)
def get_desk_incidents(
    desk_id: str | None = None,
    operation_id: str | None = None,
    active: bool | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=100_000),
):
    """Return saved desk incidents, newest first."""

    try:
        incidents = list_incidents(
            desk_id,
            operation_id,
            active,
            limit + 1,
            offset,
        )
    except DatabaseError:
        logger.exception(
            "Database error while fetching desk incidents"
        )
        raise HTTPException(
            status_code=503,
            detail="Database error while fetching desk incidents",
        ) from None

    return {
        "incidents": incidents[:limit],
        "limit": limit,
        "offset": offset,
        "next_offset": (
            offset + limit
            if len(incidents) > limit
            else None
        ),
    }
