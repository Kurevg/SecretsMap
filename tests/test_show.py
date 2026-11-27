"""
Tests for the show command (SPEC 2.7) and for the zero-based index base (2.6).
"""
import unittest
import tempfile
import shutil
import sys
from pathlib import Path
from io import StringIO

from catalogtool.commands import show_command
from catalogtool.store import write_file_atomic
from catalogtool.records import assemble_record_for_write, dump_yaml
from catalogtool.validate import validate_catalog

from tests.store_modes import StoreModeTestCase


def create_valid_record(record_id: str = None, **overrides) -> dict:
    """Create a valid record for testing."""
    record = {
        "schema_version": 1,
        "id": record_id or "test-a1b2",
        "title": "Test Record",
        "service": "testservice",
        "status": "active",
        "criticality": "trivial",
        "created": "2024-03-01",
        "auth_methods": [{"type": "password", "storage": "vault3"}],
        "recovery": [],
        "notes": ""
    }
    record.update(overrides)
    return record


class TestShowCommand(StoreModeTestCase):
    def write_record(self, record: dict, is_archived: bool = False):
        filename = f"{record['id']}.archived.yaml" if is_archived else f"{record['id']}.yaml"
        content = dump_yaml(assemble_record_for_write(record))
        self.write_text(filename, content)

    def capture_output(self, func, *args, **kwargs):
        old_stdout = sys.stdout
        old_stderr = sys.stderr
        sys.stdout = StringIO()
        sys.stderr = StringIO()
        try:
            result = func(*args, **kwargs)
            output = sys.stdout.getvalue()
            error = sys.stderr.getvalue()
            return result, output, error
        finally:
            sys.stdout = old_stdout
            sys.stderr = old_stderr

    # --- all fields of an active record -----------------------------------

    def test_show_prints_all_fields_of_an_active_record(self):
        record = create_valid_record(
            "test-a1b2",
            title="Main Bank",
            service="examplebank",
            kind="bank",
            criticality="critical",
            notes="some notes",
            auth_methods=[
                {"type": "password", "factor": "first", "role": "main",
                 "storage": "vault1", "label": "pw-a", "rotation_days": 365,
                 "rotated": "2025-06-01"},
                {"type": "sso", "factor": "first", "role": "alternative",
                 "via": "other-c3d4"},
            ],
            recovery=[
                {"type": "recovery_codes", "storage": "vault1"},
            ],
        )
        self.write_record(record)
        code, output, error = self.capture_output(show_command, self.store, "test-a1b2")
        self.assertEqual(code, 0)
        for expected in ("test-a1b2", "Main Bank", "examplebank", "bank",
                         "active", "critical", "2024-03-01", "some notes"):
            self.assertIn(expected, output)
        self.assertIn("password", output)
        self.assertIn("sso", output)
        self.assertIn("recovery_codes", output)
        self.assertIn("pw-a", output)

    def test_show_prints_the_archive_block_of_an_archived_record(self):
        record = create_valid_record(
            "test-a1b2",
            status="archived",
            criticality="trivial",
            archive={"date": "2025-01-15", "reason": "no longer used"},
        )
        self.write_record(record, is_archived=True)
        code, output, error = self.capture_output(show_command, self.store, "test-a1b2")
        self.assertEqual(code, 0)
        self.assertIn("archive", output)
        self.assertIn("2025-01-15", output)
        self.assertIn("no longer used", output)
        self.assertIn("archived", output)

    # --- method lines and indexes -----------------------------------------

    def test_show_method_lines_use_zero_based_indexes(self):
        record = create_valid_record(
            "test-a1b2",
            auth_methods=[
                {"type": "password", "storage": "vault3"},
                {"type": "totp", "storage": "vault3"},
                {"type": "sms", "label": "phone-main"},
            ],
            recovery=[
                {"type": "sms", "label": "phone-main"},
                {"type": "recovery_codes", "storage": "vault3"},
            ],
        )
        self.write_record(record)
        code, output, error = self.capture_output(show_command, self.store, "test-a1b2")
        self.assertEqual(code, 0)
        lines = output.split("\n")
        auth_lines = [ln for ln in lines if ln.strip().startswith("[")]
        self.assertEqual(len(auth_lines), 5)
        # The auth_methods section comes first, then recovery
        self.assertIn("[0] password", auth_lines[0])
        self.assertIn("[1] totp", auth_lines[1])
        self.assertIn("[2] sms", auth_lines[2])
        # The indexes restart in every section
        self.assertIn("[0] sms", auth_lines[3])
        self.assertIn("[1] recovery_codes", auth_lines[4])

    def test_show_empty_section_prints_none(self):
        record = create_valid_record("test-a1b2", auth_methods=[], recovery=[])
        self.write_record(record)
        code, output, error = self.capture_output(show_command, self.store, "test-a1b2")
        self.assertEqual(code, 0)
        self.assertIn("(none)", output)
        self.assertEqual(output.count("(none)"), 2)

    # --- unknown fields ----------------------------------------------------

    def test_show_prints_unknown_top_level_fields(self):
        record = create_valid_record("test-a1b2")
        record["description"] = "unknown field"
        record["custom_top"] = "another unknown field"
        # Written raw: the write layer never emits the removed fields
        self.write_text("test-a1b2.yaml", dump_yaml(record))
        code, output, error = self.capture_output(show_command, self.store, "test-a1b2")
        self.assertEqual(code, 0)
        self.assertIn("description", output)
        self.assertIn("custom_top", output)

    def test_show_prints_unknown_method_fields(self):
        record = create_valid_record("test-a1b2", auth_methods=[
            {"type": "password", "storage": "vault3", "required": True},
        ])
        self.write_text("test-a1b2.yaml", dump_yaml(record))
        code, output, error = self.capture_output(show_command, self.store, "test-a1b2")
        self.assertEqual(code, 0)
        self.assertIn("required", output)

    # --- refusals ----------------------------------------------------------

    def test_show_refuses_a_missing_record(self):
        code, output, error = self.capture_output(show_command, self.store, "nope-a1b2")
        self.assertEqual(code, 1)
        self.assertIn("not found", error)

    def test_show_refuses_an_unreadable_record(self):
        if self.MODE == "encrypted":
            # The container holds only UTF-8 strings: an unreadable record
            # cannot exist in the encrypted mode.
            self.skipTest("the encrypted mode cannot hold an unreadable record")
        (self.catalog_dir / "test-a1b2.yaml").write_bytes(b"\xff\xfe")
        code, output, error = self.capture_output(show_command, self.store, "test-a1b2")
        self.assertEqual(code, 1)
        self.assertIn("unreadable", error)

    # --- read-only ---------------------------------------------------------

    def test_show_writes_nothing(self):
        record = create_valid_record("test-a1b2")
        self.write_record(record)
        path = self.record_path("test-a1b2.yaml")
        before = path.read_bytes()
        before_names = sorted(p.name for p in path.parent.iterdir())
        code, output, error = self.capture_output(show_command, self.store, "test-a1b2")
        self.assertEqual(code, 0)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(sorted(p.name for p in path.parent.iterdir()), before_names)

    def test_show_prints_no_validate_report(self):
        self.write_record(create_valid_record("test-a1b2"))
        code, output, error = self.capture_output(show_command, self.store, "test-a1b2")
        self.assertEqual(code, 0)
        self.assertNotIn("errors 0, warnings 0", output)

    # --- the index base of the validate messages (2.6) ---------------------

    def test_validate_index_equals_the_index_shown_by_show(self):
        """The index of a validate message is the index shown by show."""
        record = create_valid_record(
            "test-a1b2",
            auth_methods=[
                {"type": "password", "storage": "vault3"},
                {"type": "sms", "label": ""},
            ],
            recovery=[
                {"type": "sms"},
            ],
        )
        self.write_record(record)

        messages, _ = validate_catalog(self.store)
        fields = [m.field for m in messages if m.code in ("E10", "E11")]
        # The error is in the second auth_methods method -> index 1
        self.assertIn("auth_methods[1].label", fields)
        # The error is in the first recovery method -> index 0
        self.assertIn("recovery[0].label", fields)

        code, output, error = self.capture_output(show_command, self.store, "test-a1b2")
        self.assertEqual(code, 0)
        lines = output.split("\n")
        auth_lines = [ln for ln in lines if ln.strip().startswith("[")]
        # show displays the same zero-based indexes
        self.assertIn("[0] password", auth_lines[0])
        self.assertIn("[1] sms", auth_lines[1])
        self.assertIn("[0] sms", auth_lines[2])


# The same tests in the encrypted mode (SPEC 3.13, test set 7)
class TestShowCommandEncrypted(TestShowCommand):
    MODE = "encrypted"


if __name__ == "__main__":
    unittest.main()
