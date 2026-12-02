"""
Edited by : Edris Fiazi
Edited on : 19.11.2026
Purpose   : KAN-30 Read the Pico's warning and button responses over USB before sending a movement command.
"""

# the backend serves live desk data and saves history in the background
# GET desk routes read live data; POST height runs the shared movement workflow.

import logging
import math
import os
import threading
from fastapi.responses import JSONResponse
from .accounts import admin, desk_access
from .Data.migrations import migrate
from .fleet import Fleet
from .pico_bridge import run_pico_warning, pico_status
from .workplace_api import router as workplace_router
from .Data import group_operation_repository
from .Data.desk_incident_repository import list_incidents
from contextlib import asynccontextmanager

from datetime import datetime
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from .config import FRONTEND_PORT, get_simulator_config
from .Domain.desk_workflow import DeskWorkflow, WorkflowError
from .Data.database import DatabaseError, transaction
from .Data.desk_identity import desk_exists
from .Data.desk_history_repository import get_desk_readings, list_stored_desks
from .Domain.group_operations import DeskBusyError, GroupOperationService, GroupOperationSettings
from .group_operations_api import get_group_service, router as group_operations_router
from .movement_api import HeightRequest, HeightResponse
from .cleaning_schedules_api import router as cleaning_schedules_router
from .review_api import router as review_router
from .Domain.cleaning_scheduler import CleaningScheduler
from .Data.cleaning_schedule_repository import mark_interrupted_runs


logger = logging.getLogger(__name__)
DEFAULT_HISTORY_INTERVAL = 60


def _run_cleaning_scheduler(group_service, stop_event, state):
    """Check cleaning schedules every five seconds."""

    scheduler = CleaningScheduler()

    while not stop_event.is_set():
        try:
            scheduler.tick(group_service)
            state.scheduler_ready = True
        except Exception:
            state.scheduler_ready = False
            logger.exception("Cleaning scheduler failed")

        stop_event.wait(5)

@asynccontextmanager
async def lifespan(app):
    stop = threading.Event()
    fleet = Fleet()
    service = GroupOperationService(get_movement_workflow, GroupOperationSettings.from_env(),
                                    store=group_operation_repository)
    app.state.fleet = fleet
    app.state.group_service = service
    app.state.database_ready = False
    app.state.scheduler_ready = False
    threads = []

    def start(name, target, *args):
        thread = threading.Thread(name=name, target=target, args=args, daemon=True)
        thread.start()
        threads.append(thread)

    try:
        if os.environ.get("DATABASE_URL", "").strip():
            interval = float(os.environ.get("DESK_HISTORY_INTERVAL_SECONDS", DEFAULT_HISTORY_INTERVAL))
            if not math.isfinite(interval) or interval <= 0:
                raise ValueError("DESK_HISTORY_INTERVAL_SECONDS must be positive")
            migrate()
            service.recover_interrupted()
            mark_interrupted_runs()
            service.start()
            app.state.database_ready = True
            start("office_readings", fleet.collect, stop, interval)
            start("usb_pico", run_pico_warning, os.environ.get("DESK_PICO_PORT"), service, stop)
            if os.environ.get("CLEANING_SCHEDULER_ENABLED", "1") != "0":
                start("cleaning_schedules", _run_cleaning_scheduler, service, stop, app.state)
                app.state.scheduler_ready = True
        yield
    finally:
        stop.set()
        for thread in threads:
            thread.join(timeout=6)
        service.stop()


app = FastAPI(lifespan=lifespan)
app.include_router(workplace_router)
for manager_router in (group_operations_router, cleaning_schedules_router, review_router):
    app.include_router(manager_router, dependencies=[Depends(admin)])


@app.exception_handler(DatabaseError)
async def database_unavailable(request, exc):
    logger.error("Database operation failed on %s", request.url.path)
    return JSONResponse(status_code=503, content={"detail": "The office database is unavailable."})


def get_movement_workflow():
    """Provide the same workflow used by the CLI; replaceable in API tests."""
    return DeskWorkflow(*get_simulator_config())


@app.post("/api/desks/{desk_id}/height", response_model=HeightResponse, dependencies=[Depends(desk_access)])
def request_desk_height(
    desk_id: str,
    request: HeightRequest,
    workflow: DeskWorkflow = Depends(get_movement_workflow),
    groups: GroupOperationService = Depends(get_group_service),
):
    """Request one movement. Acceptance does not mean movement has completed.

    Attempted commands return 200 with accepted, failed (rejected), or unknown
    status, including any separate storage/follow-up failure. Never auto-retry.
    """
    try:
        # A desk that is part of a group movement cannot also take a single command.
        result = groups.move_one(desk_id, request.target_position_mm, workflow)
    except DeskBusyError as error:
        raise HTTPException(status_code=409, detail=error.detail) from None
    except WorkflowError as error:
        errors = {
            "invalid_input": (422, "Invalid desk identifier or height. Nothing was sent."),
            "desk_not_found": (404, "Desk not found or unavailable. Nothing was sent."),
            "desk_busy": (409, "Desk is already moving. Nothing was sent."),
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


@app.get("/api/readiness")
def readiness():
    database = app.state.database_ready
    needs_admin = False
    if database:
        try:
            with transaction() as cur:
                cur.execute("SELECT NOT EXISTS(SELECT 1 FROM office_accounts WHERE role='admin')")
                needs_admin = cur.fetchone()[0]
        except DatabaseError:
            database = False
    return {"database": database, "scheduler": database and app.state.scheduler_ready,
            "pico": pico_status(), "needs_admin": needs_admin}


@app.get("/api/stored-desks", dependencies=[Depends(admin)])
def stored_desk_catalogue():
    return {"desks": list_stored_desks()}


def _live_desks():
    rows = app.state.fleet.snapshot()
    reserved = app.state.group_service.reserved_desk_ids()
    for row in rows:
        row["movement_reserved"] = row["desk_id"] in reserved
    return rows


@app.get("/api/desks", dependencies=[Depends(admin)])
def list_desks():
    return _live_desks()


@app.get("/api/desks/{desk_id}", dependencies=[Depends(desk_access)])
def get_desk_state(desk_id: str):
    for desk in _live_desks():
        if desk["desk_id"] == desk_id:
            return desk
    raise HTTPException(404, "Desk not found.")


@app.get("/api/desks/{desk_id}/history", dependencies=[Depends(desk_access)])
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
    if start is not None and start.utcoffset() is None:
        raise HTTPException(status_code=422, detail="start must be timezone-aware")
    if end is not None and end.utcoffset() is None:
        raise HTTPException(status_code=422, detail="end must be timezone-aware")

    if start is not None and end is not None and start > end:
        raise HTTPException(status_code=422, detail="start must be before end")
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


@app.get("/api/desk-incidents", dependencies=[Depends(admin)])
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
            limit,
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
        "incidents": incidents,
        "limit": limit,
        "offset": offset,
        "next_offset": (
            offset + limit
            if len(incidents) == limit
            else None
        ),
    }
