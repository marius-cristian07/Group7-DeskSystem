"""One USB owner for physical movement warnings and desk-user reminders."""

import logging
import threading
import time

import serial
from serial.tools import list_ports

from .Domain.group_operations import GroupOperationError, WARNING_STATES

logger = logging.getLogger(__name__)
_connected = threading.Event()


def pico_status():
    return {"connected": _connected.is_set()}


def pico_command(port, command, operation_id=""):
    port.write((f"{command} {operation_id}".strip() + "\n").encode("ascii"))
    deadline = time.monotonic() + 1
    while time.monotonic() < deadline:
        line = port.read_until(b"\n", 128)
        if not line.endswith(b"\n"):
            continue
        reply = line.decode("ascii", errors="replace").split()
        if command in ("STOP", "PING") and reply == ["IDLE"]:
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
            command = "FINISH" if movement.seconds_remaining == 0 else "POLL"
    finally:
        if service.get(operation_id).state in WARNING_STATES:
            service.cancel(operation_id)


def _serve_port(port, service, stop_event, workplace):
    port.reset_input_buffer()
    pico_command(port, "STOP")
    pico_command(port, "PING")
    _connected.set()
    next_lookup = 0
    reminder = None
    while not stop_event.is_set():
        movement = next((op for op in service.active_warnings() if "pico" in op.required_channels), None)
        if movement is not None:
            warn_before_movement(port, service, movement.operation_id, stop_event)
            pico_command(port, "STOP")
            reminder = None
            next_lookup = time.monotonic() + 2
        else:
            now = time.monotonic()
            if now >= next_lookup:
                try:
                    current = workplace.next_reminder()
                except Exception:
                    logger.exception("Could not read the active user reminder")
                    current = None
                if current != reminder:
                    pico_command(port, "STOP")
                    reminder = current
                if not reminder:
                    pico_command(port, "PING")
                next_lookup = time.monotonic() + 2
            if reminder:
                reply = pico_command(port, "REMIND", reminder)
                if reply in ("ACK", "SNOOZE"):
                    action = "acknowledge" if reply == "ACK" else "snooze"
                    try:
                        workplace.handle_reminder(reminder, action)
                    except Exception:
                        logger.exception("Could not save the user's reminder response")
                    pico_command(port, "STOP")
                    reminder = None
                elif reply != "REMINDING":
                    raise serial.SerialException("Pico lost the current reminder")
        stop_event.wait(0.1)


def _discover_port():
    ports = [p.device for p in list_ports.comports() if (p.vid, p.pid) == (0x2E8A, 0x000A)]
    return ports[0] if len(ports) == 1 else None


def run_pico_warning(port_name, service, stop_event):
    from . import workplace

    while not stop_event.is_set():
        try:
            selected_port = port_name or _discover_port()
            if selected_port is None:
                stop_event.wait(2)
                continue
            with serial.Serial(selected_port, 115200, timeout=0.15, write_timeout=0.5) as port:
                try:
                    _serve_port(port, service, stop_event, workplace)
                finally:
                    _connected.clear()
        except (OSError, GroupOperationError) as error:
            logger.warning("Pico on %s: %s", port_name, error)
            stop_event.wait(2)
