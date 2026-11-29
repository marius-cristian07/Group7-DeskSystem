# Python client for the WiFi2BLE simulator, used by both the HTTP server and CLI workflows.
# It builds authenticated URLs, sends GET/PUT requests, and checks desk response fields.
# Callers receive validated dictionaries or DeskAPIError; the simulator key stays server-side.

"""
Created by : Edris Fiazi
Created on : 21.10.2026
Purpose    : KAN-5 Retrieve and display current desk data from the WiFi2BLE simulator

Edited by : Edris Fiazi
Edited on : 31.10.2026
Purpose   : KAN-11 Created a method to set the desk height
"""

import json
from datetime import datetime, timezone
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen


class DeskAPIError(Exception):
    """A request or desk data validation failed."""

    def __init__(self, message, status_code=None):
        super().__init__(message)
        self.status_code = status_code


def validate_config(base_url, api_key):
    """Check the API URL and API key before sending a request."""

    if not isinstance(base_url, str) or not base_url.strip():
        raise DeskAPIError("Base URL cannot be empty")

    try:
        parsed_url = urlsplit(base_url)
    except ValueError:
        raise DeskAPIError("Invalid base URL") from None

    if parsed_url.scheme not in ("http", "https") or not parsed_url.netloc:
        raise DeskAPIError("Base URL must be a valid HTTP or HTTPS address")

    if not isinstance(api_key, str) or not api_key.strip():
        raise DeskAPIError("API key cannot be empty")


def _request_json(request, timeout, error_descriptions=None):
    """Share transport handling while keeping simulator URLs out of errors."""
    try:
        with urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except HTTPError as error:
        # The original error contains the key in its URL, so build a safe message.
        description = (error_descriptions or {}).get(error.code, "API request failed")
        raise DeskAPIError(
            f"HTTP {error.code}: {description}", status_code=error.code,
        ) from None
    except (URLError, TimeoutError, OSError, HTTPException):
        raise DeskAPIError("Connection failed or request timed out") from None
    except (ValueError, UnicodeError):
        raise DeskAPIError("API returned invalid JSON") from None


def get_json(url, timeout=5):
    return _request_json(url, timeout, {
        400: "Invalid API request",
        401: "Authentication failed",
        404: "Desk not found or currently unavailable",
    })


def _desks_url(base_url, api_key):
    validate_config(base_url, api_key)
    # The key is one path segment, even if it contains characters such as a slash.
    return f"{base_url.rstrip('/')}/api/v2/{quote(api_key, safe='')}/desks"


def _desk_url(base_url, api_key, desk_id):
    url = _desks_url(base_url, api_key)
    if not isinstance(desk_id, str) or not desk_id.strip():
        raise DeskAPIError("Desk ID cannot be empty")
    return f"{url}/{quote(desk_id, safe=':')}"


def get_desk_ids(base_url, api_key, timeout=5):
    """Retrieve and validate the available desk IDs."""
    url = _desks_url(base_url, api_key)
    desk_ids = get_json(url, timeout)
    if type(desk_ids) is not list or any(type(item) is not str for item in desk_ids):
        raise DeskAPIError("Desk list must be an array of string IDs")
    return desk_ids


def require_field(data, field, expected_type, path, non_negative=False):
    """Reject missing, mistyped or negative contract fields."""
    value = data.get(field)
    # bool is a subclass of int in Python; exact types keep flags out of numbers.
    if type(value) is not expected_type:
        raise DeskAPIError(f"{path}.{field}: expected {expected_type.__name__}")
    if non_negative and value < 0:
        raise DeskAPIError(f"{path}.{field}: expected a non-negative integer")
    return value


def validate_desk(data, desk_id):
    """Validate the documented desk contract and add the requested ID."""
    path = f"Desk {desk_id}"
    if type(data) is not dict:
        raise DeskAPIError(f"{path}: expected an object")
    # Check the nested sections before reading individual fields from them.
    config = require_field(data, "config", dict, path)
    state = require_field(data, "state", dict, path)
    usage = require_field(data, "usage", dict, path)
    errors = require_field(data, "lastErrors", list, path)
    for field in ("name", "manufacturer"):
        require_field(config, field, str, f"{path}.config")
    for field in ("position_mm", "speed_mms"):
        require_field(state, field, int, f"{path}.state")
    require_field(state, "status", str, f"{path}.state")
    for field in (
        "isPositionLost", "isOverloadProtectionUp",
        "isOverloadProtectionDown", "isAntiCollision",
    ):
        require_field(state, field, bool, f"{path}.state")
    for field in ("activationsCounter", "sitStandCounter"):
        require_field(usage, field, int, f"{path}.usage", non_negative=True)
    for index, error in enumerate(errors):
        error_path = f"{path}.lastErrors[{index}]"
        if type(error) is not dict:
            raise DeskAPIError(f"{error_path}: expected an object")
        for field in ("time_s", "errorCode"):
            require_field(error, field, int, error_path, non_negative=True)
    return {
        "desk_id": desk_id, "config": config, "state": state,
        "usage": usage, "lastErrors": errors,
    }


def get_desk(base_url, api_key, desk_id, timeout=5):
    """Retrieve one current desk record through the simulator API."""

    url = _desk_url(base_url, api_key, desk_id)
    observed_at = datetime.now(timezone.utc)
    record = validate_desk(get_json(url, timeout), desk_id)
    record["observed_at"] = observed_at
    return record


def put_json(url, payload, timeout=5):
    request = Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="PUT",
    )
    return _request_json(request, timeout)


def set_desk_height(base_url, api_key, desk_id, height_mm, timeout=5):
    """Request a target height; the simulator moves the desk gradually."""
    url = _desk_url(base_url, api_key, desk_id)
    return put_json(f"{url}/state", {"position_mm": height_mm}, timeout)
