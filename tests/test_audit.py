# SPDX-License-Identifier: GPL-3.0-only
"""
Tests of the command `audit` (SPEC 4.8): the framework and the checks
A01 to A04.
"""
import datetime
import io
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from catalogtool import analytics, settings
from catalogtool.audit import (ARCHIVED_NOTE, CHECKS, Finding, STATUS_ALERT,
                               STATUS_OK, STATUS_WARNING, UNREADABLE_NOTE,
                               audit_command, register_check,
                               unregister_check)
from catalogtool.protect.cipher import SubstituteCipher
from catalogtool.protect.session import COMMAND_REGISTRY
from catalogtool.records import assemble_record_for_write, dump_yaml

from tests.store_modes import StoreModeTestCase


def make_record(record_id="test-a1b2", **overrides):
    """A fictional record of the tests."""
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


def archived_record(record_id="test-a1b2", **overrides):
    """A fictional archived record of the tests."""
    record = make_record(record_id, status="archived", criticality="trivial")
    record["archive"] = {"date": "2025-01-01", "reason": "not used"}
    record.update(overrides)
    return record


class AuditTestCase(StoreModeTestCase):
    """The base class of the tests of the audit."""

    def write_record(self, record: dict, filename: str = None):
        if filename is None:
            filename = f"{record['id']}.yaml"
            if record.get("status") == "archived":
                filename = f"{record['id']}.archived.yaml"
        content = dump_yaml(assemble_record_for_write(record))
        self.write_text(filename, content)

    def run_audit(self, *args, **kwargs):
        """Run the audit command, return (code, stdout, stderr)."""
        out = io.StringIO()
        err = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = audit_command(self.store, *args, **kwargs)
        return code, out.getvalue(), err.getvalue()

    def lines(self, text):
        return [line for line in text.split("\n") if line.strip()]


# =============================================================================
# The framework (SPEC 4.8)
# =============================================================================

class TestAuditFramework(AuditTestCase):
    """The framework of the audit (SPEC 4.8)."""

    def setUp(self):
        super().setUp()
        self._dummy_added = False

    def tearDown(self):
        if self._dummy_added:
            unregister_check("Z99")
        super().tearDown()

    def add_dummy_check(self, status=STATUS_WARNING, text="dummy finding"):
        """Register a dummy check (the registry is extended with one function)."""
        def dummy_check(scope):
            return [Finding("Z99", status, text)]

        register_check("Z99", "Dummy check", dummy_check)
        self._dummy_added = True

    # --- the header lines ---------------------------------------------------

    def test_the_two_header_lines_are_always_printed(self):
        code, out, _ = self.run_audit()
        self.assertEqual(code, 0)
        lines = self.lines(out)
        self.assertEqual(lines[0], "archived not checked: 0")
        self.assertEqual(lines[1], "unreadable records skipped: 0")

    def test_the_header_lines_are_printed_with_the_details(self):
        self.add_dummy_check()
        code, out, _ = self.run_audit(details=["Z99"])
        self.assertEqual(code, 0)
        lines = self.lines(out)
        self.assertEqual(lines[0], "archived not checked: 0")
        self.assertEqual(lines[1], "unreadable records skipped: 0")

    def test_the_archived_and_the_unreadable_records_are_counted(self):
        self.write_record(archived_record("arch-a1b2"))
        self.write_text("bad-c3d4.yaml", "bad: [yaml")
        code, out, _ = self.run_audit()
        self.assertEqual(code, 0)
        lines = self.lines(out)
        self.assertEqual(lines[0], "archived not checked: 1")
        self.assertEqual(lines[1], "unreadable records skipped: 1")

    # --- the table ----------------------------------------------------------

    def test_the_table_has_the_header_and_the_checks(self):
        code, out, _ = self.run_audit()
        self.assertEqual(code, 0)
        lines = self.lines(out)
        self.assertIn("CODE | CHECK | STATUS | FINDINGS", lines[2])
        for code_name in ("A01", "A02", "A03", "A04"):
            self.assertTrue(any(line.startswith(code_name + " ")
                                for line in lines), code_name)

    def test_the_table_is_ordered_by_the_status(self):
        self.add_dummy_check(STATUS_ALERT)
        code, out, _ = self.run_audit()
        self.assertEqual(code, 1)
        lines = self.lines(out)
        table = [line for line in lines[2:-1] if "|" in line and
                 not line.startswith("CODE")]
        statuses = []
        for line in table:
            cells = [cell.strip() for cell in line.split("|")]
            statuses.append(cells[2])
        ranks = {"OK": 0, "WARNING": 1, "ALERT": 2}
        self.assertEqual(statuses, sorted(statuses, key=lambda s: ranks[s]))
        self.assertEqual(statuses[-1], "ALERT")

    def test_the_summary_is_the_last_line(self):
        code, out, _ = self.run_audit()
        self.assertEqual(code, 0)
        lines = self.lines(out)
        self.assertTrue(lines[-1].startswith("OK "))
        self.assertIn("WARNING ", lines[-1])
        self.assertIn("ALERT ", lines[-1])

    # --- the details --------------------------------------------------------

    def test_the_details_show_the_block_of_the_code(self):
        self.add_dummy_check(STATUS_WARNING, "the dummy finding")
        code, out, _ = self.run_audit(details=["Z99"])
        self.assertEqual(code, 0)
        lines = self.lines(out)
        self.assertIn("Z99 Dummy check WARNING", lines[2])
        self.assertIn("the dummy finding", out)

    def test_the_details_accept_several_codes(self):
        code, out, _ = self.run_audit(details=["A01", "A03"])
        self.assertEqual(code, 0)
        self.assertIn("A01 ", out)
        self.assertIn("A03 ", out)
        self.assertNotIn("A02 ", out)

    def test_the_details_accept_all(self):
        code, out, _ = self.run_audit(details=["all"])
        self.assertEqual(code, 0)
        for code_name in ("A01", "A02", "A03", "A04"):
            self.assertIn(f"{code_name} ", out)

    def test_the_details_are_ordered_by_the_status(self):
        self.add_dummy_check(STATUS_ALERT, "the dummy finding")
        code, out, _ = self.run_audit(details=["all"])
        self.assertEqual(code, 1)
        lines = self.lines(out)
        headers = [line for line in lines
                   if line and not line.startswith(" ")]
        headers = [line for line in headers
                   if line[:1] in ("A", "Z") and " " in line]
        ranks = {"OK": 0, "WARNING": 1, "ALERT": 2}
        statuses = [line.split()[-1] for line in headers]
        self.assertEqual(statuses, sorted(statuses, key=lambda s: ranks[s]))

    def test_the_summary_is_the_last_line_with_the_details(self):
        code, out, _ = self.run_audit(details=["all"])
        self.assertEqual(code, 0)
        lines = self.lines(out)
        self.assertTrue(lines[-1].startswith("OK "))

    def test_an_unknown_code_gives_the_exit_code_2(self):
        code, out, err = self.run_audit(details=["A99"])
        self.assertEqual(code, 2)
        self.assertIn("A99", out + err)

    def test_an_unknown_code_with_all_gives_the_exit_code_2(self):
        code, out, err = self.run_audit(details=["all", "A99"])
        self.assertEqual(code, 2)

    # --- the exit codes -----------------------------------------------------

    def test_the_exit_code_is_0_without_an_alert(self):
        self.write_record(make_record("a-a1b2"))
        code, _, _ = self.run_audit()
        self.assertEqual(code, 0)

    def test_the_exit_code_is_1_with_an_alert(self):
        self.add_dummy_check(STATUS_ALERT)
        code, _, _ = self.run_audit()
        self.assertEqual(code, 1)

    def test_the_exit_code_is_0_with_a_warning_without_strict(self):
        self.add_dummy_check(STATUS_WARNING)
        code, _, _ = self.run_audit()
        self.assertEqual(code, 0)

    def test_the_exit_code_is_1_with_a_warning_and_strict(self):
        self.add_dummy_check(STATUS_WARNING)
        code, _, _ = self.run_audit(strict=True)
        self.assertEqual(code, 1)

    def test_the_exit_code_is_1_with_an_alert_and_strict(self):
        self.add_dummy_check(STATUS_ALERT)
        code, _, _ = self.run_audit(strict=True)
        self.assertEqual(code, 1)

    # --- the read-only rule -------------------------------------------------

    def test_the_command_never_writes(self):
        self.write_record(make_record("a-a1b2"))
        before = self.file_names()
        code, _, _ = self.run_audit()
        self.assertEqual(code, 0)
        self.assertEqual(self.file_names(), before)
        self.assertEqual(self.temp_files(), [])


class TestAuditFrameworkEncrypted(TestAuditFramework):
    MODE = "encrypted"


# =============================================================================
# A01 (SPEC 4.8)
# =============================================================================

class TestA01(AuditTestCase):
    """A01: a critical record without `recovery`."""

    def a01_findings(self):
        from catalogtool.audit import evaluate, load_scope
        scope = load_scope(self.store)
        return evaluate(scope)["A01"]["findings"]

    def test_a_critical_record_without_recovery_is_a_warning(self):
        self.write_record(make_record("a-a1b2", criticality="critical",
                                      recovery=[]))
        findings = self.a01_findings()
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].status, STATUS_WARNING)
        self.assertIn("a-a1b2", findings[0].text)

    def test_a_critical_record_with_an_absent_recovery_is_a_warning(self):
        record = make_record("a-a1b2", criticality="critical")
        del record["recovery"]
        self.write_record(record)
        findings = self.a01_findings()
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].status, STATUS_WARNING)

    def test_a_critical_record_with_a_recovery_method_is_ok(self):
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            recovery=[{"type": "recovery_codes", "storage": "vault1"}]))
        self.assertEqual(self.a01_findings(), [])

    def test_a_non_critical_record_is_ignored(self):
        self.write_record(make_record("a-a1b2", criticality="useful",
                                      recovery=[]))
        self.write_record(make_record("b-c3d4", criticality="trivial",
                                      recovery=[]))
        self.assertEqual(self.a01_findings(), [])

    def test_an_archived_record_is_ignored(self):
        self.write_record(archived_record("a-a1b2", criticality="critical",
                                           recovery=[]))
        self.assertEqual(self.a01_findings(), [])


# =============================================================================
# A02 (SPEC 4.8)
# =============================================================================

class TestA02(AuditTestCase):
    """A02: a critical record without a main second factor."""

    def a02(self):
        from catalogtool.audit import evaluate, load_scope
        scope = load_scope(self.store)
        return evaluate(scope)["A02"]

    def test_a_critical_record_without_a_second_factor_is_an_alert(self):
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault1"}]))
        result = self.a02()
        self.assertEqual(result["status"], STATUS_ALERT)
        alerts = [f for f in result["findings"] if f.status == STATUS_ALERT]
        self.assertEqual(len(alerts), 1)
        self.assertIn("a-a1b2", alerts[0].text)

    def test_a_critical_record_with_a_main_second_factor_is_ok(self):
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[
                {"type": "password", "factor": "first", "role": "main",
                 "storage": "vault1"},
                {"type": "totp", "factor": "second", "role": "main",
                 "storage": "vault1"}]))
        result = self.a02()
        self.assertEqual(result["status"], STATUS_OK)

    def test_an_sso_only_record_is_exempt(self):
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "sso", "factor": "first", "role": "main",
                           "via": "b-c3d4"}]))
        result = self.a02()
        self.assertEqual(result["status"], STATUS_OK)
        self.assertEqual(result["findings"], [])

    def test_a_password_with_sso_is_not_exempt(self):
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[
                {"type": "password", "factor": "first", "role": "main",
                 "storage": "vault1"},
                {"type": "sso", "factor": "first", "role": "alternative",
                 "via": "b-c3d4"}]))
        result = self.a02()
        self.assertEqual(result["status"], STATUS_ALERT)

    def test_a_passkey_alone_is_not_exempt(self):
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "passkey", "factor": "first", "role": "main",
                           "storage": "vault1"}]))
        result = self.a02()
        self.assertEqual(result["status"], STATUS_ALERT)

    def test_an_alternative_in_the_first_factor_is_a_warning(self):
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[
                {"type": "password", "factor": "first", "role": "main",
                 "storage": "vault1"},
                {"type": "sso", "factor": "first", "role": "alternative",
                 "via": "b-c3d4"},
                {"type": "totp", "factor": "second", "role": "main",
                 "storage": "vault1"}]))
        result = self.a02()
        self.assertEqual(result["status"], STATUS_WARNING)
        warning = [f for f in result["findings"]
                   if f.status == STATUS_WARNING][0]
        self.assertIn("auth_methods[1]", warning.text)

    def test_an_alternative_in_the_second_factor_is_a_warning(self):
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[
                {"type": "password", "factor": "first", "role": "main",
                 "storage": "vault1"},
                {"type": "totp", "factor": "second", "role": "main",
                 "storage": "vault1"},
                {"type": "sms", "factor": "second", "role": "alternative",
                 "label": "phone-main"}]))
        result = self.a02()
        self.assertEqual(result["status"], STATUS_WARNING)
        warning = [f for f in result["findings"]
                   if f.status == STATUS_WARNING][0]
        self.assertIn("auth_methods[2]", warning.text)

    def test_a_clean_record_is_ok(self):
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[
                {"type": "password", "factor": "first", "role": "main",
                 "storage": "vault1"},
                {"type": "totp", "factor": "second", "role": "main",
                 "storage": "vault1"}]))
        self.assertEqual(self.a02()["status"], STATUS_OK)

    def test_a_hand_written_record_without_factor_and_role_is_suspicious(self):
        # The defaults are used: the password is first/main.
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "password", "storage": "vault1"},
                          {"type": "totp", "storage": "vault1"}]))
        result = self.a02()
        warnings = [f for f in result["findings"]
                    if f.status == STATUS_WARNING]
        self.assertTrue(warnings)
        self.assertIn("auth_methods[0]", warnings[0].text)
        self.assertIn("auth_methods[1]", warnings[0].text)
        self.assertIn("edit", warnings[0].text)

    def test_the_suspicious_block_comes_first(self):
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault1"},
                          {"type": "totp", "storage": "vault1"}]))
        result = self.a02()
        self.assertEqual(result["findings"][0].status, STATUS_WARNING)
        self.assertIn("auth_methods[1]", result["findings"][0].text)

    def test_an_other_method_without_a_factor_is_suspicious(self):
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault1"},
                          {"type": "other", "note": "a hand-written method"}]))
        result = self.a02()
        warnings = [f for f in result["findings"]
                    if f.status == STATUS_WARNING]
        self.assertTrue(warnings)
        self.assertIn("auth_methods[1]", warnings[0].text)

    def test_a_non_critical_record_is_not_checked(self):
        self.write_record(make_record(
            "a-a1b2", criticality="useful",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault2"}]))
        self.assertEqual(self.a02()["status"], STATUS_OK)


# =============================================================================
# A03 (SPEC 4.8)
# =============================================================================

class TestA03(AuditTestCase):
    """A03: the criticality against the `storage`."""

    def a03(self):
        from catalogtool.audit import evaluate, load_scope
        scope = load_scope(self.store)
        return evaluate(scope)["A03"]

    def test_a_critical_record_in_a_lower_vault_is_an_alert(self):
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault3"}]))
        result = self.a03()
        self.assertEqual(result["status"], STATUS_ALERT)
        self.assertIn("auth_methods[0]", result["findings"][0].text)
        self.assertIn("vault3", result["findings"][0].text)

    def test_a_critical_record_in_the_required_vault_is_ok(self):
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault1"}]))
        self.assertEqual(self.a03()["status"], STATUS_OK)

    def test_a_useful_record_in_a_higher_vault_is_a_warning(self):
        self.write_record(make_record(
            "a-a1b2", criticality="useful",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault1"}]))
        result = self.a03()
        self.assertEqual(result["status"], STATUS_WARNING)

    def test_a_useful_record_in_a_lower_vault_is_an_alert(self):
        self.write_record(make_record(
            "a-a1b2", criticality="useful",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault3"}]))
        self.assertEqual(self.a03()["status"], STATUS_ALERT)

    def test_a_trivial_record_in_vault1_is_a_warning(self):
        self.write_record(make_record(
            "a-a1b2", criticality="trivial",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault1"}]))
        self.assertEqual(self.a03()["status"], STATUS_WARNING)

    def test_a_trivial_record_in_vault3_is_ok(self):
        self.write_record(make_record(
            "a-a1b2", criticality="trivial",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault3"}]))
        self.assertEqual(self.a03()["status"], STATUS_OK)

    def test_the_methods_of_the_recovery_section_are_checked(self):
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault1"}],
            recovery=[{"type": "recovery_codes", "storage": "vault3"}]))
        result = self.a03()
        self.assertEqual(result["status"], STATUS_ALERT)
        self.assertIn("recovery[0]", result["findings"][0].text)

    def test_a_totp_in_a_lower_vault_is_an_alert(self):
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault1"},
                          {"type": "totp", "factor": "second", "role": "main",
                           "storage": "vault2"}]))
        self.assertEqual(self.a03()["status"], STATUS_ALERT)

    def test_a_totp_in_a_higher_vault_is_a_warning(self):
        self.write_record(make_record(
            "a-a1b2", criticality="trivial",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault3"},
                          {"type": "totp", "factor": "second", "role": "main",
                           "storage": "vault2"}]))
        result = self.a03()
        self.assertEqual(result["status"], STATUS_WARNING)
        self.assertIn("auth_methods[1]", result["findings"][0].text)

    def test_a_passkey_in_a_lower_vault_is_an_alert(self):
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "passkey", "factor": "first",
                           "role": "main", "storage": "vault2"}]))
        self.assertEqual(self.a03()["status"], STATUS_ALERT)

    def test_a_passkey_in_a_higher_vault_is_a_warning(self):
        self.write_record(make_record(
            "a-a1b2", criticality="trivial",
            auth_methods=[{"type": "passkey", "factor": "first",
                           "role": "main", "storage": "vault2"}]))
        self.assertEqual(self.a03()["status"], STATUS_WARNING)

    def test_a_recovery_codes_in_a_lower_vault_is_an_alert(self):
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault1"}],
            recovery=[{"type": "recovery_codes", "storage": "vault3"}]))
        self.assertEqual(self.a03()["status"], STATUS_ALERT)

    def test_a_recovery_codes_in_a_higher_vault_is_a_warning(self):
        self.write_record(make_record(
            "a-a1b2", criticality="trivial",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault3"}],
            recovery=[{"type": "recovery_codes", "storage": "vault1"}]))
        result = self.a03()
        self.assertEqual(result["status"], STATUS_WARNING)
        self.assertIn("recovery[0]", result["findings"][0].text)

    def test_the_required_vault_is_shown(self):
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault3"}]))
        self.assertIn("vault1", self.a03()["findings"][0].text)

    def test_an_archived_record_is_ignored(self):
        self.write_record(archived_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault3"}]))
        self.assertEqual(self.a03()["status"], STATUS_OK)


# =============================================================================
# A04 (SPEC 4.8)
# =============================================================================

class TestA04(AuditTestCase):
    """A04: the criticality against the `via` parents."""

    def a04(self):
        from catalogtool.audit import evaluate, load_scope
        scope = load_scope(self.store)
        return evaluate(scope)["A04"]

    def test_a_critical_child_of_a_lower_parent_is_an_alert(self):
        self.write_record(make_record("parent-a1b2", criticality="trivial"))
        self.write_record(make_record(
            "child-b2c3", criticality="critical",
            auth_methods=[{"type": "sso", "factor": "first", "role": "main",
                           "via": "parent-a1b2"}]))
        result = self.a04()
        self.assertEqual(result["status"], STATUS_ALERT)
        text = result["findings"][0].text
        self.assertIn("child-b2c3", text)
        self.assertIn("parent-a1b2", text)
        self.assertIn("sso", text)
        self.assertIn("auth_methods[0]", text)

    def test_a_useful_child_of_a_higher_parent_is_a_warning(self):
        self.write_record(make_record("parent-a1b2", criticality="critical"))
        self.write_record(make_record(
            "child-b2c3", criticality="useful",
            auth_methods=[{"type": "sso", "factor": "first", "role": "main",
                           "via": "parent-a1b2"}]))
        result = self.a04()
        self.assertEqual(result["status"], STATUS_WARNING)

    def test_equal_criticalities_give_no_finding(self):
        self.write_record(make_record("parent-a1b2", criticality="critical"))
        self.write_record(make_record(
            "child-b2c3", criticality="critical",
            auth_methods=[{"type": "sso", "factor": "first", "role": "main",
                           "via": "parent-a1b2"}]))
        self.assertEqual(self.a04()["status"], STATUS_OK)

    def test_the_type_account_recovery_is_checked(self):
        self.write_record(make_record("parent-a1b2", criticality="trivial"))
        self.write_record(make_record(
            "child-b2c3", criticality="critical",
            recovery=[{"type": "account_recovery", "via": "parent-a1b2"}]))
        result = self.a04()
        self.assertEqual(result["status"], STATUS_ALERT)
        self.assertIn("account_recovery", result["findings"][0].text)
        self.assertIn("recovery[0]", result["findings"][0].text)

    def test_the_type_account_recovery_in_the_other_direction(self):
        self.write_record(make_record("parent-a1b2", criticality="critical"))
        self.write_record(make_record(
            "child-b2c3", criticality="trivial",
            recovery=[{"type": "account_recovery", "via": "parent-a1b2"}]))
        result = self.a04()
        self.assertEqual(result["status"], STATUS_WARNING)
        self.assertIn("account_recovery", result["findings"][0].text)

    def test_the_type_code_delivery_is_checked(self):
        self.write_record(make_record("parent-a1b2", criticality="trivial"))
        self.write_record(make_record(
            "child-b2c3", criticality="critical",
            auth_methods=[{"type": "code_delivery", "factor": "second",
                           "role": "main", "via": "parent-a1b2"}]))
        result = self.a04()
        self.assertEqual(result["status"], STATUS_ALERT)
        self.assertIn("code_delivery", result["findings"][0].text)

    def test_the_type_code_delivery_in_the_other_direction(self):
        self.write_record(make_record("parent-a1b2", criticality="critical"))
        self.write_record(make_record(
            "child-b2c3", criticality="trivial",
            auth_methods=[{"type": "code_delivery", "factor": "second",
                           "role": "main", "via": "parent-a1b2"}]))
        result = self.a04()
        self.assertEqual(result["status"], STATUS_WARNING)
        self.assertIn("code_delivery", result["findings"][0].text)

    def test_the_type_sso_in_the_other_direction(self):
        self.write_record(make_record("parent-a1b2", criticality="critical"))
        self.write_record(make_record(
            "child-b2c3", criticality="trivial",
            auth_methods=[{"type": "sso", "factor": "first", "role": "main",
                           "via": "parent-a1b2"}]))
        result = self.a04()
        self.assertEqual(result["status"], STATUS_WARNING)
        self.assertIn("sso", result["findings"][0].text)

    def test_the_rank_difference_is_shown(self):
        self.write_record(make_record("parent-a1b2", criticality="trivial"))
        self.write_record(make_record(
            "child-b2c3", criticality="critical",
            auth_methods=[{"type": "sso", "factor": "first", "role": "main",
                           "via": "parent-a1b2"}]))
        self.assertIn("rank difference 2", self.a04()["findings"][0].text)

    def test_an_active_child_of_an_archived_parent_is_an_alert(self):
        self.write_record(archived_record("parent-a1b2",
                                           criticality="trivial"))
        self.write_record(make_record(
            "child-b2c3", criticality="critical",
            auth_methods=[{"type": "sso", "factor": "first", "role": "main",
                           "via": "parent-a1b2"}]))
        result = self.a04()
        self.assertEqual(result["status"], STATUS_ALERT)
        self.assertIn("parent-a1b2", result["findings"][0].text)

    def test_an_archived_child_is_skipped(self):
        self.write_record(make_record("parent-a1b2", criticality="trivial"))
        self.write_record(archived_record(
            "child-b2c3", criticality="critical",
            auth_methods=[{"type": "sso", "factor": "first", "role": "main",
                           "via": "parent-a1b2"}]))
        self.assertEqual(self.a04()["status"], STATUS_OK)

    def test_a_missing_parent_is_skipped(self):
        self.write_record(make_record(
            "child-b2c3", criticality="critical",
            auth_methods=[{"type": "sso", "factor": "first", "role": "main",
                           "via": "missing-d4e5"}]))
        self.assertEqual(self.a04()["status"], STATUS_OK)

    def test_an_unreadable_parent_is_skipped(self):
        self.write_text("parent-a1b2.yaml", "bad: [yaml")
        self.write_record(make_record(
            "child-b2c3", criticality="critical",
            auth_methods=[{"type": "sso", "factor": "first", "role": "main",
                           "via": "parent-a1b2"}]))
        self.assertEqual(self.a04()["status"], STATUS_OK)

    def test_a_parent_in_the_recovery_section_is_checked(self):
        self.write_record(make_record("parent-a1b2", criticality="trivial"))
        self.write_record(make_record(
            "child-b2c3", criticality="critical",
            recovery=[{"type": "sms", "label": "phone-main"}]))
        # A recovery method without a `via` gives no finding.
        self.assertEqual(self.a04()["status"], STATUS_OK)


# =============================================================================
# A05 (SPEC 4.8)
# =============================================================================

class TestA05(AuditTestCase):
    """A05: a password label shared between records."""

    def a05(self):
        from catalogtool.audit import evaluate, load_scope
        scope = load_scope(self.store)
        return evaluate(scope)["A05"]

    def test_a_shared_password_label_with_a_critical_record_is_an_alert(self):
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault1",
                           "label": "pw-a"}]))
        self.write_record(make_record(
            "b-c3d4", criticality="useful",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault2",
                           "label": "pw-a"}]))
        result = self.a05()
        self.assertEqual(result["status"], STATUS_ALERT)
        self.assertEqual(len(result["findings"]), 1)
        text = result["findings"][0].text
        self.assertIn("pw-a", text)
        self.assertIn("a-a1b2", text)
        self.assertIn("b-c3d4", text)

    def test_a_shared_password_label_without_a_critical_record_is_a_warning(self):
        self.write_record(make_record(
            "a-a1b2", criticality="useful",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault2",
                           "label": "pw-a"}]))
        self.write_record(make_record(
            "b-c3d4", criticality="trivial",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault3",
                           "label": "pw-a"}]))
        result = self.a05()
        self.assertEqual(result["status"], STATUS_WARNING)
        self.assertEqual(len(result["findings"]), 1)

    def test_a_label_of_an_sms_method_is_ignored(self):
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "sms", "factor": "second",
                           "role": "main", "label": "phone-main"}]))
        self.write_record(make_record(
            "b-c3d4", criticality="critical",
            auth_methods=[{"type": "sms", "factor": "second",
                           "role": "main", "label": "phone-main"}]))
        self.assertEqual(self.a05()["status"], STATUS_OK)

    def test_a_label_of_a_hardware_key_method_is_ignored(self):
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "hardware_key", "factor": "second",
                           "role": "main", "label": "yubikey-main"}]))
        self.write_record(make_record(
            "b-c3d4", criticality="critical",
            auth_methods=[{"type": "hardware_key", "factor": "second",
                           "role": "main", "label": "yubikey-main"}]))
        self.assertEqual(self.a05()["status"], STATUS_OK)

    def test_one_record_with_the_label_twice_is_not_a_group(self):
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault1",
                           "label": "pw-a"},
                          {"type": "password", "factor": "first",
                           "role": "alternative", "storage": "vault1",
                           "label": "pw-a"}]))
        self.assertEqual(self.a05()["status"], STATUS_OK)
        self.assertEqual(self.a05()["findings"], [])

    def test_a_password_without_a_label_is_ignored(self):
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault1"}]))
        self.write_record(make_record(
            "b-c3d4", criticality="critical",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault1"}]))
        self.assertEqual(self.a05()["status"], STATUS_OK)

    def test_an_archived_record_is_ignored(self):
        self.write_record(archived_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault1",
                           "label": "pw-a"}]))
        self.write_record(make_record(
            "b-c3d4", criticality="critical",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault1",
                           "label": "pw-a"}]))
        self.assertEqual(self.a05()["status"], STATUS_OK)


# =============================================================================
# A06 (SPEC 4.8)
# =============================================================================

class TestA06(AuditTestCase):
    """A06: an overdue rotation."""

    def setUp(self):
        super().setUp()
        # The clock of the tests: the 10th of March 2024.
        self._original_today = analytics.today
        analytics.today = lambda: datetime.date(2024, 3, 10)
        self.addCleanup(self._restore_today)

    def _restore_today(self):
        analytics.today = self._original_today

    def a06(self):
        from catalogtool.audit import evaluate, load_scope
        scope = load_scope(self.store)
        return evaluate(scope)["A06"]

    def test_a_method_overdue_is_a_warning(self):
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault1",
                           "rotation_days": 30, "rotated": "2024-01-01"}]))
        result = self.a06()
        self.assertEqual(result["status"], STATUS_WARNING)
        self.assertEqual(len(result["findings"]), 1)
        text = result["findings"][0].text
        self.assertIn("a-a1b2", text)
        self.assertIn("2024-01-01", text)
        self.assertIn("30", text)
        self.assertIn("2024-01-31", text)

    def test_a_method_on_the_due_day_is_not_overdue(self):
        # due = 2024-01-01 + 30 days = 2024-01-31; today is 2024-03-10, so
        # the due day itself is the 31st of January.
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault1",
                           "rotation_days": 30, "rotated": "2024-01-01"}]))
        analytics.today = lambda: datetime.date(2024, 1, 31)
        result = self.a06()
        self.assertEqual(result["status"], STATUS_OK)
        self.assertEqual(result["findings"], [])

    def test_a_method_the_day_after_the_due_day_is_overdue(self):
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault1",
                           "rotation_days": 30, "rotated": "2024-01-01"}]))
        analytics.today = lambda: datetime.date(2024, 2, 1)
        result = self.a06()
        self.assertEqual(result["status"], STATUS_WARNING)
        self.assertIn("1 days overdue", result["findings"][0].text)

    def test_a_method_without_the_rotation_data_is_ignored(self):
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault1"}]))
        self.assertEqual(self.a06()["status"], STATUS_OK)

    def test_a_method_without_a_storage_is_ignored(self):
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main",
                           "rotation_days": 30, "rotated": "2024-01-01"}]))
        self.assertEqual(self.a06()["status"], STATUS_OK)

    def test_an_archived_record_is_ignored(self):
        self.write_record(archived_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "password", "factor": "first",
                           "role": "main", "storage": "vault1",
                           "rotation_days": 30, "rotated": "2024-01-01"}]))
        self.assertEqual(self.a06()["status"], STATUS_OK)

    def test_the_method_of_the_recovery_section_is_checked(self):
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            recovery=[{"type": "recovery_codes", "storage": "vault1",
                       "rotation_days": 30, "rotated": "2024-01-01"}]))
        result = self.a06()
        self.assertEqual(result["status"], STATUS_WARNING)
        self.assertIn("recovery[0]", result["findings"][0].text)


# =============================================================================
# A07 (SPEC 4.8)
# =============================================================================

class TestA07(AuditTestCase):
    """A07: the cycles of the `via` graph."""

    def a07(self):
        from catalogtool.audit import evaluate, load_scope
        scope = load_scope(self.store)
        return evaluate(scope)["A07"]

    def write_ring(self, size, criticality="useful"):
        """Write a ring of `size` records (each depends on the next one)."""
        ids = [f"rec-{index}-a1b2" for index in range(size)]
        for position, record_id in enumerate(ids):
            parent = ids[(position + 1) % size]
            self.write_record(make_record(
                record_id, criticality=criticality,
                auth_methods=[{"type": "sso", "factor": "first",
                               "role": "main", "via": parent}]))

    def test_a_ring_of_five_is_one_finding(self):
        self.write_ring(5)
        result = self.a07()
        self.assertEqual(len(result["findings"]), 1)
        self.assertEqual(result["status"], STATUS_WARNING)
        text = result["findings"][0].text
        for index in range(5):
            self.assertIn(f"rec-{index}-a1b2", text)

    def test_a_three_cycle_with_a_critical_member_is_an_alert(self):
        ids = ["rec-0-a1b2", "rec-1-b2c3", "rec-2-c3d4"]
        criticalities = ["useful", "critical", "trivial"]
        for position, record_id in enumerate(ids):
            parent = ids[(position + 1) % 3]
            self.write_record(make_record(
                record_id, criticality=criticalities[position],
                auth_methods=[{"type": "sso", "factor": "first",
                               "role": "main", "via": parent}]))
        result = self.a07()
        self.assertEqual(len(result["findings"]), 1)
        self.assertEqual(result["status"], STATUS_ALERT)

    def test_a_two_cycle_without_a_critical_member_is_a_warning(self):
        self.write_record(make_record(
            "a-a1b2", criticality="useful",
            auth_methods=[{"type": "sso", "factor": "first", "role": "main",
                           "via": "b-b2c3"}]))
        self.write_record(make_record(
            "b-b2c3", criticality="trivial",
            auth_methods=[{"type": "sso", "factor": "first", "role": "main",
                           "via": "a-a1b2"}]))
        result = self.a07()
        self.assertEqual(len(result["findings"]), 1)
        self.assertEqual(result["status"], STATUS_WARNING)
        self.assertIn("a-a1b2", result["findings"][0].text)
        self.assertIn("b-b2c3", result["findings"][0].text)

    def test_an_edge_to_an_archived_record_is_ignored(self):
        # The archived record closes the ring, but it is not a node of the
        # graph of the active records, so there is no cycle.
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "sso", "factor": "first", "role": "main",
                           "via": "arch-b2c3"}]))
        self.write_record(archived_record(
            "arch-b2c3", criticality="trivial",
            auth_methods=[{"type": "sso", "factor": "first", "role": "main",
                           "via": "a-a1b2"}]))
        self.assertEqual(self.a07()["status"], STATUS_OK)

    def test_a_tree_has_no_cycle(self):
        self.write_record(make_record(
            "parent-a1b2", criticality="critical",
            auth_methods=[{"type": "sso", "factor": "first", "role": "main",
                           "via": "root-b2c3"}]))
        self.write_record(make_record(
            "root-b2c3", criticality="critical"))
        self.assertEqual(self.a07()["status"], STATUS_OK)

    def test_the_edges_of_the_group_are_shown(self):
        self.write_record(make_record(
            "a-a1b2", criticality="critical",
            auth_methods=[{"type": "sso", "factor": "first", "role": "main",
                           "via": "b-b2c3"}]))
        self.write_record(make_record(
            "b-b2c3", criticality="trivial",
            auth_methods=[{"type": "sso", "factor": "first", "role": "main",
                           "via": "a-a1b2"}]))
        text = self.a07()["findings"][0].text
        self.assertIn("auth_methods[0]", text)
        self.assertIn("sso", text)


# =============================================================================
# A08 (SPEC 4.8)
# =============================================================================

class TestA08(AuditTestCase):
    """A08: too many dependents."""

    def setUp(self):
        super().setUp()
        self._original_limits = settings.A08_MAX_DEPENDENTS
        settings.A08_MAX_DEPENDENTS = dict(self._original_limits)
        self.addCleanup(self._restore_limits)

    def _restore_limits(self):
        settings.A08_MAX_DEPENDENTS = self._original_limits

    def a08(self):
        from catalogtool.audit import evaluate, load_scope
        scope = load_scope(self.store)
        return evaluate(scope)["A08"]

    def write_anchor(self, record_id, criticality="critical", count=0,
                     child_criticality="trivial"):
        """Write an anchor record and `count` records that depend on it."""
        self.write_record(make_record(record_id, criticality=criticality))
        for index in range(count):
            self.write_record(make_record(
                f"child-{index}-b2c3", criticality=child_criticality,
                auth_methods=[{"type": "sso", "factor": "first",
                               "role": "main", "via": record_id}]))

    def test_a_critical_record_at_the_limit_has_no_finding(self):
        self.write_anchor("anchor-a1b2", criticality="critical", count=10)
        self.assertEqual(self.a08()["status"], STATUS_OK)

    def test_a_critical_record_over_the_limit_is_a_warning(self):
        self.write_anchor("anchor-a1b2", criticality="critical", count=11)
        result = self.a08()
        self.assertEqual(result["status"], STATUS_WARNING)
        self.assertEqual(len(result["findings"]), 1)
        text = result["findings"][0].text
        self.assertIn("anchor-a1b2", text)
        self.assertIn("11", text)
        self.assertIn("10", text)

    def test_a_useful_record_at_the_limit_has_no_finding(self):
        self.write_anchor("anchor-a1b2", criticality="useful", count=20)
        self.assertEqual(self.a08()["status"], STATUS_OK)

    def test_a_useful_record_over_the_limit_is_a_warning(self):
        self.write_anchor("anchor-a1b2", criticality="useful", count=21)
        self.assertEqual(self.a08()["status"], STATUS_WARNING)

    def test_a_trivial_record_has_no_limit(self):
        self.write_anchor("anchor-a1b2", criticality="trivial", count=30)
        self.assertEqual(self.a08()["status"], STATUS_OK)

    def test_the_breakdown_of_the_dependents_is_shown(self):
        self.write_record(make_record("anchor-a1b2", criticality="critical"))
        self.write_record(make_record(
            "child-0-b2c3", criticality="critical",
            auth_methods=[{"type": "sso", "factor": "first", "role": "main",
                           "via": "anchor-a1b2"}]))
        self.write_record(make_record(
            "child-1-b2c3", criticality="useful",
            auth_methods=[{"type": "sso", "factor": "first", "role": "main",
                           "via": "anchor-a1b2"}]))
        self.write_record(make_record(
            "child-2-b2c3", criticality="trivial",
            auth_methods=[{"type": "sso", "factor": "first", "role": "main",
                           "via": "anchor-a1b2"}]))
        settings.A08_MAX_DEPENDENTS = {"critical": 2, "useful": 20,
                                       "trivial": None}
        result = self.a08()
        self.assertEqual(result["status"], STATUS_WARNING)
        self.assertIn("1 critical, 1 useful, 1 trivial",
                      result["findings"][0].text)

    def test_the_transitive_dependents_are_counted_once(self):
        self.write_record(make_record("anchor-a1b2", criticality="critical"))
        self.write_record(make_record(
            "middle-b2c3", criticality="trivial",
            auth_methods=[{"type": "sso", "factor": "first", "role": "main",
                           "via": "anchor-a1b2"}]))
        self.write_record(make_record(
            "leaf-c3d4", criticality="trivial",
            auth_methods=[{"type": "sso", "factor": "first", "role": "main",
                           "via": "middle-b2c3"}]))
        settings.A08_MAX_DEPENDENTS = {"critical": 1, "useful": 20,
                                       "trivial": None}
        result = self.a08()
        self.assertEqual(len(result["findings"]), 1)
        self.assertIn("2 dependents", result["findings"][0].text)

    def test_an_archived_dependent_is_not_counted(self):
        self.write_record(make_record("anchor-a1b2", criticality="critical"))
        self.write_record(archived_record(
            "child-0-b2c3", criticality="trivial",
            auth_methods=[{"type": "sso", "factor": "first", "role": "main",
                           "via": "anchor-a1b2"}]))
        settings.A08_MAX_DEPENDENTS = {"critical": 1, "useful": 20,
                                       "trivial": None}
        self.assertEqual(self.a08()["status"], STATUS_OK)

    def test_a_substituted_settings_value_changes_the_result(self):
        self.write_anchor("anchor-a1b2", criticality="critical", count=3)
        # The default limit of a critical record is 10: no finding.
        self.assertEqual(self.a08()["status"], STATUS_OK)
        settings.A08_MAX_DEPENDENTS = {"critical": 2, "useful": 20,
                                       "trivial": None}
        self.assertEqual(self.a08()["status"], STATUS_WARNING)


# =============================================================================
# The command line and the shell session
# =============================================================================

class TestAuditOnTheCommandLine(unittest.TestCase):
    """The command `audit` on the command line (2.7, 4.8)."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.catalog_dir = Path(self.temp_dir) / "catalog"
        self.catalog_dir.mkdir()
        self.script_dir = Path(__file__).parent.parent

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def write_record(self, record: dict):
        content = dump_yaml(assemble_record_for_write(record))
        (self.catalog_dir / f"{record['id']}.yaml").write_text(
            content, encoding="utf-8")

    def run_cli(self, args: list):
        result = subprocess.run(
            [sys.executable, str(self.script_dir / "catalog.py")] + args,
            cwd=self.temp_dir,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        return result.returncode, result.stdout, result.stderr

    def test_the_audit_runs_from_the_command_line(self):
        self.write_record(make_record("a-a1b2"))
        code, out, err = self.run_cli(
            ["--catalog", str(self.catalog_dir), "audit"])
        self.assertEqual(code, 0, err)
        self.assertIn("archived not checked: 0", out)
        self.assertIn("CODE | CHECK | STATUS | FINDINGS", out)

    def test_the_details_work_from_the_command_line(self):
        self.write_record(make_record("a-a1b2"))
        code, out, err = self.run_cli(
            ["--catalog", str(self.catalog_dir), "audit", "--details", "A01"])
        self.assertEqual(code, 0, err)
        self.assertIn("A01 ", out)

    def test_an_unknown_code_gives_the_exit_code_2(self):
        code, out, err = self.run_cli(
            ["--catalog", str(self.catalog_dir), "audit", "--details", "A99"])
        self.assertEqual(code, 2)


class TestAuditInTheShell(unittest.TestCase):
    """The command `audit` in the shell session (SPEC 4.12)."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.root = Path(self.temp_dir)
        self.cipher = SubstituteCipher()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_the_audit_is_registered_in_the_shell(self):
        self.assertIn("audit", COMMAND_REGISTRY)

    def test_the_audit_runs_in_the_shell_session(self):
        from catalogtool.protect.session import ShellSession

        folder = self.root / "catalog"
        folder.mkdir()
        (folder / "test-a1b2.yaml").write_text(
            dump_yaml(assemble_record_for_write(make_record())),
            encoding="utf-8")

        lines = iter(["audit", "exit"])
        output = io.StringIO()
        errors = io.StringIO()

        def input_func(prompt):
            try:
                return next(lines)
            except StopIteration:
                raise EOFError()

        session = ShellSession(
            folder,
            cipher=self.cipher,
            input_func=input_func,
            output_func=output.write,
            error_func=errors.write,
        )
        with redirect_stdout(output), redirect_stderr(errors):
            code = session.run()
        self.assertEqual(code, 0)
        self.assertIn("CODE | CHECK | STATUS | FINDINGS", output.getvalue())


if __name__ == "__main__":
    unittest.main()
