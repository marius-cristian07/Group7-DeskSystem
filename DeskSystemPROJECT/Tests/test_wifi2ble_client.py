import copy
import json
import logging
import traceback

import httpx
import pytest

from DeskSystemPROJECT.Data.wifi2ble_client import Wifi2BleClient
from DeskSystemPROJECT.Domain.errors import (
    DeskNotFound,
    GatewayOutcomeUnknown,
    GatewayRejected,
    GatewayUnavailable,
    Invalid,
)
from DeskSystemPROJECT.Domain.models import ErrorEntry

KEY = "Sup3rSecretKey"
DESK_ID = "cd:fb:1a:53:fb:e6"
DESKS_PATH = f"/api/v2/{KEY}/desks"
DESK_BODY = {
    "config": {"name": "DESK 4486", "manufacturer": "Desk-O-Matic Co."},
    "state": {
        "position_mm": 680, "speed_mms": 0, "status": "Normal", "isPositionLost": False,
        "isOverloadProtectionUp": False, "isOverloadProtectionDown": False, "isAntiCollision": False,
    },
    "usage": {"activationsCounter": 25, "sitStandCounter": 1},
    "lastErrors": [{"time_s": 120, "errorCode": 93}],
}


class Recorder:
    """MockTransport handler that answers from a function and keeps every request."""

    def __init__(self, answer):
        self.answer = answer
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.answer(request)


def client_with(answer, key: str = KEY) -> tuple[Wifi2BleClient, Recorder]:
    recorder = Recorder(answer)
    return Wifi2BleClient("http://simulator:8000/", key, transport=httpx.MockTransport(recorder)), recorder


def respond(status: int = 200, body=None, content: bytes | None = None):
    def answer(request):
        if content is not None:
            return httpx.Response(status, content=content)
        return httpx.Response(status, json=body)
    return answer


def raise_(error_type):
    def answer(request):
        raise error_type("failed while talking to " + str(request.url), request=request)
    return answer


def desk_with(section: str | None, key: str, value):
    body = copy.deepcopy(DESK_BODY)
    target = body if section is None else body[section]
    target[key] = value
    return body


# --- reads ------------------------------------------------------------------------------------

def test_lists_desk_ids_from_the_right_path():
    client, recorder = client_with(respond(body=[DESK_ID, "ee:62:5b:b8:73:1d"]))
    assert client.list_desk_ids() == [DESK_ID, "ee:62:5b:b8:73:1d"]
    assert recorder.requests[0].url.raw_path == DESKS_PATH.encode()


def test_reads_a_desk_into_a_snapshot():
    client, recorder = client_with(respond(body=DESK_BODY))
    snapshot = client.get_desk(DESK_ID)
    assert recorder.requests[0].url.raw_path == f"{DESKS_PATH}/{DESK_ID}".encode()
    assert snapshot.desk_id == DESK_ID
    assert snapshot.name == "DESK 4486"
    assert snapshot.height_mm == 680
    assert snapshot.status == "Normal"
    assert snapshot.is_anti_collision is False
    assert snapshot.activations_counter == 25
    assert snapshot.last_errors == (ErrorEntry(120, 93),)


def test_key_and_desk_id_are_quoted_as_single_segments():
    client, recorder = client_with(respond(body=DESK_BODY), key="a/b?c")
    client.get_desk("x/../y")
    assert recorder.requests[0].url.raw_path == b"/api/v2/a%2Fb%3Fc/desks/x%2F..%2Fy"


@pytest.mark.parametrize("error_type", [httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout])
def test_get_without_answer_is_unavailable(error_type):
    client, _ = client_with(raise_(error_type))
    with pytest.raises(GatewayUnavailable):
        client.list_desk_ids()
    with pytest.raises(GatewayUnavailable):
        client.get_desk(DESK_ID)


def test_desk_404_is_desk_not_found():
    client, _ = client_with(respond(404, {"error": "Desk not found"}))
    with pytest.raises(DeskNotFound):
        client.get_desk(DESK_ID)


def test_list_404_is_unavailable_not_a_missing_desk():
    client, _ = client_with(respond(404, {"error": "Invalid endpoint"}))
    with pytest.raises(GatewayUnavailable):
        client.list_desk_ids()


@pytest.mark.parametrize("status", [400, 401, 405, 500, 503])
def test_other_get_status_is_unavailable(status):
    client, _ = client_with(respond(status, {"error": "x"}))
    with pytest.raises(GatewayUnavailable):
        client.get_desk(DESK_ID)
    with pytest.raises(GatewayUnavailable):
        client.list_desk_ids()


def test_get_bad_json_is_unavailable():
    client, _ = client_with(respond(content=b"<html>nope"))
    with pytest.raises(GatewayUnavailable):
        client.get_desk(DESK_ID)


@pytest.mark.parametrize("body", [{"desks": []}, [DESK_ID, 7], [True], "abc", None])
def test_bad_desk_list_is_unavailable(body):
    client, _ = client_with(respond(body=body))
    with pytest.raises(GatewayUnavailable):
        client.list_desk_ids()


@pytest.mark.parametrize(
    "body",
    [
        desk_with("state", "position_mm", True),  # bool is not an int
        desk_with("state", "position_mm", 680.5),
        desk_with("state", "speed_mms", "0"),
        desk_with("state", "isAntiCollision", 0),  # int is not a bool
        desk_with("state", "status", None),
        desk_with("config", "name", 4486),
        desk_with("usage", "activationsCounter", -1),
        desk_with("usage", "sitStandCounter", False),
        desk_with(None, "lastErrors", [{"time_s": 120}]),
        desk_with(None, "lastErrors", [{"time_s": True, "errorCode": 93}]),
        desk_with(None, "lastErrors", ["93"]),
        desk_with(None, "lastErrors", None),
        desk_with(None, "state", []),
        {k: v for k, v in DESK_BODY.items() if k != "usage"},
        [DESK_BODY],
    ],
)
def test_desk_with_wrong_shape_or_types_is_unavailable(body):
    client, _ = client_with(respond(body=body))
    with pytest.raises(GatewayUnavailable):
        client.get_desk(DESK_ID)


def test_desk_requests_use_a_3_second_timeout():
    client, recorder = client_with(respond(body=DESK_BODY))
    client.get_desk(DESK_ID)
    assert recorder.requests[0].extensions["timeout"] == {"connect": 3, "read": 3, "write": 3, "pool": 3}


# --- set_target -------------------------------------------------------------------------------

def test_set_target_sends_one_put_and_returns_the_accepted_value():
    client, recorder = client_with(respond(body={"position_mm": 1320}))
    assert client.set_target(DESK_ID, 5000) == 1320
    [request] = recorder.requests
    assert request.method == "PUT"
    assert request.url.raw_path == f"{DESKS_PATH}/{DESK_ID}/state".encode()
    assert json.loads(request.content) == {"position_mm": 5000}


@pytest.mark.parametrize("height", [700.5, "700", True, None])
def test_set_target_refuses_non_integers_without_sending(height):
    client, recorder = client_with(respond(body={"position_mm": 700}))
    with pytest.raises(Invalid):
        client.set_target(DESK_ID, height)
    assert recorder.requests == []


@pytest.mark.parametrize("status", [400, 401, 404, 405])
def test_set_target_4xx_is_rejected(status):
    client, _ = client_with(respond(status, {"error": "x"}))
    with pytest.raises(GatewayRejected):
        client.set_target(DESK_ID, 1000)


@pytest.mark.parametrize(
    "error_type", [httpx.ReadTimeout, httpx.WriteTimeout, httpx.ReadError, httpx.RemoteProtocolError]
)
def test_set_target_lost_after_sending_is_outcome_unknown_and_not_retried(error_type):
    client, recorder = client_with(raise_(error_type))
    with pytest.raises(GatewayOutcomeUnknown):
        client.set_target(DESK_ID, 1000)
    assert len(recorder.requests) == 1


@pytest.mark.parametrize("status", [500, 503])
def test_set_target_5xx_is_outcome_unknown(status):
    client, recorder = client_with(respond(status, {"error": "x"}))
    with pytest.raises(GatewayOutcomeUnknown):
        client.set_target(DESK_ID, 1000)
    assert len(recorder.requests) == 1


@pytest.mark.parametrize(
    "answer",
    [
        respond(content=b"not json"),
        respond(body={}),
        respond(body={"position_mm": True}),
        respond(body={"position_mm": 700.5}),
        respond(body=[1000]),
    ],
)
def test_set_target_malformed_200_is_outcome_unknown(answer):
    client, _ = client_with(answer)
    with pytest.raises(GatewayOutcomeUnknown):
        client.set_target(DESK_ID, 1000)


@pytest.mark.parametrize("error_type", [httpx.ConnectError, httpx.ConnectTimeout])
def test_set_target_connect_error_is_unavailable_and_not_retried(error_type):
    client, recorder = client_with(raise_(error_type))
    with pytest.raises(GatewayUnavailable):
        client.set_target(DESK_ID, 1000)
    assert len(recorder.requests) == 1


def test_stop_desk_puts_the_current_height():
    def answer(request):
        if request.method == "GET":
            return httpx.Response(200, json=desk_with("state", "position_mm", 912))
        return httpx.Response(200, json={"position_mm": 912})

    client, recorder = client_with(answer)
    assert client.stop_desk(DESK_ID) == 912
    assert [r.method for r in recorder.requests] == ["GET", "PUT"]
    assert json.loads(recorder.requests[1].content) == {"position_mm": 912}


# --- ping -------------------------------------------------------------------------------------

def test_ping_uses_the_2_second_health_limit():
    client, recorder = client_with(respond(body=[DESK_ID]))
    assert client.ping() is True
    assert recorder.requests[0].extensions["timeout"] == {"connect": 2, "read": 2, "write": 2, "pool": 2}


@pytest.mark.parametrize("answer", [raise_(httpx.ConnectError), respond(401, {"error": "x"}), respond(body={})])
def test_ping_false_when_simulator_is_not_healthy(answer):
    client, _ = client_with(answer)
    assert client.ping() is False


# --- the key never leaks ----------------------------------------------------------------------

FAILURES = [
    ("list", raise_(httpx.ConnectError)),
    ("list", raise_(httpx.ReadTimeout)),
    ("list", respond(401, {"error": "Unauthorized"})),
    ("desk", respond(404, {"error": "Desk not found"})),
    ("desk", respond(500, {"error": "x"})),
    ("desk", respond(content=b"garbage")),
    ("desk", respond(body=desk_with("state", "position_mm", True))),
    ("put", raise_(httpx.ConnectError)),
    ("put", raise_(httpx.ReadTimeout)),
    ("put", respond(404, {"error": "x"})),
    ("put", respond(500, {"error": "x"})),
    ("put", respond(content=b"garbage")),
]


@pytest.mark.parametrize("call, answer", FAILURES)
def test_key_absent_from_exceptions_and_logs(call, answer, caplog):
    caplog.set_level(logging.DEBUG)
    client, _ = client_with(answer)
    action = {
        "list": client.list_desk_ids,
        "desk": lambda: client.get_desk(DESK_ID),
        "put": lambda: client.set_target(DESK_ID, 1000),
    }[call]
    with pytest.raises(Exception) as caught:
        action()
    error = caught.value
    printed = "".join(traceback.format_exception(error))
    assert KEY not in str(error)
    assert KEY not in repr(error)
    assert KEY not in printed
    assert "simulator:8000" not in printed
    assert KEY not in caplog.text


def test_key_absent_from_logs_of_successful_requests_and_failed_ping(caplog):
    caplog.set_level(logging.DEBUG)
    client, _ = client_with(respond(body=[DESK_ID]))
    client.list_desk_ids()
    failing, _ = client_with(raise_(httpx.ConnectError))
    failing.ping()
    assert KEY not in caplog.text
    assert logging.getLogger("httpx").level == logging.WARNING
    assert logging.getLogger("httpcore").level == logging.WARNING
