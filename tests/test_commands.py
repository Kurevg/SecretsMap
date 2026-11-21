"""
Tests for commands.py: find, children commands.
"""
import unittest
import tempfile
import shutil
import sys
from pathlib import Path
from io import StringIO

from catalogtool.commands import find_command, children_command
from catalogtool.model import generate_id
from catalogtool.store import write_file_atomic
from catalogtool.records import assemble_record_for_write, dump_yaml


def create_valid_record(record_id: str = None, **overrides) -> dict:
    if record_id is None:
        record_id = generate_id("test", set())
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
        "notes": ""
    }
    record.update(overrides)
    return record


class TestFindCommand(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.catalog_dir = Path(self.temp_dir) / "catalog"
        self.catalog_dir.mkdir()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def write_record(self, record: dict):
        content = dump_yaml(assemble_record_for_write(record))
        write_file_atomic(self.catalog_dir, f"{record['id']}.yaml", content)

    def capture_output(self, func, *args, **kwargs):
        old_stdout = sys.stdout
        sys.stdout = StringIO()
        try:
            result = func(*args, **kwargs)
            output = sys.stdout.getvalue()
            return result, output
        finally:
            sys.stdout = old_stdout

    def test_find_no_filters(self):
        self.write_record(create_valid_record("a-a1b2", title="Alpha"))
        self.write_record(create_valid_record("b-c3d4", title="Beta"))
        code, output = self.capture_output(find_command, self.catalog_dir)
        self.assertEqual(code, 0)
        self.assertIn("a-a1b2", output)
        self.assertIn("b-c3d4", output)
        self.assertIn("ID | STATUS | CRITICALITY | TITLE", output)

    def test_find_empty_result(self):
        self.write_record(create_valid_record("a-a1b2", title="Alpha"))
        code, output = self.capture_output(find_command, self.catalog_dir, status="archived")
        self.assertEqual(code, 0)
        self.assertIn("Ничего не найдено", output)

    def test_find_by_status(self):
        self.write_record(create_valid_record("a-a1b2", title="Alpha", status="active"))
        self.write_record(create_valid_record("b-c3d4", title="Beta", status="archived"))
        code, output = self.capture_output(find_command, self.catalog_dir, status="active")
        self.assertEqual(code, 0)
        self.assertIn("a-a1b2", output)
        self.assertNotIn("b-c3d4", output)

    def test_find_by_criticality(self):
        self.write_record(create_valid_record("a-a1b2", title="Alpha", criticality="critical"))
        self.write_record(create_valid_record("b-c3d4", title="Beta", criticality="trivial"))
        code, output = self.capture_output(find_command, self.catalog_dir, criticality="critical")
        self.assertEqual(code, 0)
        self.assertIn("a-a1b2", output)
        self.assertNotIn("b-c3d4", output)

    def test_find_by_method_type(self):
        self.write_record(create_valid_record("a-a1b2", title="Alpha", auth_methods=[{"type": "password", "storage": "vault3"}]))
        self.write_record(create_valid_record("b-c3d4", title="Beta", auth_methods=[{"type": "totp", "storage": "vault3"}]))
        code, output = self.capture_output(find_command, self.catalog_dir, method_type="password")
        self.assertEqual(code, 0)
        self.assertIn("a-a1b2", output)
        self.assertNotIn("b-c3d4", output)

    def test_find_by_label(self):
        self.write_record(create_valid_record("a-a1b2", title="Alpha", auth_methods=[{"type": "password", "storage": "vault3", "label": "pw-a"}]))
        self.write_record(create_valid_record("b-c3d4", title="Beta", auth_methods=[{"type": "password", "storage": "vault3", "label": "pw-b"}]))
        code, output = self.capture_output(find_command, self.catalog_dir, label="pw-a")
        self.assertEqual(code, 0)
        self.assertIn("a-a1b2", output)
        self.assertNotIn("b-c3d4", output)

    def test_find_by_via(self):
        self.write_record(create_valid_record("a-a1b2", title="Alpha"))
        self.write_record(create_valid_record("b-c3d4", title="Beta", auth_methods=[{"type": "sso", "via": "a-a1b2"}]))
        code, output = self.capture_output(find_command, self.catalog_dir, via="a-a1b2")
        self.assertEqual(code, 0)
        self.assertIn("b-c3d4", output)
        # a-a1b2 appears only as the matched via value, not as a record line
        record_lines = [ln for ln in output.strip().split("\n")[1:] if ln.strip()]
        self.assertEqual(len(record_lines), 1)
        self.assertTrue(record_lines[0].startswith("b-c3d4 |"))

    def test_find_by_storage(self):
        self.write_record(create_valid_record("a-a1b2", title="Alpha", auth_methods=[{"type": "password", "storage": "vault1"}]))
        self.write_record(create_valid_record("b-c3d4", title="Beta", auth_methods=[{"type": "password", "storage": "vault2"}]))
        code, output = self.capture_output(find_command, self.catalog_dir, storage="vault1")
        self.assertEqual(code, 0)
        self.assertIn("a-a1b2", output)
        self.assertNotIn("b-c3d4", output)

    def test_find_by_kind(self):
        self.write_record(create_valid_record("a-a1b2", title="Alpha", kind="email"))
        self.write_record(create_valid_record("b-c3d4", title="Beta", kind="bank"))
        code, output = self.capture_output(find_command, self.catalog_dir, kind="email")
        self.assertEqual(code, 0)
        self.assertIn("a-a1b2", output)
        self.assertNotIn("b-c3d4", output)

    def test_find_by_service(self):
        self.write_record(create_valid_record("a-a1b2", title="Alpha", service="gmail"))
        self.write_record(create_valid_record("b-c3d4", title="Beta", service="bank"))
        code, output = self.capture_output(find_command, self.catalog_dir, service="gmail")
        self.assertEqual(code, 0)
        self.assertIn("a-a1b2", output)
        self.assertNotIn("b-c3d4", output)

    def test_find_by_text(self):
        self.write_record(create_valid_record("a-a1b2", title="Alpha", notes="Alpha notes"))
        self.write_record(create_valid_record("b-c3d4", title="Beta", notes="Beta notes"))
        code, output = self.capture_output(find_command, self.catalog_dir, text="alpha")
        self.assertEqual(code, 0)
        self.assertIn("a-a1b2", output)
        self.assertNotIn("b-c3d4", output)

    def test_find_combined_filters(self):
        self.write_record(create_valid_record("a-a1b2", title="Alpha", status="active", criticality="critical"))
        self.write_record(create_valid_record("b-c3d4", title="Beta", status="active", criticality="trivial"))
        self.write_record(create_valid_record("c-e5f6", title="Gamma", status="archived", criticality="critical"))
        code, output = self.capture_output(find_command, self.catalog_dir, status="active", criticality="critical")
        self.assertEqual(code, 0)
        self.assertIn("a-a1b2", output)
        self.assertNotIn("b-c3d4", output)
        self.assertNotIn("c-e5f6", output)

    def test_find_method_filter_output_columns(self):
        """With method-level filters: one line per matching method with SECTION and TYPE."""
        self.write_record(create_valid_record("a-a1b2", title="Alpha", auth_methods=[
            {"type": "sms", "label": "phone-main"},
        ], recovery=[
            {"type": "sms", "label": "phone-main"},
        ]))
        code, output = self.capture_output(find_command, self.catalog_dir, label="phone-main")
        self.assertEqual(code, 0)
        self.assertIn("ID | STATUS | CRITICALITY | TITLE | SECTION | TYPE", output)
        self.assertIn("auth_methods", output)
        self.assertIn("recovery", output)
        # auth_methods line comes before recovery line
        self.assertLess(output.index("auth_methods"), output.index("recovery"))

    def test_find_method_filters_must_match_same_method(self):
        """Method-level filters must all be satisfied by the SAME method."""
        self.write_record(create_valid_record("a-a1b2", title="Alpha", auth_methods=[
            {"type": "password", "storage": "vault1"},
            {"type": "sms", "label": "pw-a"},
        ]))
        code, output = self.capture_output(find_command, self.catalog_dir, label="pw-a", storage="vault1")
        self.assertEqual(code, 0)
        self.assertIn("Ничего не найдено", output)

    def test_find_no_method_filters_unchanged(self):
        """Without method-level filters: one line per record with 4 columns."""
        self.write_record(create_valid_record("a-a1b2", title="Alpha", auth_methods=[
            {"type": "sms", "label": "phone-main"},
            {"type": "sms", "label": "phone-second"},
        ]))
        code, output = self.capture_output(find_command, self.catalog_dir)
        self.assertEqual(code, 0)
        self.assertIn("ID | STATUS | CRITICALITY | TITLE\n", output)
        lines = [ln for ln in output.strip().split("\n") if ln.strip()]
        self.assertEqual(len(lines), 2)  # header + one record line
        self.assertNotIn("SECTION", output)


class TestChildrenCommand(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.catalog_dir = Path(self.temp_dir) / "catalog"
        self.catalog_dir.mkdir()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def write_record(self, record: dict):
        content = dump_yaml(assemble_record_for_write(record))
        write_file_atomic(self.catalog_dir, f"{record['id']}.yaml", content)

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

    def test_children_basic(self):
        self.write_record(create_valid_record("a-a1b2", title="Alpha", auth_methods=[{"type": "sso", "via": "b-c3d4"}]))
        self.write_record(create_valid_record("b-c3d4", title="Beta"))
        code, output, error = self.capture_output(children_command, self.catalog_dir, "b-c3d4")
        self.assertEqual(code, 0)
        self.assertIn("a-a1b2", output)
        self.assertIn("Alpha", output)
        self.assertIn("auth_methods", output)
        self.assertIn("sso", output)

    def test_children_none(self):
        self.write_record(create_valid_record("a-a1b2", title="Alpha"))
        self.write_record(create_valid_record("b-c3d4", title="Beta"))
        code, output, error = self.capture_output(children_command, self.catalog_dir, "b-c3d4")
        self.assertEqual(code, 0)
        self.assertIn("Ничего не найдено", output)

    def test_children_nonexistent_id(self):
        self.write_record(create_valid_record("a-a1b2", title="Alpha"))
        code, output, error = self.capture_output(children_command, self.catalog_dir, "nonexistent")
        self.assertEqual(code, 1)
        self.assertIn("Запись не найдена", error)

    def test_children_from_recovery(self):
        self.write_record(create_valid_record("a-a1b2", title="Alpha", recovery=[{"type": "account_recovery", "via": "b-c3d4"}]))
        self.write_record(create_valid_record("b-c3d4", title="Beta"))
        code, output, error = self.capture_output(children_command, self.catalog_dir, "b-c3d4")
        self.assertEqual(code, 0)
        self.assertIn("a-a1b2", output)
        self.assertIn("recovery", output)
        self.assertIn("account_recovery", output)

    def test_children_sorted(self):
        self.write_record(create_valid_record("z-a1b2", title="Zeta", auth_methods=[{"type": "sso", "via": "target-a1b2"}]))
        self.write_record(create_valid_record("a-a1b2", title="Alpha", auth_methods=[{"type": "sso", "via": "target-a1b2"}]))
        self.write_record(create_valid_record("target-a1b2", title="Target"))
        code, output, error = self.capture_output(children_command, self.catalog_dir, "target-a1b2")
        self.assertEqual(code, 0)
        # Check order: a-a1b2 should come before z-a1b2
        alpha_pos = output.index("a-a1b2")
        zeta_pos = output.index("z-a1b2")
        self.assertLess(alpha_pos, zeta_pos)


if __name__ == "__main__":
    unittest.main()