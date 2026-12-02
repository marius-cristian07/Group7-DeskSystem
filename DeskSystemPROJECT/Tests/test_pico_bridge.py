import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from DeskSystemPROJECT import pico_bridge


class PicoBridgeTests(unittest.TestCase):
    def run_until_stopped(self, replies, warnings=None, token=None):
        service = Mock()
        warnings = warnings or [[]]
        service.active_warnings.side_effect = warnings
        workplace = Mock()
        workplace.next_reminder.return_value = token
        stop = Mock()
        stop.is_set.side_effect = [False] * len(warnings) + [True]
        with patch.object(pico_bridge, "pico_command", side_effect=["IDLE", *replies]) as command, \
             patch.object(pico_bridge, "warn_before_movement") as warn:
            try:
                pico_bridge._serve_port(Mock(), service, stop, workplace)
            finally:
                pico_bridge._connected.clear()
        return command, warn, workplace

    def test_short_and_long_press_update_the_correct_sitting_interval(self):
        for reply, action in [("ACK", "acknowledge"), ("SNOOZE", "snooze")]:
            with self.subTest(reply=reply):
                command, _, workplace = self.run_until_stopped(["IDLE", "IDLE", reply, "IDLE"], token="claim1")
                self.assertEqual([c.args[1] for c in command.call_args_list], ["STOP", "PING", "STOP", "REMIND", "STOP"])
                workplace.handle_reminder.assert_called_once_with("claim1", action)

    def test_movement_preempts_reminder_and_idle_backend_checks_connection(self):
        op = SimpleNamespace(required_channels=("pico",), operation_id="move")
        command, warn, workplace = self.run_until_stopped(
            ["IDLE", "IDLE", "REMINDING", "IDLE"], [[], [op]], token="claim1")
        self.assertEqual([c.args[1] for c in command.call_args_list], ["STOP", "PING", "STOP", "REMIND", "STOP"])
        self.assertEqual(warn.call_args.args[2], "move")
        workplace.next_reminder.assert_called_once()
        command, _, _ = self.run_until_stopped(["IDLE", "IDLE"])
        self.assertEqual(command.call_args.args[1], "PING")


    def test_selects_only_one_matching_pico(self):
        board = SimpleNamespace(vid=0x2E8A, pid=0x000A, device="COM7")
        other = SimpleNamespace(vid=0x1234, pid=0, device="COM3")
        with patch.object(pico_bridge.list_ports, "comports") as ports:
            for devices, expected in (([], None), ([other], None), ([other, board], "COM7"), ([board, board], None)):
                ports.return_value = devices
                self.assertEqual(pico_bridge._discover_port(), expected)
