# Checks SQL parameters and transaction handling in the data repositories.
# Mock connections/cursors replace PostgreSQL; these tests do not write real rows.

import unittest
from unittest.mock import MagicMock, patch

import psycopg2

from DeskSystemPROJECT.Data import database, desk_repository, desk_identity
from DeskSystemPROJECT.Tests.fixtures import sample_desk


class RepositoryTests(unittest.TestCase):
    def setUp(self):
        self.connection = MagicMock()
        # This is the cursor returned by "with connection.cursor() as cursor".
        self.cursor = self.connection.cursor.return_value.__enter__.return_value
        self.cursor.fetchone.return_value = (42,)
        self.connect = self.enterContext(patch.object(database, "get_database_connection", return_value=self.connection))

    def test_snapshot_is_one_transaction_with_ordered_errors(self):
        record = sample_desk()
        self.assertEqual(desk_repository.save_desk(record), 42)

        calls = self.cursor.execute.call_args_list

        self.assertEqual(
            calls[0].args[1],
            (record["desk_id"], "DESK 4486", "Desk-O-Matic Co."),
        )

        errors = record["lastErrors"]
        seconds = [error["time_s"] for error in errors]
        codes = [error["errorCode"] for error in errors]
        self.assertEqual(calls[1].args[1], (record["desk_id"], seconds, codes))
        self.assertIn("ON CONFLICT", calls[1].args[0])
        self.assertEqual(calls[2].args[1], (record["desk_id"], 1320, 0, "Normal",
                         67, 18, False, False, False, False, seconds, codes, record["desk_id"]))
        self.assertIn("desk_incidents", calls[-1].args[0])

        self.connect.assert_called_once()
        self.connection.__exit__.assert_called_once_with(None, None, None)
        self.connection.close.assert_called_once()

    def test_failed_reading_rolls_back_and_closes(self):
        self.cursor.execute.side_effect = [None, psycopg2.Error("write failed")]
        with self.assertRaisesRegex(database.DatabaseError, "Database operation failed"):
            desk_repository.save_desk(sample_desk())
        self.assertIs(self.connection.__exit__.call_args.args[0], psycopg2.Error)
        self.connection.close.assert_called_once()

    def test_desk_exists_handles_missing_row(self):
        self.cursor.fetchone.return_value = None
        self.assertFalse(desk_identity.desk_exists("missing"))
        self.connection.close.assert_called_once()
