"""
Tests for commands.py: find, children commands.
"""
import unittest
import tempfile
import shutil
import sys
import os
from pathlib import Path
from io import StringIO

from catalogtool.commands import find_command, children_command
from catalogtool.model import generate_id
from catalogtool.store import write_file_atomic
from catalogtool.records import assemble_record_for_write, dump_yaml

from tests.store_modes import StoreModeTestCase, encrypted_variant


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


class TestFindCommand(StoreModeTestCase):
    def write_record(self, record: dict):
        content = dump_yaml(assemble_record_for_write(record))
        self.write_text(f"{record['id']}.yaml", content)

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
        code, output = self.capture_output(find_command, self.store)
        self.assertEqual(code, 0)
        self.assertIn("a-a1b2", output)
        self.assertIn("b-c3d4", output)
        self.assertIn("ID | STATUS | CRITICALITY | TITLE", output)

    def test_find_empty_result(self):
        self.write_record(create_valid_record("a-a1b2", title="Alpha"))
        code, output = self.capture_output(find_command, self.store, status="archived")
        self.assertEqual(code, 0)
        self.assertIn("Nothing found", output)

    def test_find_by_status(self):
        self.write_record(create_valid_record("a-a1b2", title="Alpha", status="active"))
        self.write_record(create_valid_record("b-c3d4", title="Beta", status="archived"))
        code, output = self.capture_output(find_command, self.store, status="active")
        self.assertEqual(code, 0)
        self.assertIn("a-a1b2", output)
        self.assertNotIn("b-c3d4", output)

    def test_find_by_criticality(self):
        self.write_record(create_valid_record("a-a1b2", title="Alpha", criticality="critical"))
        self.write_record(create_valid_record("b-c3d4", title="Beta", criticality="trivial"))
        code, output = self.capture_output(find_command, self.store, criticality="critical")
        self.assertEqual(code, 0)
        self.assertIn("a-a1b2", output)
        self.assertNotIn("b-c3d4", output)

    def test_find_by_method_type(self):
        self.write_record(create_valid_record("a-a1b2", title="Alpha", auth_methods=[{"type": "password", "storage": "vault3"}]))
        self.write_record(create_valid_record("b-c3d4", title="Beta", auth_methods=[{"type": "totp", "storage": "vault3"}]))
        code, output = self.capture_output(find_command, self.store, method_type="password")
        self.assertEqual(code, 0)
        self.assertIn("a-a1b2", output)
        self.assertNotIn("b-c3d4", output)

    def test_find_by_label(self):
        self.write_record(create_valid_record("a-a1b2", title="Alpha", auth_methods=[{"type": "password", "storage": "vault3", "label": "pw-a"}]))
        self.write_record(create_valid_record("b-c3d4", title="Beta", auth_methods=[{"type": "password", "storage": "vault3", "label": "pw-b"}]))
        code, output = self.capture_output(find_command, self.store, label="pw-a")
        self.assertEqual(code, 0)
        self.assertIn("a-a1b2", output)
        self.assertNotIn("b-c3d4", output)

    def test_find_by_via(self):
        self.write_record(create_valid_record("a-a1b2", title="Alpha"))
        self.write_record(create_valid_record("b-c3d4", title="Beta", auth_methods=[{"type": "sso", "via": "a-a1b2"}]))
        code, output = self.capture_output(find_command, self.store, via="a-a1b2")
        self.assertEqual(code, 0)
        self.assertIn("b-c3d4", output)
        # a-a1b2 appears only as the matched via value, not as a record line
        record_lines = [ln for ln in output.strip().split("\n")[1:] if ln.strip()]
        self.assertEqual(len(record_lines), 1)
        self.assertTrue(record_lines[0].startswith("b-c3d4 |"))

    def test_find_by_storage(self):
        self.write_record(create_valid_record("a-a1b2", title="Alpha", auth_methods=[{"type": "password", "storage": "vault1"}]))
        self.write_record(create_valid_record("b-c3d4", title="Beta", auth_methods=[{"type": "password", "storage": "vault2"}]))
        code, output = self.capture_output(find_command, self.store, storage="vault1")
        self.assertEqual(code, 0)
        self.assertIn("a-a1b2", output)
        self.assertNotIn("b-c3d4", output)

    def test_find_by_kind(self):
        self.write_record(create_valid_record("a-a1b2", title="Alpha", kind="email"))
        self.write_record(create_valid_record("b-c3d4", title="Beta", kind="bank"))
        code, output = self.capture_output(find_command, self.store, kind="email")
        self.assertEqual(code, 0)
        self.assertIn("a-a1b2", output)
        self.assertNotIn("b-c3d4", output)

    def test_find_by_service(self):
        self.write_record(create_valid_record("a-a1b2", title="Alpha", service="gmail"))
        self.write_record(create_valid_record("b-c3d4", title="Beta", service="bank"))
        code, output = self.capture_output(find_command, self.store, service="gmail")
        self.assertEqual(code, 0)
        self.assertIn("a-a1b2", output)
        self.assertNotIn("b-c3d4", output)

    def test_find_by_text(self):
        self.write_record(create_valid_record("a-a1b2", title="Alpha", notes="Alpha notes"))
        self.write_record(create_valid_record("b-c3d4", title="Beta", notes="Beta notes"))
        code, output = self.capture_output(find_command, self.store, text="alpha")
        self.assertEqual(code, 0)
        self.assertIn("a-a1b2", output)
        self.assertNotIn("b-c3d4", output)

    def test_find_combined_filters(self):
        self.write_record(create_valid_record("a-a1b2", title="Alpha", status="active", criticality="critical"))
        self.write_record(create_valid_record("b-c3d4", title="Beta", status="active", criticality="trivial"))
        self.write_record(create_valid_record("c-e5f6", title="Gamma", status="archived", criticality="critical"))
        code, output = self.capture_output(find_command, self.store, status="active", criticality="critical")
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
        code, output = self.capture_output(find_command, self.store, label="phone-main")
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
        code, output = self.capture_output(find_command, self.store, label="pw-a", storage="vault1")
        self.assertEqual(code, 0)
        self.assertIn("Nothing found", output)

    def test_find_no_method_filters_unchanged(self):
        """Without method-level filters: one line per record with 4 columns."""
        self.write_record(create_valid_record("a-a1b2", title="Alpha", auth_methods=[
            {"type": "sms", "label": "phone-main"},
            {"type": "sms", "label": "phone-second"},
        ]))
        code, output = self.capture_output(find_command, self.store)
        self.assertEqual(code, 0)
        self.assertIn("ID | STATUS | CRITICALITY | TITLE\n", output)
        lines = [ln for ln in output.strip().split("\n") if ln.strip()]
        self.assertEqual(len(lines), 2)  # header + one record line
        self.assertNotIn("SECTION", output)


class TestChildrenCommand(StoreModeTestCase):
    def write_record(self, record: dict):
        content = dump_yaml(assemble_record_for_write(record))
        self.write_text(f"{record['id']}.yaml", content)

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
        code, output, error = self.capture_output(children_command, self.store, "b-c3d4")
        self.assertEqual(code, 0)
        self.assertIn("a-a1b2", output)
        self.assertIn("Alpha", output)
        self.assertIn("auth_methods", output)
        self.assertIn("sso", output)

    def test_children_none(self):
        self.write_record(create_valid_record("a-a1b2", title="Alpha"))
        self.write_record(create_valid_record("b-c3d4", title="Beta"))
        code, output, error = self.capture_output(children_command, self.store, "b-c3d4")
        self.assertEqual(code, 0)
        self.assertIn("Nothing found", output)

    def test_children_nonexistent_id(self):
        self.write_record(create_valid_record("a-a1b2", title="Alpha"))
        code, output, error = self.capture_output(children_command, self.store, "nonexistent")
        self.assertEqual(code, 1)
        self.assertIn("Record not found", error)

    def test_children_from_recovery(self):
        self.write_record(create_valid_record("a-a1b2", title="Alpha", recovery=[{"type": "account_recovery", "via": "b-c3d4"}]))
        self.write_record(create_valid_record("b-c3d4", title="Beta"))
        code, output, error = self.capture_output(children_command, self.store, "b-c3d4")
        self.assertEqual(code, 0)
        self.assertIn("a-a1b2", output)
        self.assertIn("recovery", output)
        self.assertIn("account_recovery", output)

    def test_children_sorted(self):
        self.write_record(create_valid_record("z-a1b2", title="Zeta", auth_methods=[{"type": "sso", "via": "target-a1b2"}]))
        self.write_record(create_valid_record("a-a1b2", title="Alpha", auth_methods=[{"type": "sso", "via": "target-a1b2"}]))
        self.write_record(create_valid_record("target-a1b2", title="Target"))
        code, output, error = self.capture_output(children_command, self.store, "target-a1b2")
        self.assertEqual(code, 0)
        # Check order: a-a1b2 should come before z-a1b2
        alpha_pos = output.index("a-a1b2")
        zeta_pos = output.index("z-a1b2")
        self.assertLess(alpha_pos, zeta_pos)


# The same tests in the encrypted mode (SPEC 3.13, test set 7)
class TestFindCommandEncrypted(TestFindCommand):
    MODE = "encrypted"


class TestChildrenCommandEncrypted(TestChildrenCommand):
    MODE = "encrypted"


class TestCLIParameters(unittest.TestCase):
    """Parameter parsing and exit codes (SPEC 3.13, change 12)."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.catalog_dir = Path(self.temp_dir) / "catalog"
        self.catalog_dir.mkdir()
        self.script_dir = Path(__file__).parent.parent  # catalog-scripts/

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def run_cli(self, args: list, env: dict = None) -> tuple[int, str, str]:
        """Run catalog.py with args, return (exit_code, stdout, stderr)."""
        import subprocess
        test_env = os.environ.copy()
        test_env.pop("CATALOG_DIR", None)
        if env:
            test_env.update(env)
        result = subprocess.run(
            [sys.executable, str(self.script_dir / "catalog.py")] + args,
            cwd=self.temp_dir,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=test_env,
        )
        return result.returncode, result.stdout, result.stderr

    def test_encrypt_catalog_missing_args(self):
        code, out, err = self.run_cli(["encrypt-catalog"])
        self.assertEqual(code, 2)
        self.assertIn("error", err.lower())

    def test_encrypt_catalog_nonexistent_src(self):
        code, out, err = self.run_cli(["encrypt-catalog", "nonexistent", "out.age"])
        self.assertEqual(code, 1)
        self.assertIn("does not exist", err)

    def test_encrypt_catalog_existing_dst(self):
        src = Path(self.temp_dir) / "src"
        src.mkdir()
        dst = Path(self.temp_dir) / "dst.age"
        dst.write_text("x")
        code, out, err = self.run_cli(["encrypt-catalog", str(src), str(dst)])
        self.assertEqual(code, 1)
        self.assertIn("already exists", err)

    def test_decrypt_catalog_missing_args(self):
        code, out, err = self.run_cli(["decrypt-catalog"])
        self.assertEqual(code, 2)
        self.assertIn("error", err.lower())

    def test_decrypt_catalog_nonexistent_src(self):
        code, out, err = self.run_cli(["decrypt-catalog", "nonexistent.age", "outdir"])
        self.assertEqual(code, 1)
        self.assertIn("does not exist", err)

    def test_decrypt_catalog_nonexistent_dst(self):
        code, out, err = self.run_cli(["decrypt-catalog", "src.age", "nonexistent"])
        self.assertEqual(code, 1)
        self.assertIn("does not exist", err)

    def test_decrypt_catalog_nonempty_dst(self):
        src = Path(self.temp_dir) / "src.age"
        src.write_text("x")
        dst = Path(self.temp_dir) / "dst"
        dst.mkdir()
        (dst / "x").write_text("y")
        code, out, err = self.run_cli(["decrypt-catalog", str(src), str(dst)])
        self.assertEqual(code, 1)
        self.assertIn("not empty", err)

    def test_a_nonexistent_catalog_path_is_an_error(self):
        code, out, err = self.run_cli(
            ["--catalog", str(Path(self.temp_dir) / "missing"), "validate"])
        self.assertEqual(code, 2)
        self.assertIn("does not exist", err)

    def test_change_passphrase_on_folder(self):
        code, out, err = self.run_cli(["--catalog", str(self.catalog_dir), "change-passphrase"])
        self.assertEqual(code, 1)
        self.assertIn("encrypted mode", err)

    def test_shell_on_a_nonexistent_path(self):
        code, out, err = self.run_cli(
            ["--catalog", str(Path(self.temp_dir) / "missing"), "shell"])
        self.assertEqual(code, 2)
        self.assertIn("does not exist", err)

    def test_a_file_without_the_age_header_is_not_an_encrypted_catalog(self):
        plain = Path(self.temp_dir) / "plain.age"
        plain.write_text("this is not an age file")
        code, out, err = self.run_cli(["--catalog", str(plain), "validate"])
        self.assertEqual(code, 1)
        self.assertIn("not an encrypted catalog", err)

    def test_invalid_command(self):
        code, out, err = self.run_cli(["invalid-command"])
        self.assertEqual(code, 2)
        self.assertIn("invalid choice", err.lower())


if __name__ == "__main__":
    unittest.main()