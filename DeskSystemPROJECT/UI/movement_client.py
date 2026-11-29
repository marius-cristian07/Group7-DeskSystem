"""Submit CLI movement through the same local reservation owner as the dashboard."""
from http.client import HTTPConnection, HTTPException
import json
from urllib.parse import quote

from ..config import BACKEND_PORT
from ..Domain.desk_workflow import DeskReading, MoveResult, WorkflowError, validate_movement


class LocalMovementClient:
    def request_height(self, desk_id, target_mm, wait_s=0):
        validate_movement(desk_id, target_mm)
        connection = HTTPConnection("127.0.0.1", BACKEND_PORT, timeout=30 + wait_s)
        try:
            connection.request("POST", f"/api/desks/{quote(desk_id, safe='')}/height?wait_s={wait_s}",
                               json.dumps({"target_position_mm": target_mm}), {"Content-Type": "application/json"})
            response = connection.getresponse()
            data = json.loads(response.read())
            if response.status != 200:
                if response.status < 500 or response.status in (502, 503):
                    raise WorkflowError(str(data.get("detail", "Movement refused by backend.")))
                raise ValueError("unexpected server error")
            reading = None
            if data["reading_id"] is not None:
                reading = DeskReading(desk_id, data["desk_name"], data["last_position_mm"], data["last_speed_mms"],
                                      data["last_status"], data["reading_id"])
            return MoveResult(desk_id, target_mm, data["status"], accepted_mm=data["accepted_position_mm"],
                              command_id=data["command_id"], error=data["error"], record_error=data["recording_error"],
                              reading=reading, reading_error=data["follow_up_error"], outcome=data["movement_outcome"],
                              fault_codes=tuple(data["fault_codes"]))
        except ConnectionRefusedError:
            raise WorkflowError("Start the local backend before using move. Nothing was sent.") from None
        except (OSError, HTTPException, ValueError, KeyError, TypeError, OverflowError):
            return MoveResult(desk_id, target_mm, "unknown", error="The backend response could not be confirmed.")
        finally:
            connection.close()
