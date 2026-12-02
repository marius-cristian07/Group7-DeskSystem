"""One live office snapshot for every browser and the posture collector."""

import logging
import threading
import time
from datetime import datetime, timezone

from . import workplace
from .config import get_simulator_config
from .Data import desk_api_client, desk_repository
from .Data.database import transaction
from .Data.desk_history_repository import list_stored_desks
from .Domain.desk_faults import classify_faults

log = logging.getLogger(__name__)


def format_desk(record):
    state = record["state"]
    health = classify_faults(state)
    return {
        "desk_id": record["desk_id"],
        "name": record["config"]["name"],
        "position_mm": state["position_mm"],
        "speed_mms": state["speed_mms"],
        "status": state["status"],
        "is_anti_collision": state["isAntiCollision"],
        "is_position_lost": state["isPositionLost"],
        "is_overload_protection_up": state["isOverloadProtectionUp"],
        "is_overload_protection_down": state["isOverloadProtectionDown"],
        "health": health.classification,
        "fault_codes": list(health.faults),
        "last_errors": record["lastErrors"],
    }


def record_outage(desk_id):
    with transaction() as cur:
        cur.execute(
            """INSERT INTO desk_incidents(desk_id,fault_category,first_reading_id,last_reading_id)
                       SELECT desk_id,'unavailable',reading_id,reading_id FROM desk_readings
                       WHERE desk_id=%s ORDER BY reading_id DESC LIMIT 1
                       ON CONFLICT (desk_id,fault_category) WHERE cleared_at IS NULL
                       DO UPDATE SET last_seen_at=now()""",
            (desk_id,),
        )


def cleaning_desks():
    with transaction() as cur:
        cur.execute("""SELECT DISTINCT unnest(desk_ids) FROM cleaning_runs
                       WHERE kind='cleaning' AND status IN ('raising','cleaning','returning')""")
        return {row[0] for row in cur.fetchall()}


class Fleet:
    def __init__(self):
        self._rows = {}
        self._lock = threading.Lock()
        self._poll = threading.Lock()
        self._last_save = {}
        self._initialized = False

    def snapshot(self):
        with self._lock:
            rows = [dict(row) for row in self._rows.values()]
        now = datetime.now(timezone.utc)
        for row in rows:
            if (
                row["online"]
                and (now - row["last_seen_at"]).total_seconds() > workplace.FRESH_SECONDS
            ):
                row.update(
                    online=False,
                    availability="stale",
                    health="unavailable",
                    status="Stale",
                    posture="unknown",
                )
        return sorted(rows, key=lambda row: (row["name"], row["desk_id"]))

    def refresh(self, history_interval=60, persist=True):
        with self._poll:
            self._refresh(history_interval, persist)

    def _refresh(self, history_interval, persist):
        base, key = get_simulator_config()
        previous = {row["desk_id"]: row for row in self.snapshot()}
        if persist and not self._initialized:
            for saved in list_stored_desks():
                previous.setdefault(
                    saved["desk_id"],
                    dict(
                        name=saved["name"],
                        desk_id=saved["desk_id"],
                        last_seen_at=saved["last_reading_at"],
                        online=False,
                    ),
                )
        try:
            available = set(desk_api_client.get_desk_ids(base, key))
            reachable = True
        except desk_api_client.DeskAPIError:
            if not previous:
                raise
            available = set()
            reachable = False
        cleaning = cleaning_desks() if persist else set()
        result = {}
        for desk_id in sorted(previous.keys() | available):
            before = previous.get(desk_id, {})
            record = None
            if desk_id in available:
                try:
                    record = desk_api_client.get_desk(base, key, desk_id)
                except desk_api_client.DeskAPIError:
                    pass
            if record:
                row = format_desk(record)
                row.update(
                    online=True, availability="online", last_seen_at=datetime.now(timezone.utc)
                )
                signature = (
                    row["health"],
                    tuple(row["fault_codes"]),
                    record["usage"]["activationsCounter"],
                    # Save the settled height as soon as the desk stops.
                    row["position_mm"] if row["speed_mms"] == 0 else None,
                )
                last_save, last_signature = self._last_save.get(desk_id, (0, None))
                if persist and (
                    not before.get("online")
                    or time.monotonic() - last_save >= history_interval
                    or signature != last_signature
                ):
                    desk_repository.save_desk(record)
                    self._last_save[desk_id] = (time.monotonic(), signature)
            else:
                row = dict(
                    before,
                    desk_id=desk_id,
                    name=before.get("name", desk_id),
                    online=False,
                    availability="offline" if reachable else "stale",
                    last_seen_at=before.get("last_seen_at"),
                    status="Offline" if reachable else "Stale",
                    health="unavailable",
                    fault_codes=["unavailable"],
                    position_mm=before.get("position_mm"),
                    speed_mms=None,
                    last_errors=before.get("last_errors", []),
                )
                if (
                    persist
                    and reachable
                    and (before.get("availability") != "offline" or not self._initialized)
                ):
                    record_outage(desk_id)
            if persist:
                row["posture"] = workplace.observe(
                    desk_id, record["state"] if record else None, cleaning=desk_id in cleaning
                )
            else:
                row["posture"] = workplace.infer_posture(
                    record["state"] if record else None, 740, 1100
                )
            result[desk_id] = row
        with self._lock:
            self._rows = result
            self._initialized = True

    def collect(self, stop, history_interval):
        while not stop.is_set():
            try:
                self.refresh(history_interval)
            except Exception:
                log.exception("Office readings unavailable")
            stop.wait(1)
