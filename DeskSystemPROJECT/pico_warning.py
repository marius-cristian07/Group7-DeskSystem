"""USB warning, physical cancellation and final button sampling."""
import logging
import time

import serial

from .Domain.group_operations import GroupOperationError, WARNING_STATES

logger = logging.getLogger(__name__)


def pico_command(port, command, operation_id=""):
    message = f"{command} {operation_id}".strip()
    port.write((message + "\n").encode("ascii"))
    deadline = time.monotonic() + 1
    while time.monotonic() < deadline:
        line = port.read_until(b"\n", 128)
        if not line.endswith(b"\n"):
            continue
        reply = line.decode("ascii", errors="replace").split()
        if command == "STOP" and reply == ["IDLE"]:
            return "IDLE"
        if len(reply) == 2 and reply[1] == operation_id:
            return reply[0]
    raise serial.SerialException("No reply from the Pico")


def warn_before_movement(port, service, operation_id, stop_event):
    command = "START"
    try:
        while not stop_event.is_set():
            reply = pico_command(port, command, operation_id)
            if reply == "CANCEL":
                service.cancel(operation_id)
                return
            if command == "FINISH" and reply == "CLEAR":
                service.finish_pico_warning(operation_id)
                return
            if reply != "ACTIVE" or command == "FINISH":
                raise serial.SerialException("Pico lost the current warning")

            service.acknowledge(operation_id, "pico")
            stop_event.wait(0.1)
            movement = service.get(operation_id)
            if movement.state not in WARNING_STATES:
                return
            command = "POLL"
            if movement.seconds_remaining == 0:
                command = "FINISH"
    finally:
        # A USB disconnect or shutdown during the warning cancels this movement.
        if service.get(operation_id).state in WARNING_STATES:
            service.cancel(operation_id)


def run_pico_warning(port_name, service, stop_event):
    while not stop_event.is_set():
        try:
            with serial.Serial(port_name, 115200, timeout=0.15, write_timeout=0.5) as port:
                port.reset_input_buffer()
                pico_command(port, "STOP")
                while not stop_event.is_set():
                    for movement in service.active_warnings():
                        if "pico" in movement.required_channels:
                            warn_before_movement(port, service, movement.operation_id, stop_event)
                            pico_command(port, "STOP")
                            break
                    stop_event.wait(0.1)
        except (OSError, GroupOperationError) as error:
            logger.warning("Pico on %s: %s", port_name, error)
            stop_event.wait(2)
