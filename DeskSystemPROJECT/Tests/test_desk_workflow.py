"""
Edited by : Edris Fiazi
Edited on : 26.11.2026
Purpose   : KAN-36 Test collision handling and historical errors for individual desk moves.
"""

# Checks show, sync, and move, including what happens when one step fails.
# API, storage, and waiting are replaced with mocks to check results and call order.

import contextlib
import io
import unittest
from unittest.mock import Mock

from DeskSystemPROJECT.Data.database import DatabaseError
from DeskSystemPROJECT.Data.desk_api_client import DeskAPIError
from DeskSystemPROJECT.Domain.desk_workflow import DeskWorkflow, WorkflowError
from DeskSystemPROJECT.Tests.fixtures import sample_desk
from DeskSystemPROJECT.UI.cli import main


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        # Replace external calls and waiting so each test controls the whole workflow.
        self.api, self.readings, self.sleep = Mock(), Mock(), Mock()
        self.connect = Mock()
        self.record = sample_desk()
        self.api.get_desk.return_value = self.record
        self.api.get_desk_ids.return_value = [self.record["desk_id"]]
        self.api.set_desk_height.return_value = {"position_mm": 1320}
        self.readings.save_desk.return_value = 7
        self.workflow = DeskWorkflow(
            "http://127.0.0.1:8000", "key", self.api, self.readings,
            self.sleep, connect=self.connect,
        )

    def test_show_does_not_touch_database_and_keeps_partial_results(self):
        self.api.get_desk_ids.return_value = ["first", "second"]
        self.api.get_desk.side_effect = [self.record, DeskAPIError("offline")]
        result = self.workflow.fetch_all()
        self.assertEqual(result[0].record, self.record)
        self.assertEqual(result[1].error, "offline")
        self.assertEqual(self.readings.mock_calls, [])
        self.connect.assert_not_called()

    def test_sync_continues_after_a_failed_desk(self):
        self.api.get_desk_ids.return_value = ["first", "second"]
        self.api.get_desk.side_effect = [DeskAPIError("offline"), self.record]
        report = self.workflow.sync_all()
        self.assertEqual((report.saved, report.failed), (1, 1))
        self.readings.save_desk.assert_called_once_with(self.record)

    def test_accepted_move_reads_back_adjusted_height(self):
        result = self.workflow.request_height("desk-1", 1200, wait_s=2)
        self.assertTrue(result.succeeded)
        self.assertEqual(result.accepted_mm, 1320)
        self.sleep.assert_called_once_with(2)
        self.readings.save_desk.assert_called_once_with(self.record)

    def test_single_move_reports_collision_even_at_target_height(self):
        followup = sample_desk()
        followup["state"]["isAntiCollision"] = True
        self.api.get_desk.side_effect = [self.record, followup]

        result = self.workflow.request_height("desk-1", 1320)

        self.api.set_desk_height.assert_called_once()
        self.assertTrue(result.at_target)
        self.assertEqual(result.outcome, "desk_error")
        self.assertIn("collision", result.fault_codes)
        self.assertFalse(result.succeeded)
        self.readings.save_desk.assert_called_once_with(followup)

    def test_old_errors_allow_movement_and_new_history_is_saved(self):
        followup = sample_desk()
        new_error = {"time_s": 2700, "errorCode": 93}
        followup["lastErrors"].insert(0, new_error)
        self.api.get_desk.side_effect = [self.record, followup]

        result = self.workflow.request_height("desk-1", 1320)

        self.api.set_desk_height.assert_called_once()
        self.assertEqual(result.outcome, "reached")
        self.assertTrue(result.succeeded)
        self.readings.save_desk.assert_called_once_with(followup)

    def test_failed_move_has_no_followup(self):
        self.api.set_desk_height.side_effect = DeskAPIError("rejected", status_code=400)
        result = self.workflow.request_height("desk-1", 900)
        self.assertFalse(result.succeeded)
        self.readings.save_desk.assert_not_called()

    def test_unavailable_database_prevents_movement(self):
        self.connect.side_effect = DatabaseError("offline")
        with self.assertRaisesRegex(WorkflowError, "Nothing was sent"):
            self.workflow.request_height("desk-1", 900)
        self.api.set_desk_height.assert_not_called()

    def test_desk_already_moving_cannot_be_retargeted(self):
        self.record["state"]["speed_mms"] = 32
        with self.assertRaisesRegex(WorkflowError, "already moving"):
            self.workflow.request_height("desk-1", 900)
        self.api.set_desk_height.assert_not_called()

    def test_cli_with_no_command_only_prints_help(self):
        factory = Mock()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main([], env={}, workflow_factory=factory), 0)
        factory.assert_not_called()

    def test_cli_passes_configuration_and_keeps_show_exit_code(self):
        factory = Mock(return_value=self.workflow)
        with contextlib.redirect_stdout(io.StringIO()):
            code = main(["show"], env={"DESK_API_KEY": "key"}, workflow_factory=factory)
        self.assertEqual(code, 0)
        factory.assert_called_once_with("http://127.0.0.1:8000", "key")
