import logging
from typing import Any
from urllib.parse import quote

import httpx

from DeskSystemPROJECT.Domain.errors import (
    DeskNotFound,
    GatewayOutcomeUnknown,
    GatewayRejected,
    GatewayUnavailable,
    Invalid,
)
from DeskSystemPROJECT.Domain.models import DeskSnapshot, ErrorEntry

logger = logging.getLogger(__name__)

# httpx and httpcore log request URLs at INFO and DEBUG, and the URL contains the API key.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

DESK_TIMEOUT_SECONDS = 3
PING_TIMEOUT_SECONDS = 2

# Failures where the request certainly never reached the simulator.
NOT_SENT = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout, httpx.UnsupportedProtocol)


class _BadShape(Exception):
    def __init__(self, path: str) -> None:
        super().__init__(path)
        self.path = path


def _field(data: dict[str, Any], key: str, kind: type, path: str, non_negative: bool = False) -> Any:
    value = data.get(key)
    # Exact type: bool is a subclass of int, and a flag must never pass as a number.
    if type(value) is not kind or (non_negative and value < 0):
        raise _BadShape(f"{path}.{key}")
    return value


def _section(data: Any, key: str) -> dict[str, Any]:
    return _field(data, key, dict, "desk")


def _snapshot(desk_id: str, data: Any) -> DeskSnapshot:
    if type(data) is not dict:
        raise _BadShape("desk")
    config = _section(data, "config")
    state = _section(data, "state")
    usage = _section(data, "usage")
    raw_errors = _field(data, "lastErrors", list, "desk")
    entries = []
    for index, raw in enumerate(raw_errors):
        path = f"desk.lastErrors[{index}]"
        if type(raw) is not dict:
            raise _BadShape(path)
        entries.append(
            ErrorEntry(
                time_s=_field(raw, "time_s", int, path, non_negative=True),
                code=_field(raw, "errorCode", int, path, non_negative=True),
            )
        )
    return DeskSnapshot(
        desk_id=desk_id,
        name=_field(config, "name", str, "desk.config"),
        manufacturer=_field(config, "manufacturer", str, "desk.config"),
        height_mm=_field(state, "position_mm", int, "desk.state"),
        speed_mms=_field(state, "speed_mms", int, "desk.state"),
        status=_field(state, "status", str, "desk.state"),
        is_position_lost=_field(state, "isPositionLost", bool, "desk.state"),
        is_overload_up=_field(state, "isOverloadProtectionUp", bool, "desk.state"),
        is_overload_down=_field(state, "isOverloadProtectionDown", bool, "desk.state"),
        is_anti_collision=_field(state, "isAntiCollision", bool, "desk.state"),
        activations_counter=_field(usage, "activationsCounter", int, "desk.usage", non_negative=True),
        sit_stand_counter=_field(usage, "sitStandCounter", int, "desk.usage", non_negative=True),
        last_errors=tuple(entries),
    )


def _is_id_list(data: Any) -> bool:
    return type(data) is list and all(type(item) is str for item in data)


class Wifi2BleClient:
    """DeskGateway over the WiFi2BLE simulator. No message or log line contains the URL or key."""

    def __init__(self, base_url: str, api_key: str, transport: httpx.BaseTransport | None = None) -> None:
        # The key is a single path segment; quoting keeps a "/" or "?" in it from changing the route.
        self._desks_url = f"{base_url.rstrip('/')}/api/v2/{quote(api_key, safe='')}/desks"
        self._client = httpx.Client(timeout=DESK_TIMEOUT_SECONDS, transport=transport)

    def _desk_url(self, desk_id: str) -> str:
        # The simulator matches the raw path segment and never unquotes it, so ":" stays literal.
        return f"{self._desks_url}/{quote(desk_id, safe=':')}"

    def _get_json(self, url: str, desk_lookup: bool) -> Any:
        try:
            response = self._client.get(url)
        except (httpx.HTTPError, httpx.InvalidURL) as error:
            raise GatewayUnavailable(message=f"Simulator unreachable ({type(error).__name__}).") from None
        if response.status_code == 404 and desk_lookup:
            raise DeskNotFound(message="Desk not found or powered off.")
        if response.status_code != 200:
            raise GatewayUnavailable(message=f"Simulator answered HTTP {response.status_code}.")
        try:
            return response.json()
        except ValueError:
            raise GatewayUnavailable(message="Simulator sent invalid JSON.") from None

    def list_desk_ids(self) -> list[str]:
        data = self._get_json(self._desks_url, desk_lookup=False)
        if not _is_id_list(data):
            raise GatewayUnavailable(message="Simulator sent an invalid desk list.")
        return data

    def get_desk(self, desk_id: str) -> DeskSnapshot:
        data = self._get_json(self._desk_url(desk_id), desk_lookup=True)
        try:
            return _snapshot(desk_id, data)
        except _BadShape as error:
            raise GatewayUnavailable(message=f"Simulator sent an invalid desk ({error.path}).") from None

    def set_target(self, desk_id: str, height_mm: int) -> int:
        # The simulator accepts decimals and clamps silently (F23), so only integers are sent.
        if type(height_mm) is not int:
            raise Invalid("invalid_height", "Target height must be a whole number of millimetres.")
        try:
            # Sent once: a movement command is never retried.
            response = self._client.put(f"{self._desk_url(desk_id)}/state", json={"position_mm": height_mm})
        except NOT_SENT as error:
            raise GatewayUnavailable(message=f"Simulator unreachable ({type(error).__name__}).") from None
        except (httpx.HTTPError, httpx.InvalidURL) as error:
            raise GatewayOutcomeUnknown(
                message=f"No answer after sending the command ({type(error).__name__})."
            ) from None
        if 400 <= response.status_code < 500:
            raise GatewayRejected(message=f"Simulator rejected the command (HTTP {response.status_code}).")
        if response.status_code != 200:
            # The request reached the simulator, so it may have been applied.
            raise GatewayOutcomeUnknown(message=f"Simulator answered HTTP {response.status_code}.")
        try:
            data = response.json()
        except ValueError:
            raise GatewayOutcomeUnknown(message="Simulator sent invalid JSON for the command.") from None
        accepted = data.get("position_mm") if type(data) is dict else None
        if type(accepted) is not int:
            raise GatewayOutcomeUnknown(message="Simulator sent an invalid command answer.")
        return accepted

    def stop_desk(self, desk_id: str) -> int:
        # There is no stop route: hold the desk where it is now.
        return self.set_target(desk_id, self.get_desk(desk_id).height_mm)

    def ping(self) -> bool:
        try:
            response = self._client.get(self._desks_url, timeout=PING_TIMEOUT_SECONDS)
            return response.status_code == 200 and _is_id_list(response.json())
        except Exception as error:
            logger.warning("Simulator health check failed: %s", type(error).__name__)
            return False
