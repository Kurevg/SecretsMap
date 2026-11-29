# SPDX-License-Identifier: GPL-3.0-only
"""
Tests of the reports `recovery` and `vaults` (SPEC 4.7).
"""
import io
import unittest
from contextlib import redirect_stderr, redirect_stdout

from catalogtool.analytics import report_command
from catalogtool.records import assemble_record_for_write, dump_yaml

from tests.store_modes import StoreModeTestCase


class RecoveryVaultsTestCase(StoreModeTestCase):
    """The base of the tests of the reports `recovery` and `vaults`."""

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
# The report `recovery`
# =============================================================================

class TestRecoveryReport(RecoveryVaultsTestCase):
    """The report `recovery` (SPEC 4.7)."""

    def test_the_columns(self):
        self.write_record(self.make_record(
            "a-a1b2", recovery=[{"type": "sms", "label": "phone"}]))
        code, out, _ = self.run_report("recovery", has_recovery=True)
        self.assertEqual(code, 0)
        self.assertIn("ID | CRITICALITY | TYPES", out)

    def test_has_shows_the_records_with_a_recovery_method(self):
        self.write_record(self.make_record(
            "a-a1b2", recovery=[{"type": "sms", "label": "phone"}]))
        self.write_record(self.make_record("b-c3d4"))
        code, out, _ = self.run_report("recovery", has_recovery=True)
        self.assertEqual(code, 0)
        self.assertIn("a-a1b2", out)
        self.assertNotIn("b-c3d4", out)

    def test_none_shows_the_records_without_a_recovery_method(self):
        self.write_record(self.make_record(
            "a-a1b2", recovery=[{"type": "sms", "label": "phone"}]))
        self.write_record(self.make_record("b-c3d4"))
        code, out, _ = self.run_report("recovery", no_recovery=True)
        self.assertEqual(code, 0)
        self.assertIn("b-c3d4", out)
        self.assertNotIn("a-a1b2", out)

    def test_none_shows_a_record_with_an_absent_recovery(self):
        """The key `recovery` may be absent in the file."""
        record = self.make_record("a-a1b2")
        del record["recovery"]
        self.write_record(record)
        code, out, _ = self.run_report("recovery", no_recovery=True)
        self.assertEqual(code, 0)
        self.assertIn("a-a1b2", out)

    def test_none_shows_a_record_with_an_empty_recovery(self):
        self.write_record(self.make_record("a-a1b2", recovery=[]))
        code, out, _ = self.run_report("recovery", no_recovery=True)
        self.assertEqual(code, 0)
        self.assertIn("a-a1b2", out)

    def test_the_types_of_a_record_without_recovery_are_none(self):
        self.write_record(self.make_record("a-a1b2", recovery=[]))
        code, out, _ = self.run_report("recovery", no_recovery=True)
        self.assertEqual(code, 0)
        self.assertIn("(none)", out)

    def test_the_types_are_the_recovery_types(self):
        self.write_record(self.make_record(
            "a-a1b2",
            recovery=[{"type": "account_recovery", "via": "b-c3d4"},
                      {"type": "sms", "label": "phone"}]))
        code, out, _ = self.run_report("recovery", has_recovery=True)
        self.assertEqual(code, 0)
        self.assertIn("account_recovery,sms", out)

    def test_the_rows_are_sorted_by_id(self):
        self.write_record(self.make_record(
            "c-e5f6", recovery=[{"type": "sms", "label": "phone"}]))
        self.write_record(self.make_record(
            "a-a1b2", recovery=[{"type": "sms", "label": "phone"}]))
        self.write_record(self.make_record(
            "b-c3d4", recovery=[{"type": "sms", "label": "phone"}]))
        code, out, _ = self.run_report("recovery", has_recovery=True)
        lines = self.data_lines(out)
        self.assertIn("a-a1b2", lines[0])
        self.assertIn("b-c3d4", lines[1])
        self.assertIn("c-e5f6", lines[2])

    def test_the_type_keeps_the_records_with_that_recovery_type(self):
        self.write_record(self.make_record(
            "a-a1b2", recovery=[{"type": "sms", "label": "phone"}]))
        self.write_record(self.make_record(
            "b-c3d4",
            recovery=[{"type": "account_recovery", "via": "a-a1b2"}]))
        code, out, _ = self.run_report("recovery", has_recovery=True,
                                       recovery_type="account_recovery")
        self.assertEqual(code, 0)
        self.assertIn("b-c3d4", out)
        self.assertNotIn("a-a1b2", out)

    def test_the_type_lists_all_the_recovery_types_of_the_record(self):
        """`--type` filters the records, the TYPES column lists them all."""
        self.write_record(self.make_record(
            "a-a1b2",
            recovery=[{"type": "sms", "label": "phone"},
                      {"type": "account_recovery", "via": "b-c3d4"}]))
        code, out, _ = self.run_report("recovery", has_recovery=True,
                                       recovery_type="sms")
        self.assertEqual(code, 0)
        self.assertIn("sms,account_recovery", out)

    def test_has_and_none_together_give_the_exit_code_2(self):
        code, out, err = self.run_report("recovery", has_recovery=True,
                                         no_recovery=True)
        self.assertEqual(code, 2)
        self.assertIn("Invalid parameters", out + err)

    def test_neither_has_nor_none_gives_the_exit_code_2(self):
        code, out, err = self.run_report("recovery")
        self.assertEqual(code, 2)
        self.assertIn("Invalid parameters", out + err)

    def test_the_type_with_none_gives_the_exit_code_2(self):
        code, out, err = self.run_report("recovery", no_recovery=True,
                                         recovery_type="sms")
        self.assertEqual(code, 2)
        self.assertIn("Invalid parameters", out + err)

    def test_the_options_of_recovery_are_refused_by_the_other_reports(self):
        for name, kwargs in (("count", {"by": "service"}),
                             ("created", {}),
                             ("auth-methods", {})):
            with self.subTest(report=name):
                code, out, err = self.run_report(name, has_recovery=True,
                                                 **kwargs)
                self.assertEqual(code, 2)
                self.assertIn("Invalid parameters", out + err)

    def test_an_empty_result_prints_nothing_found(self):
        self.write_record(self.make_record("a-a1b2"))
        code, out, _ = self.run_report("recovery", has_recovery=True)
        self.assertEqual(code, 0)
        self.assertIn("Nothing found", out)

    def test_a_record_level_filter_selects_the_records(self):
        self.write_record(self.make_record(
            "a-a1b2", criticality="critical",
            recovery=[{"type": "sms", "label": "phone"}]))
        self.write_record(self.make_record(
            "b-c3d4", criticality="trivial",
            recovery=[{"type": "sms", "label": "phone"}]))
        code, out, _ = self.run_report("recovery", has_recovery=True,
                                       criticality="critical")
        self.assertEqual(code, 0)
        self.assertIn("a-a1b2", out)
        self.assertNotIn("b-c3d4", out)

    def test_a_method_level_filter_selects_the_records(self):
        """The method-level filters select the records of this report."""
        self.write_record(self.make_record(
            "a-a1b2",
            auth_methods=[{"type": "password", "storage": "vault3"}],
            recovery=[{"type": "sms", "label": "phone"}]))
        self.write_record(self.make_record(
            "b-c3d4",
            auth_methods=[{"type": "totp", "storage": "vault3"}],
            recovery=[{"type": "sms", "label": "phone"}]))
        code, out, _ = self.run_report("recovery", has_recovery=True,
                                       method_type="totp")
        self.assertEqual(code, 0)
        self.assertIn("b-c3d4", out)
        self.assertNotIn("a-a1b2", out)


# =============================================================================
# The report `vaults`
# =============================================================================

class TestVaultsReport(RecoveryVaultsTestCase):
    """The report `vaults` (SPEC 4.7)."""

    def test_the_columns(self):
        self.write_record(self.make_record(
            "a-a1b2", auth_methods=[{"type": "password", "storage": "vault1"}]))
        code, out, _ = self.run_report("vaults")
        self.assertEqual(code, 0)
        self.assertIn("ID | CRITICALITY | VAULT | TYPE | LABEL | ROTATED | "
                      "ROTATION_DAYS", out)

    def test_the_default_method_is_password(self):
        self.write_record(self.make_record(
            "a-a1b2",
            auth_methods=[{"type": "password", "storage": "vault1"},
                          {"type": "totp", "storage": "vault2"}]))
        code, out, _ = self.run_report("vaults")
        self.assertEqual(code, 0)
        self.assertIn("password", out)
        self.assertNotIn("totp", out)

    def test_an_explicit_method(self):
        self.write_record(self.make_record(
            "a-a1b2",
            auth_methods=[{"type": "password", "storage": "vault1"},
                          {"type": "totp", "storage": "vault2"}]))
        code, out, _ = self.run_report("vaults", method_type="totp")
        self.assertEqual(code, 0)
        self.assertIn("totp", out)
        self.assertNotIn("password", out)

    def test_the_methods_of_both_sections_are_shown(self):
        self.write_record(self.make_record(
            "a-a1b2",
            auth_methods=[{"type": "password", "storage": "vault1"}],
            recovery=[{"type": "recovery_codes", "storage": "vault2"}]))
        code, out, _ = self.run_report("vaults", method_type="recovery_codes")
        self.assertEqual(code, 0)
        self.assertIn("recovery_codes", out)
        self.assertIn("vault2", out)

    def test_the_methods_without_a_storage_are_not_shown(self):
        self.write_record(self.make_record(
            "a-a1b2", auth_methods=[{"type": "sms", "label": "phone"}]))
        code, out, _ = self.run_report("vaults", method_type="sms")
        self.assertEqual(code, 0)
        self.assertIn("Nothing found", out)

    def test_the_rows_are_sorted_by_vault(self):
        self.write_record(self.make_record(
            "a-a1b2", auth_methods=[{"type": "password", "storage": "vault3"}]))
        self.write_record(self.make_record(
            "b-c3d4", auth_methods=[{"type": "password", "storage": "vault1"}]))
        self.write_record(self.make_record(
            "c-e5f6", auth_methods=[{"type": "password", "storage": "vault2"}]))
        code, out, _ = self.run_report("vaults")
        lines = self.data_lines(out)
        self.assertIn("vault1", lines[0])
        self.assertIn("vault2", lines[1])
        self.assertIn("vault3", lines[2])

    def test_the_ties_are_sorted_by_id(self):
        self.write_record(self.make_record(
            "c-e5f6", auth_methods=[{"type": "password", "storage": "vault1"}]))
        self.write_record(self.make_record(
            "a-a1b2", auth_methods=[{"type": "password", "storage": "vault1"}]))
        code, out, _ = self.run_report("vaults")
        lines = self.data_lines(out)
        self.assertIn("a-a1b2", lines[0])
        self.assertIn("c-e5f6", lines[1])

    def test_the_ties_are_sorted_by_section(self):
        """`auth_methods` comes before `recovery`."""
        self.write_record(self.make_record(
            "a-a1b2",
            auth_methods=[{"type": "password", "storage": "vault1",
                           "label": "from-auth"}],
            recovery=[{"type": "password", "storage": "vault1",
                       "label": "from-recovery"}]))
        code, out, _ = self.run_report("vaults")
        lines = self.data_lines(out)
        self.assertIn("from-auth", lines[0])
        self.assertIn("from-recovery", lines[1])

    def test_the_ties_are_sorted_by_position(self):
        self.write_record(self.make_record(
            "a-a1b2",
            auth_methods=[{"type": "password", "storage": "vault1",
                           "label": "first"},
                          {"type": "password", "storage": "vault1",
                           "label": "second"}]))
        code, out, _ = self.run_report("vaults")
        lines = self.data_lines(out)
        self.assertIn("first", lines[0])
        self.assertIn("second", lines[1])

    def test_the_empty_values_are_printed_as_a_dash(self):
        self.write_record(self.make_record(
            "a-a1b2", auth_methods=[{"type": "password", "storage": "vault1"}]))
        code, out, _ = self.run_report("vaults")
        lines = self.data_lines(out)
        self.assertIn("-", lines[0])

    def test_the_rotation_data_is_shown(self):
        self.write_record(self.make_record(
            "a-a1b2",
            auth_methods=[{"type": "password", "storage": "vault1",
                           "label": "pw-a", "rotated": "2024-01-01",
                           "rotation_days": 90}]))
        code, out, _ = self.run_report("vaults")
        self.assertEqual(code, 0)
        self.assertIn("2024-01-01", out)
        self.assertIn("90", out)

    def test_the_hardware_key_type_gives_the_exit_code_2(self):
        code, out, err = self.run_report("vaults",
                                         method_type="hardware_key")
        self.assertEqual(code, 2)
        self.assertIn("hardware_key", out + err)

    def test_an_empty_result_prints_nothing_found(self):
        self.write_record(self.make_record(
            "a-a1b2", auth_methods=[{"type": "password", "storage": "vault1"}]))
        code, out, _ = self.run_report("vaults", method_type="totp")
        self.assertEqual(code, 0)
        self.assertIn("Nothing found", out)

    def test_a_record_level_filter_selects_the_records(self):
        self.write_record(self.make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "password", "storage": "vault1"}]))
        self.write_record(self.make_record(
            "b-c3d4", criticality="trivial",
            auth_methods=[{"type": "password", "storage": "vault2"}]))
        code, out, _ = self.run_report("vaults", criticality="critical")
        self.assertEqual(code, 0)
        self.assertIn("a-a1b2", out)
        self.assertNotIn("b-c3d4", out)

    def test_a_method_level_filter_selects_the_methods(self):
        """The method-level filters select the methods of this report."""
        self.write_record(self.make_record(
            "a-a1b2",
            auth_methods=[{"type": "password", "storage": "vault1"},
                          {"type": "password", "storage": "vault1",
                           "label": "pw-b"}]))
        code, out, _ = self.run_report("vaults", label="pw-b")
        self.assertEqual(code, 0)
        self.assertIn("pw-b", out)
        self.assertNotIn("pw-a", out)

    def test_the_storage_filter_selects_the_methods(self):
        self.write_record(self.make_record(
            "a-a1b2",
            auth_methods=[{"type": "password", "storage": "vault1"},
                          {"type": "password", "storage": "vault2"}]))
        code, out, _ = self.run_report("vaults", storage="vault2")
        self.assertEqual(code, 0)
        self.assertIn("vault2", out)
        self.assertNotIn("vault1", out)


# =============================================================================
# The same reports in the encrypted mode (SPEC 3.13, test set 7)
# =============================================================================

class TestRecoveryReportEncrypted(TestRecoveryReport):
    MODE = "encrypted"


class TestVaultsReportEncrypted(TestVaultsReport):
    MODE = "encrypted"


if __name__ == "__main__":
    unittest.main()
