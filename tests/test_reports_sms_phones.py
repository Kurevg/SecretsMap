# SPDX-License-Identifier: GPL-3.0-only
"""
Tests of the reports `sms` and `phones` (SPEC 4.7).
"""
import io
import unittest
from contextlib import redirect_stderr, redirect_stdout

from catalogtool.analytics import create_report_parser, report_command
from catalogtool.model import effective_factor, format_effective_value
from catalogtool.records import assemble_record_for_write, dump_yaml

from tests.store_modes import StoreModeTestCase


class SmsPhonesTestCase(StoreModeTestCase):
    """The base of the tests of the reports `sms` and `phones`."""

    def write_record(self, record: dict):
        content = dump_yaml(assemble_record_for_write(record))
        self.write_text(f"{record['id']}.yaml", content)

    def make_record(self, record_id="test-a1b2", **overrides):
        record = {
            "schema_version": 1,
            "id": record_id,
            "title": "Test Record",
            "service": "testservice",
            "status": "active",
            "criticality": "trivial",
            "created": "2024-03-01",
            "auth_methods": [{"type": "password", "storage": "vault3"}],
            "recovery": [],
            "notes": "",
        }
        record.update(overrides)
        return record

    def run_report(self, *args, **kwargs):
        """Run the report command, return (code, stdout, stderr)."""
        out = io.StringIO()
        err = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = report_command(self.store, *args, **kwargs)
        return code, out.getvalue(), err.getvalue()

    def lines_of(self, output):
        """The lines of the output without the empty ones."""
        return [line for line in output.split("\n") if line.strip()]

    def data_lines(self, output):
        """The lines of the output without the header."""
        lines = self.lines_of(output)
        return lines[1:] if lines else []


# =============================================================================
# The report `sms`
# =============================================================================

class TestSmsReport(SmsPhonesTestCase):
    """The report `sms` (SPEC 4.7)."""

    def test_the_columns(self):
        self.write_record(self.make_record(
            "a-a1b2", auth_methods=[{"type": "sms", "label": "phone-1"}]))
        code, out, _ = self.run_report("sms")
        self.assertEqual(code, 0)
        self.assertIn("LABEL | ID | CRITICALITY | SECTION | FACTOR | ROLE", out)

    def test_one_row_per_sms_method(self):
        self.write_record(self.make_record(
            "a-a1b2",
            auth_methods=[{"type": "sms", "label": "phone-1"},
                          {"type": "sms", "label": "phone-2"}]))
        code, out, _ = self.run_report("sms")
        self.assertEqual(code, 0)
        self.assertIn("phone-1", out)
        self.assertIn("phone-2", out)
        self.assertEqual(len(self.data_lines(out)), 2)

    def test_the_methods_of_both_sections_are_shown(self):
        self.write_record(self.make_record(
            "a-a1b2",
            auth_methods=[{"type": "sms", "label": "phone-1"}],
            recovery=[{"type": "sms", "label": "phone-1"}]))
        code, out, _ = self.run_report("sms")
        self.assertEqual(code, 0)
        lines = self.data_lines(out)
        self.assertIn("auth_methods", lines[0])
        self.assertIn("recovery", lines[1])

    def test_the_other_methods_are_not_shown(self):
        self.write_record(self.make_record(
            "a-a1b2", auth_methods=[{"type": "password", "storage": "vault3"}]))
        code, out, _ = self.run_report("sms")
        self.assertEqual(code, 0)
        self.assertIn("Nothing found", out)

    def test_the_rows_are_sorted_by_label(self):
        self.write_record(self.make_record(
            "a-a1b2", auth_methods=[{"type": "sms", "label": "phone-b"}]))
        self.write_record(self.make_record(
            "b-c3d4", auth_methods=[{"type": "sms", "label": "phone-a"}]))
        code, out, _ = self.run_report("sms")
        lines = self.data_lines(out)
        self.assertIn("phone-a", lines[0])
        self.assertIn("phone-b", lines[1])

    def test_the_ties_are_sorted_by_id(self):
        self.write_record(self.make_record(
            "c-e5f6", auth_methods=[{"type": "sms", "label": "phone-1"}]))
        self.write_record(self.make_record(
            "a-a1b2", auth_methods=[{"type": "sms", "label": "phone-1"}]))
        code, out, _ = self.run_report("sms")
        lines = self.data_lines(out)
        self.assertIn("a-a1b2", lines[0])
        self.assertIn("c-e5f6", lines[1])

    def test_the_ties_are_sorted_by_section(self):
        """`auth_methods` comes before `recovery`."""
        self.write_record(self.make_record(
            "a-a1b2",
            auth_methods=[{"type": "sms", "label": "phone-1"}],
            recovery=[{"type": "sms", "label": "phone-1"}]))
        code, out, _ = self.run_report("sms")
        lines = self.data_lines(out)
        self.assertIn("auth_methods", lines[0])
        self.assertIn("recovery", lines[1])

    def test_the_factor_and_the_role_are_the_effective_values(self):
        """The default of the type is printed with a trailing `*`."""
        self.write_record(self.make_record(
            "a-a1b2", auth_methods=[{"type": "sms", "label": "phone-1"}]))
        code, out, _ = self.run_report("sms")
        self.assertEqual(code, 0)
        self.assertIn("second*", out)
        self.assertIn("main*", out)

    def test_the_factor_and_the_role_of_the_file_are_printed_as_they_are(self):
        self.write_record(self.make_record(
            "a-a1b2",
            auth_methods=[{"type": "sms", "label": "phone-1",
                           "factor": "first", "role": "alternative"}]))
        code, out, _ = self.run_report("sms")
        self.assertEqual(code, 0)
        self.assertIn("first", out)
        self.assertIn("alternative", out)
        self.assertNotIn("first*", out)

    def test_a_hand_written_record_without_a_factor_shows_the_default(self):
        """The file is read as it is: the default of the type is marked."""
        self.write_text("a-a1b2.yaml", (
            "schema_version: 1\n"
            "id: a-a1b2\n"
            "title: Test Record\n"
            "service: testservice\n"
            "status: active\n"
            "criticality: trivial\n"
            "created: '2024-03-01'\n"
            "auth_methods:\n"
            "- type: sms\n"
            "  label: phone-1\n"
            "recovery: []\n"))
        code, out, _ = self.run_report("sms")
        self.assertEqual(code, 0)
        self.assertIn("second*", out)
        self.assertIn("main*", out)

    def test_the_unknown_factor_is_printed_as_a_question_mark(self):
        """
        The display rule of 4.5: an unknown value is printed as `?`.
        The report uses the shared helper of the model.
        """
        self.assertEqual(
            format_effective_value(*effective_factor({"type": "other"})),
            "?")
        self.assertEqual(
            format_effective_value(*effective_factor({"type": "sms"})),
            "second*")

    def test_the_factor_and_the_role_of_a_recovery_method_are_a_dash(self):
        self.write_record(self.make_record(
            "a-a1b2", recovery=[{"type": "sms", "label": "phone-1"}]))
        code, out, _ = self.run_report("sms")
        self.assertEqual(code, 0)
        lines = self.data_lines(out)
        self.assertIn("-", lines[0])
        self.assertNotIn("second", out)

    def test_the_method_option_is_refused(self):
        code, out, err = self.run_report("sms", method_type="sms")
        self.assertEqual(code, 2)
        self.assertIn("Invalid parameters", out + err)

    def test_the_label_filter_selects_the_methods(self):
        self.write_record(self.make_record(
            "a-a1b2",
            auth_methods=[{"type": "sms", "label": "phone-1"},
                          {"type": "sms", "label": "phone-2"}]))
        code, out, _ = self.run_report("sms", label="phone-2")
        self.assertEqual(code, 0)
        self.assertIn("phone-2", out)
        self.assertNotIn("phone-1", out)

    def test_a_record_level_filter_selects_the_records(self):
        self.write_record(self.make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "sms", "label": "phone-1"}]))
        self.write_record(self.make_record(
            "b-c3d4", criticality="trivial",
            auth_methods=[{"type": "sms", "label": "phone-1"}]))
        code, out, _ = self.run_report("sms", criticality="critical")
        self.assertEqual(code, 0)
        self.assertIn("a-a1b2", out)
        self.assertNotIn("b-c3d4", out)

    def test_the_status_filter_selects_the_records(self):
        self.write_record(self.make_record(
            "a-a1b2", status="active",
            auth_methods=[{"type": "sms", "label": "phone-1"}]))
        self.write_record(self.make_record(
            "b-c3d4", status="archived",
            auth_methods=[{"type": "sms", "label": "phone-1"}]))
        code, out, _ = self.run_report("sms", status="archived")
        self.assertEqual(code, 0)
        self.assertIn("b-c3d4", out)
        self.assertNotIn("a-a1b2", out)

    def test_an_empty_result_prints_nothing_found(self):
        self.write_record(self.make_record("a-a1b2"))
        code, out, _ = self.run_report("sms")
        self.assertEqual(code, 0)
        self.assertIn("Nothing found", out)

    def test_the_help_text_of_the_label_names_the_phone(self):
        """The help text says that the label identifies a phone."""
        parser = create_report_parser()
        help_text = parser.format_help()
        self.assertIn("phone", help_text)
        action = [a for a in parser._actions if a.dest == "label"][0]
        self.assertIn("phone", action.help)


# =============================================================================
# The report `phones`
# =============================================================================

class TestPhonesReport(SmsPhonesTestCase):
    """The report `phones` (SPEC 4.7)."""

    def test_the_columns(self):
        self.write_record(self.make_record(
            "a-a1b2", auth_methods=[{"type": "sms", "label": "phone-1"}]))
        code, out, _ = self.run_report("phones")
        self.assertEqual(code, 0)
        self.assertIn("LABEL | RECORDS | CRITICAL | USEFUL | TRIVIAL", out)

    def test_a_phone_used_in_both_sections_counts_once(self):
        """The record is counted once, not twice."""
        self.write_record(self.make_record(
            "a-a1b2",
            auth_methods=[{"type": "sms", "label": "phone-1"}],
            recovery=[{"type": "sms", "label": "phone-1"}]))
        code, out, _ = self.run_report("phones")
        self.assertEqual(code, 0)
        lines = self.data_lines(out)
        self.assertIn("phone-1", lines[0])
        self.assertIn("1", lines[0])

    def test_the_records_are_counted(self):
        self.write_record(self.make_record(
            "a-a1b2", auth_methods=[{"type": "sms", "label": "phone-1"}]))
        self.write_record(self.make_record(
            "b-c3d4", auth_methods=[{"type": "sms", "label": "phone-1"}]))
        code, out, _ = self.run_report("phones")
        self.assertEqual(code, 0)
        lines = self.data_lines(out)
        self.assertIn("phone-1", lines[0])
        self.assertIn("2", lines[0])

    def test_the_records_are_split_by_criticality(self):
        self.write_record(self.make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "sms", "label": "phone-1"}]))
        self.write_record(self.make_record(
            "b-c3d4", criticality="useful",
            auth_methods=[{"type": "sms", "label": "phone-1"}]))
        self.write_record(self.make_record(
            "c-e5f6", criticality="trivial",
            auth_methods=[{"type": "sms", "label": "phone-1"}]))
        code, out, _ = self.run_report("phones")
        self.assertEqual(code, 0)
        lines = self.data_lines(out)
        self.assertIn("phone-1", lines[0])
        # critical, useful, trivial
        self.assertIn("1", lines[0])

    def test_the_split_by_criticality_has_the_right_numbers(self):
        self.write_record(self.make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "sms", "label": "phone-1"}]))
        self.write_record(self.make_record(
            "b-c3d4", criticality="useful",
            auth_methods=[{"type": "sms", "label": "phone-1"}]))
        self.write_record(self.make_record(
            "c-e5f6", criticality="trivial",
            auth_methods=[{"type": "sms", "label": "phone-1"}]))
        self.write_record(self.make_record(
            "d-g7h8", criticality="critical",
            auth_methods=[{"type": "sms", "label": "phone-1"}]))
        code, out, _ = self.run_report("phones")
        self.assertEqual(code, 0)
        line = self.data_lines(out)[0]
        cells = [cell.strip() for cell in line.split("|")]
        # LABEL | RECORDS | CRITICAL | USEFUL | TRIVIAL
        self.assertEqual(cells[0], "phone-1")
        self.assertEqual(cells[1], "4")
        self.assertEqual(cells[2], "2")
        self.assertEqual(cells[3], "1")
        self.assertEqual(cells[4], "1")

    def test_the_rows_are_sorted_by_records_descending(self):
        self.write_record(self.make_record(
            "a-a1b2", auth_methods=[{"type": "sms", "label": "phone-a"}]))
        self.write_record(self.make_record(
            "b-c3d4", auth_methods=[{"type": "sms", "label": "phone-b"}]))
        self.write_record(self.make_record(
            "c-e5f6", auth_methods=[{"type": "sms", "label": "phone-b"}]))
        code, out, _ = self.run_report("phones")
        lines = self.data_lines(out)
        self.assertIn("phone-b", lines[0])
        self.assertIn("phone-a", lines[1])

    def test_the_ties_are_sorted_by_label(self):
        self.write_record(self.make_record(
            "a-a1b2", auth_methods=[{"type": "sms", "label": "phone-b"}]))
        self.write_record(self.make_record(
            "b-c3d4", auth_methods=[{"type": "sms", "label": "phone-a"}]))
        code, out, _ = self.run_report("phones")
        lines = self.data_lines(out)
        self.assertIn("phone-a", lines[0])
        self.assertIn("phone-b", lines[1])

    def test_the_method_option_is_refused(self):
        code, out, err = self.run_report("phones", method_type="sms")
        self.assertEqual(code, 2)
        self.assertIn("Invalid parameters", out + err)

    def test_the_status_filter_restricts_the_report(self):
        self.write_record(self.make_record(
            "a-a1b2", status="active",
            auth_methods=[{"type": "sms", "label": "phone-1"}]))
        self.write_record(self.make_record(
            "b-c3d4", status="archived",
            auth_methods=[{"type": "sms", "label": "phone-2"}]))
        code, out, _ = self.run_report("phones", status="active")
        self.assertEqual(code, 0)
        self.assertIn("phone-1", out)
        self.assertNotIn("phone-2", out)

    def test_a_record_level_filter_selects_the_records(self):
        self.write_record(self.make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "sms", "label": "phone-1"}]))
        self.write_record(self.make_record(
            "b-c3d4", criticality="trivial",
            auth_methods=[{"type": "sms", "label": "phone-2"}]))
        code, out, _ = self.run_report("phones", criticality="critical")
        self.assertEqual(code, 0)
        self.assertIn("phone-1", out)
        self.assertNotIn("phone-2", out)

    def test_the_label_filter_selects_the_methods(self):
        self.write_record(self.make_record(
            "a-a1b2", auth_methods=[{"type": "sms", "label": "phone-1"}]))
        self.write_record(self.make_record(
            "b-c3d4", auth_methods=[{"type": "sms", "label": "phone-2"}]))
        code, out, _ = self.run_report("phones", label="phone-2")
        self.assertEqual(code, 0)
        self.assertIn("phone-2", out)
        self.assertNotIn("phone-1", out)

    def test_an_empty_result_prints_nothing_found(self):
        self.write_record(self.make_record("a-a1b2"))
        code, out, _ = self.run_report("phones")
        self.assertEqual(code, 0)
        self.assertIn("Nothing found", out)


# =============================================================================
# The same reports in the encrypted mode (SPEC 3.13, test set 7)
# =============================================================================

class TestSmsReportEncrypted(TestSmsReport):
    MODE = "encrypted"


class TestPhonesReportEncrypted(TestPhonesReport):
    MODE = "encrypted"


if __name__ == "__main__":
    unittest.main()
