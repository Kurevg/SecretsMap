# SPDX-License-Identifier: GPL-3.0-only
"""
Tests of the reports `count`, `created` and `auth-methods` (SPEC 4.7).
"""
import datetime
import io
import unittest
from contextlib import redirect_stderr, redirect_stdout

from catalogtool import analytics
from catalogtool.analytics import report_command
from catalogtool.records import assemble_record_for_write, dump_yaml

from tests.store_modes import StoreModeTestCase, encrypted_variant


class ReportTestCase(StoreModeTestCase):
    """The base of the tests of the reports."""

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
        """The lines of the output without the note line and the header."""
        lines = [line for line in self.lines_of(output)
                 if not line.startswith("note:")]
        return lines[1:] if lines else []


# =============================================================================
# The report `count`
# =============================================================================

class TestCountReport(ReportTestCase):
    """The report `count` (SPEC 4.7)."""

    def test_the_columns_are_value_and_count(self):
        self.write_record(self.make_record("a-a1b2", service="alpha"))
        code, out, _ = self.run_report("count", by="service")
        self.assertEqual(code, 0)
        self.assertIn("VALUE | COUNT", out)

    def test_the_rows_are_sorted_by_count_descending(self):
        self.write_record(self.make_record("a-a1b2", service="alpha"))
        self.write_record(self.make_record("b-c3d4", service="beta"))
        self.write_record(self.make_record("c-e5f6", service="beta"))
        code, out, _ = self.run_report("count", by="service")
        lines = self.data_lines(out)
        self.assertIn("beta", lines[0])
        self.assertIn("alpha", lines[1])

    def test_the_ties_are_sorted_by_the_value_ascending(self):
        self.write_record(self.make_record("a-a1b2", service="beta"))
        self.write_record(self.make_record("b-c3d4", service="alpha"))
        code, out, _ = self.run_report("count", by="service")
        lines = self.data_lines(out)
        self.assertIn("alpha", lines[0])
        self.assertIn("beta", lines[1])

    def test_a_record_without_kind_is_counted_under_no_kind(self):
        self.write_record(self.make_record("a-a1b2"))
        code, out, _ = self.run_report("count", by="kind")
        self.assertEqual(code, 0)
        self.assertIn("(no kind)", out)

    def test_the_total_line_is_the_last_one(self):
        self.write_record(self.make_record("a-a1b2", service="alpha"))
        self.write_record(self.make_record("b-c3d4", service="beta"))
        code, out, _ = self.run_report("count", by="service")
        lines = self.lines_of(out)
        self.assertEqual(lines[-1], "total: 2")

    def test_the_spelling_line_is_printed_for_service(self):
        self.write_record(self.make_record("a-a1b2", service="alpha"))
        code, out, _ = self.run_report("count", by="service")
        lines = self.lines_of(out)
        self.assertIn("exactly as written", lines[0])

    def test_the_spelling_line_is_printed_for_kind(self):
        self.write_record(self.make_record("a-a1b2", kind="bank"))
        code, out, _ = self.run_report("count", by="kind")
        lines = self.lines_of(out)
        self.assertIn("exactly as written", lines[0])

    def test_the_spelling_line_is_not_printed_for_status(self):
        self.write_record(self.make_record("a-a1b2"))
        code, out, _ = self.run_report("count", by="status")
        lines = self.lines_of(out)
        self.assertNotIn("exactly as written", out)

    def test_the_values_are_counted_exactly_as_written(self):
        """The spelling is not normalized: Alpha and alpha are two values."""
        self.write_record(self.make_record("a-a1b2", service="Alpha"))
        self.write_record(self.make_record("b-c3d4", service="alpha"))
        code, out, _ = self.run_report("count", by="service")
        self.assertIn("Alpha", out)
        self.assertIn("alpha", out)
        self.assertIn("total: 2", out)

    def test_count_by_status(self):
        self.write_record(self.make_record("a-a1b2", status="active"))
        self.write_record(self.make_record("b-c3d4", status="archived"))
        code, out, _ = self.run_report("count", by="status")
        self.assertEqual(code, 0)
        self.assertIn("active", out)
        self.assertIn("archived", out)
        self.assertIn("total: 2", out)

    def test_count_by_criticality(self):
        self.write_record(self.make_record("a-a1b2", criticality="critical"))
        self.write_record(self.make_record("b-c3d4", criticality="trivial"))
        code, out, _ = self.run_report("count", by="criticality")
        self.assertEqual(code, 0)
        self.assertIn("critical", out)
        self.assertIn("trivial", out)

    def test_count_by_method_type_counts_the_methods_of_both_sections(self):
        self.write_record(self.make_record(
            "a-a1b2",
            auth_methods=[{"type": "password", "storage": "vault3"},
                          {"type": "totp", "storage": "vault3"}],
            recovery=[{"type": "sms", "label": "phone"}],
        ))
        code, out, _ = self.run_report("count", by="method-type")
        self.assertEqual(code, 0)
        self.assertIn("password", out)
        self.assertIn("totp", out)
        self.assertIn("sms", out)
        self.assertIn("total: 3", out)

    def test_count_by_storage_counts_only_the_methods_that_have_one(self):
        self.write_record(self.make_record(
            "a-a1b2",
            auth_methods=[{"type": "password", "storage": "vault1"},
                          {"type": "sms", "label": "phone"}],
        ))
        code, out, _ = self.run_report("count", by="storage")
        self.assertEqual(code, 0)
        self.assertIn("vault1", out)
        self.assertIn("total: 1", out)

    def test_the_by_option_is_required(self):
        code, out, err = self.run_report("count")
        self.assertEqual(code, 2)
        self.assertIn("--by", out + err)

    def test_an_invalid_by_value_gives_the_exit_code_2(self):
        code, out, err = self.run_report("count", by="nonexistent")
        self.assertEqual(code, 2)

    def test_an_empty_result_prints_nothing_found(self):
        code, out, _ = self.run_report("count", by="service",
                                       service="nothing-matches")
        self.assertEqual(code, 0)
        self.assertIn("Nothing found", out)

    def test_the_record_level_filter_selects_the_records(self):
        self.write_record(self.make_record("a-a1b2", service="alpha",
                                           criticality="critical"))
        self.write_record(self.make_record("b-c3d4", service="beta",
                                           criticality="trivial"))
        code, out, _ = self.run_report("count", by="service",
                                       criticality="critical")
        self.assertEqual(code, 0)
        self.assertIn("alpha", out)
        self.assertNotIn("beta", out)
        self.assertIn("total: 1", out)

    def test_a_method_level_filter_selects_the_methods(self):
        """A method-based report: the method-level filters select the methods."""
        self.write_record(self.make_record(
            "a-a1b2",
            auth_methods=[{"type": "password", "storage": "vault1"},
                          {"type": "totp", "storage": "vault2"}],
        ))
        self.write_record(self.make_record(
            "b-c3d4",
            auth_methods=[{"type": "password", "storage": "vault3"}],
        ))
        code, out, _ = self.run_report("count", by="method-type",
                                       method_type="totp")
        self.assertEqual(code, 0)
        self.assertIn("totp", out)
        self.assertNotIn("password", out)
        self.assertIn("total: 1", out)


# =============================================================================
# The report `created`
# =============================================================================

class TestCreatedReport(ReportTestCase):
    """The report `created` (SPEC 4.7)."""

    def setUp(self):
        super().setUp()
        self.original_today = analytics.today
        analytics.today = lambda: datetime.date(2024, 6, 1)
        self.addCleanup(self.restore_clock)

    def restore_clock(self):
        analytics.today = self.original_today

    def test_the_columns(self):
        self.write_record(self.make_record("a-a1b2"))
        code, out, _ = self.run_report("created")
        self.assertEqual(code, 0)
        self.assertIn("ID | CRITICALITY | CREATED | AGE_DAYS | TITLE", out)

    def test_the_age_days_is_today_minus_created(self):
        self.write_record(self.make_record("a-a1b2", created="2024-05-01"))
        code, out, _ = self.run_report("created")
        self.assertEqual(code, 0)
        self.assertIn("2024-05-01", out)
        self.assertIn("31", out)

    def test_the_default_order_is_oldest_first(self):
        self.write_record(self.make_record("a-a1b2", created="2024-03-01"))
        self.write_record(self.make_record("b-c3d4", created="2024-01-01"))
        code, out, _ = self.run_report("created")
        lines = self.data_lines(out)
        self.assertIn("b-c3d4", lines[0])
        self.assertIn("a-a1b2", lines[1])

    def test_the_order_newest_first(self):
        self.write_record(self.make_record("a-a1b2", created="2024-03-01"))
        self.write_record(self.make_record("b-c3d4", created="2024-01-01"))
        code, out, _ = self.run_report("created", order="newest-first")
        lines = self.data_lines(out)
        self.assertIn("a-a1b2", lines[0])
        self.assertIn("b-c3d4", lines[1])

    def test_the_ties_are_sorted_by_id(self):
        self.write_record(self.make_record("c-e5f6", created="2024-01-01"))
        self.write_record(self.make_record("a-a1b2", created="2024-01-01"))
        code, out, _ = self.run_report("created")
        lines = self.data_lines(out)
        self.assertIn("a-a1b2", lines[0])
        self.assertIn("c-e5f6", lines[1])

    def test_the_ties_are_sorted_by_id_in_the_newest_first_order(self):
        self.write_record(self.make_record("c-e5f6", created="2024-01-01"))
        self.write_record(self.make_record("a-a1b2", created="2024-01-01"))
        code, out, _ = self.run_report("created", order="newest-first")
        lines = self.data_lines(out)
        self.assertIn("a-a1b2", lines[0])
        self.assertIn("c-e5f6", lines[1])

    def test_created_before_is_strict(self):
        """The record of the boundary day is not included."""
        self.write_record(self.make_record("a-a1b2", created="2024-03-01"))
        self.write_record(self.make_record("b-c3d4", created="2024-02-01"))
        code, out, _ = self.run_report("created", created_before="2024-03-01")
        lines = self.data_lines(out)
        self.assertNotIn("a-a1b2", out)
        self.assertIn("b-c3d4", out)

    def test_created_after_is_strict(self):
        self.write_record(self.make_record("a-a1b2", created="2024-03-01"))
        self.write_record(self.make_record("b-c3d4", created="2024-04-01"))
        code, out, _ = self.run_report("created", created_after="2024-03-01")
        lines = self.data_lines(out)
        self.assertNotIn("a-a1b2", out)
        self.assertIn("b-c3d4", out)

    def test_the_two_bounds_can_be_combined(self):
        self.write_record(self.make_record("a-a1b2", created="2024-01-01"))
        self.write_record(self.make_record("b-c3d4", created="2024-03-01"))
        self.write_record(self.make_record("c-e5f6", created="2024-05-01"))
        code, out, _ = self.run_report("created",
                                       created_after="2024-01-01",
                                       created_before="2024-05-01")
        lines = self.data_lines(out)
        self.assertNotIn("a-a1b2", out)
        self.assertIn("b-c3d4", out)
        self.assertNotIn("c-e5f6", out)

    def test_without_the_bounds_every_record_is_listed(self):
        self.write_record(self.make_record("a-a1b2", created="2024-01-01"))
        self.write_record(self.make_record("b-c3d4", created="2024-05-01"))
        code, out, _ = self.run_report("created")
        self.assertIn("a-a1b2", out)
        self.assertIn("b-c3d4", out)

    def test_an_invalid_date_gives_the_exit_code_2(self):
        code, out, err = self.run_report("created", created_before="not-a-date")
        self.assertEqual(code, 2)
        self.assertIn("YYYY-MM-DD", out + err)

    def test_an_impossible_date_gives_the_exit_code_2(self):
        code, out, err = self.run_report("created", created_after="2024-13-01")
        self.assertEqual(code, 2)

    def test_an_invalid_order_gives_the_exit_code_2(self):
        code, out, err = self.run_report("created", order="sideways")
        self.assertEqual(code, 2)

    def test_an_empty_result_prints_nothing_found(self):
        self.write_record(self.make_record("a-a1b2", created="2024-01-01"))
        code, out, _ = self.run_report("created", created_after="2025-01-01")
        self.assertEqual(code, 0)
        self.assertIn("Nothing found", out)

    def test_the_record_level_filter_selects_the_records(self):
        self.write_record(self.make_record("a-a1b2", criticality="critical"))
        self.write_record(self.make_record("b-c3d4", criticality="trivial"))
        code, out, _ = self.run_report("created", criticality="critical")
        self.assertIn("a-a1b2", out)
        self.assertNotIn("b-c3d4", out)

    def test_a_method_level_filter_selects_the_records(self):
        self.write_record(self.make_record(
            "a-a1b2",
            auth_methods=[{"type": "password", "storage": "vault3"}]))
        self.write_record(self.make_record(
            "b-c3d4",
            auth_methods=[{"type": "sms", "label": "phone"}]))
        code, out, _ = self.run_report("created", method_type="sms")
        self.assertIn("b-c3d4", out)
        self.assertNotIn("a-a1b2", out)


# =============================================================================
# The report `auth-methods`
# =============================================================================

class TestAuthMethodsReport(ReportTestCase):
    """The report `auth-methods` (SPEC 4.7)."""

    def test_the_columns(self):
        self.write_record(self.make_record("a-a1b2"))
        code, out, _ = self.run_report("auth-methods")
        self.assertEqual(code, 0)
        self.assertIn("ID | CRITICALITY | COUNT | TYPES", out)

    def test_the_count_is_the_number_of_the_items_of_auth_methods(self):
        self.write_record(self.make_record(
            "a-a1b2",
            auth_methods=[{"type": "password", "storage": "vault3"},
                          {"type": "totp", "storage": "vault3"}]))
        code, out, _ = self.run_report("auth-methods")
        self.assertIn("2", out)
        self.assertIn("password,totp", out)

    def test_the_types_are_in_the_file_order(self):
        self.write_record(self.make_record(
            "a-a1b2",
            auth_methods=[{"type": "totp", "storage": "vault3"},
                          {"type": "password", "storage": "vault3"}]))
        code, out, _ = self.run_report("auth-methods")
        self.assertIn("totp,password", out)

    def test_the_repeats_are_repeated(self):
        self.write_record(self.make_record(
            "a-a1b2",
            auth_methods=[{"type": "password", "storage": "vault3"},
                          {"type": "password", "storage": "vault3"},
                          {"type": "totp", "storage": "vault3"}]))
        code, out, _ = self.run_report("auth-methods")
        self.assertIn("password,password,totp", out)

    def test_an_empty_section_prints_none(self):
        self.write_record(self.make_record("a-a1b2", auth_methods=[]))
        code, out, _ = self.run_report("auth-methods")
        self.assertEqual(code, 0)
        self.assertIn("(none)", out)

    def test_the_default_order_is_most_first(self):
        self.write_record(self.make_record(
            "a-a1b2", auth_methods=[{"type": "password", "storage": "vault3"}]))
        self.write_record(self.make_record(
            "b-c3d4", auth_methods=[{"type": "password", "storage": "vault3"},
                                     {"type": "totp", "storage": "vault3"}]))
        code, out, _ = self.run_report("auth-methods")
        lines = self.data_lines(out)
        self.assertIn("b-c3d4", lines[0])
        self.assertIn("a-a1b2", lines[1])

    def test_the_order_fewest_first(self):
        self.write_record(self.make_record(
            "a-a1b2", auth_methods=[{"type": "password", "storage": "vault3"}]))
        self.write_record(self.make_record(
            "b-c3d4", auth_methods=[{"type": "password", "storage": "vault3"},
                                     {"type": "totp", "storage": "vault3"}]))
        code, out, _ = self.run_report("auth-methods", order="fewest-first")
        lines = self.data_lines(out)
        self.assertIn("a-a1b2", lines[0])
        self.assertIn("b-c3d4", lines[1])

    def test_the_ties_are_sorted_by_id(self):
        self.write_record(self.make_record(
            "c-e5f6", auth_methods=[{"type": "password", "storage": "vault3"}]))
        self.write_record(self.make_record(
            "a-a1b2", auth_methods=[{"type": "totp", "storage": "vault3"}]))
        code, out, _ = self.run_report("auth-methods")
        lines = self.data_lines(out)
        self.assertIn("a-a1b2", lines[0])
        self.assertIn("c-e5f6", lines[1])

    def test_the_ties_are_sorted_by_id_in_the_fewest_first_order(self):
        self.write_record(self.make_record(
            "c-e5f6", auth_methods=[{"type": "password", "storage": "vault3"}]))
        self.write_record(self.make_record(
            "a-a1b2", auth_methods=[{"type": "totp", "storage": "vault3"}]))
        code, out, _ = self.run_report("auth-methods", order="fewest-first")
        lines = self.data_lines(out)
        self.assertIn("a-a1b2", lines[0])
        self.assertIn("c-e5f6", lines[1])

    def test_the_criticality_filter_selects_the_records(self):
        self.write_record(self.make_record("a-a1b2", criticality="critical"))
        self.write_record(self.make_record("b-c3d4", criticality="trivial"))
        code, out, _ = self.run_report("auth-methods", criticality="critical")
        self.assertIn("a-a1b2", out)
        self.assertNotIn("b-c3d4", out)

    def test_a_method_level_filter_selects_the_records(self):
        self.write_record(self.make_record(
            "a-a1b2",
            auth_methods=[{"type": "password", "storage": "vault3"}]))
        self.write_record(self.make_record(
            "b-c3d4",
            auth_methods=[{"type": "sms", "label": "phone"}]))
        code, out, _ = self.run_report("auth-methods", method_type="sms")
        self.assertIn("b-c3d4", out)
        self.assertNotIn("a-a1b2", out)

    def test_an_invalid_order_gives_the_exit_code_2(self):
        code, out, err = self.run_report("auth-methods", order="sideways")
        self.assertEqual(code, 2)

    def test_an_empty_result_prints_nothing_found(self):
        code, out, _ = self.run_report("auth-methods", criticality="critical")
        self.assertEqual(code, 0)
        self.assertIn("Nothing found", out)


# =============================================================================
# The same reports in the encrypted mode (SPEC 3.13, test set 7)
# =============================================================================

class TestCountReportEncrypted(TestCountReport):
    MODE = "encrypted"


class TestCreatedReportEncrypted(TestCreatedReport):
    MODE = "encrypted"


class TestAuthMethodsReportEncrypted(TestAuthMethodsReport):
    MODE = "encrypted"


if __name__ == "__main__":
    unittest.main()
