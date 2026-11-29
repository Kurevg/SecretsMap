# SPDX-License-Identifier: GPL-3.0-only
"""
Tests of the base of the analytics layer (SPEC 4.7): the table formatter,
the loader of the records and the clock.
"""
import datetime
import unittest

from catalogtool import analytics
from catalogtool.analytics import format_table, load_records, today
from catalogtool.records import assemble_record_for_write, dump_yaml

from tests.store_modes import StoreModeTestCase, encrypted_variant


class TestFormatTable(unittest.TestCase):
    """The table formatter (SPEC 4.7)."""

    def test_the_header_and_the_rows(self):
        lines = format_table(["ID", "TITLE"], [["a-a1b2", "Alpha"]])
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0], "ID | TITLE")
        self.assertEqual(lines[1], "a-a1b2 | Alpha")

    def test_the_cells_are_padded_to_the_widest_cell(self):
        lines = format_table(["ID", "TITLE"],
                             [["a-a1b2", "Alpha"], ["bb-b2c3", "B"]])
        # The widest cell of the first column is "bb-b2c3" (7 characters),
        # the widest cell of the second one is "Alpha" (5 characters).
        # The padding of the last column is not printed (no trailing spaces).
        self.assertEqual(lines[1], "a-a1b2  | Alpha")
        self.assertEqual(lines[2], "bb-b2c3 | B")

    def test_an_empty_value_is_a_dash(self):
        lines = format_table(["ID", "TITLE"], [["a-a1b2", ""]])
        self.assertEqual(lines[1], "a-a1b2 | -")

    def test_the_values_are_not_truncated(self):
        long_value = "x" * 100
        lines = format_table(["ID", "TITLE"], [["a-a1b2", long_value]])
        self.assertIn(long_value, lines[1])

    def test_a_cyrillic_value(self):
        """The width of a Cyrillic value is counted in characters."""
        lines = format_table(["ID", "TITLE"],
                             [["a-a1b2", "Привет"], ["bb-b2c3", "X"]])
        self.assertEqual(lines[1], "a-a1b2  | Привет")
        self.assertEqual(lines[2], "bb-b2c3 | X")

    def test_an_empty_table_has_only_the_header(self):
        lines = format_table(["ID", "TITLE"], [])
        self.assertEqual(lines, ["ID | TITLE"])

    def test_the_separator_is_a_pipe_with_spaces(self):
        lines = format_table(["A", "B"], [["1", "2"]])
        self.assertIn(" | ", lines[0])


class TestToday(unittest.TestCase):
    """The clock helper (SPEC 4.6)."""

    def test_today_is_the_local_date(self):
        self.assertEqual(today(), datetime.date.today())

    def test_the_clock_is_replaceable(self):
        """The tests may replace the clock of the module."""
        original = analytics.today
        try:
            analytics.today = lambda: datetime.date(2024, 3, 1)
            self.assertEqual(analytics.today(), datetime.date(2024, 3, 1))
        finally:
            analytics.today = original
        self.assertEqual(today(), datetime.date.today())


class TestLoadRecords(StoreModeTestCase):
    """The loader of the records (the unreadable ones are counted)."""

    def write_record(self, record: dict):
        content = dump_yaml(assemble_record_for_write(record))
        self.write_text(f"{record['id']}.yaml", content)

    def test_the_readable_records_are_returned(self):
        self.write_record({
            "schema_version": 1, "id": "a-a1b2", "title": "Alpha",
            "service": "svc", "status": "active", "criticality": "trivial",
            "created": "2024-03-01",
            "auth_methods": [{"type": "password", "storage": "vault3"}],
        })
        records, unreadable = load_records(self.store)
        self.assertEqual(unreadable, 0)
        self.assertIn("a-a1b2", records)
        self.assertEqual(records["a-a1b2"]["title"], "Alpha")

    def test_an_unreadable_record_is_counted(self):
        self.write_text("a-a1b2.yaml", "this: is: not: valid: yaml: [")
        records, unreadable = load_records(self.store)
        self.assertEqual(unreadable, 1)
        self.assertEqual(records, {})

    def test_a_record_that_is_not_a_mapping_is_unreadable(self):
        self.write_text("a-a1b2.yaml", "- one\n- two\n")
        records, unreadable = load_records(self.store)
        self.assertEqual(unreadable, 1)
        self.assertEqual(records, {})

    def test_the_readable_and_the_unreadable_records_are_counted_together(self):
        self.write_record({
            "schema_version": 1, "id": "a-a1b2", "title": "Alpha",
            "service": "svc", "status": "active", "criticality": "trivial",
            "created": "2024-03-01",
            "auth_methods": [{"type": "password", "storage": "vault3"}],
        })
        self.write_text("b-c3d4.yaml", "bad: [yaml")
        records, unreadable = load_records(self.store)
        self.assertEqual(unreadable, 1)
        self.assertEqual(list(records), ["a-a1b2"])

    def test_an_extra_file_is_not_an_unreadable_record(self):
        if self.MODE == "encrypted":
            self.skipTest("the encrypted container holds only record files")
        self.write_text("notes.txt", "hello")
        records, unreadable = load_records(self.store)
        self.assertEqual(unreadable, 0)
        self.assertEqual(records, {})


class TestLoadRecordsEncrypted(TestLoadRecords):
    MODE = "encrypted"


if __name__ == "__main__":
    unittest.main()
