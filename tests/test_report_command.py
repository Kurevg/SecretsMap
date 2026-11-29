# SPDX-License-Identifier: GPL-3.0-only
"""
Tests of the command `report` (SPEC 4.7): the dispatch, the unknown name,
the line of the unreadable records and the registration in the shell.
"""
import io
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from catalogtool.analytics import report_command
from catalogtool.protect.cipher import SubstituteCipher
from catalogtool.protect.session import COMMAND_REGISTRY
from catalogtool.records import assemble_record_for_write, dump_yaml

from tests.store_modes import StoreModeTestCase


def make_record(record_id="test-a1b2", **overrides):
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


class TestReportCommand(StoreModeTestCase):
    """The command `report` (SPEC 4.7)."""

    def write_record(self, record: dict):
        content = dump_yaml(assemble_record_for_write(record))
        self.write_text(f"{record['id']}.yaml", content)

    def run_report(self, *args, **kwargs):
        """Run the report command, return (code, stdout, stderr)."""
        out = io.StringIO()
        err = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = report_command(self.store, *args, **kwargs)
        return code, out.getvalue(), err.getvalue()

    # --- the dispatch -------------------------------------------------------

    def test_the_report_count_is_dispatched(self):
        self.write_record(make_record("a-a1b2", service="alpha"))
        code, out, _ = self.run_report("count", by="service")
        self.assertEqual(code, 0)
        self.assertIn("VALUE | COUNT", out)
        self.assertIn("alpha", out)

    def test_the_report_created_is_dispatched(self):
        self.write_record(make_record("a-a1b2"))
        code, out, _ = self.run_report("created")
        self.assertEqual(code, 0)
        self.assertIn("ID | CRITICALITY | CREATED | AGE_DAYS | TITLE", out)

    def test_the_report_auth_methods_is_dispatched(self):
        self.write_record(make_record("a-a1b2"))
        code, out, _ = self.run_report("auth-methods")
        self.assertEqual(code, 0)
        self.assertIn("ID | CRITICALITY | COUNT | TYPES", out)

    def test_an_unknown_report_name_gives_the_exit_code_2(self):
        code, out, err = self.run_report("nonexistent")
        self.assertEqual(code, 2)
        self.assertIn("Unknown report", err + out)

    # --- the unreadable records ---------------------------------------------

    def test_the_unreadable_line_is_printed_first(self):
        self.write_record(make_record("a-a1b2"))
        self.write_text("b-c3d4.yaml", "bad: [yaml")
        code, out, _ = self.run_report("count", by="service")
        self.assertEqual(code, 0)
        lines = [line for line in out.split("\n") if line.strip()]
        self.assertEqual(lines[0], "unreadable records skipped: 1")

    def test_the_unreadable_line_is_not_printed_when_there_is_none(self):
        self.write_record(make_record("a-a1b2"))
        code, out, _ = self.run_report("count", by="service")
        self.assertEqual(code, 0)
        self.assertNotIn("unreadable records skipped", out)

    # --- the read-only rule (SPEC 4.9) --------------------------------------

    def test_the_command_never_writes(self):
        self.write_record(make_record("a-a1b2"))
        before = sorted(self.file_names())
        code, _, _ = self.run_report("count", by="service")
        self.assertEqual(code, 0)
        self.assertEqual(sorted(self.file_names()), before)
        self.assertEqual(self.temp_files(), [])


class TestReportCommandEncrypted(TestReportCommand):
    MODE = "encrypted"


class TestReportInTheShell(unittest.TestCase):
    """The command `report` in the shell session (SPEC 4.12)."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.root = Path(self.temp_dir)
        self.cipher = SubstituteCipher()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_the_report_is_registered_in_the_shell(self):
        self.assertIn("report", COMMAND_REGISTRY)

    def test_the_report_runs_in_the_shell_session(self):
        from catalogtool.protect.session import ShellSession

        folder = self.root / "catalog"
        folder.mkdir()
        (folder / "test-a1b2.yaml").write_text(
            dump_yaml(assemble_record_for_write(make_record())),
            encoding="utf-8")

        lines = iter(["report count --by service", "exit"])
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
        self.assertIn("VALUE | COUNT", output.getvalue())
        self.assertIn("testservice", output.getvalue())


class TestReportOnTheCommandLine(unittest.TestCase):
    """The command `report` on the command line (2.7)."""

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

    def test_the_report_runs_from_the_command_line(self):
        self.write_record(make_record("a-a1b2", service="alpha"))
        code, out, err = self.run_cli(
            ["--catalog", str(self.catalog_dir), "report", "count", "--by", "service"])
        self.assertEqual(code, 0, err)
        self.assertIn("VALUE | COUNT", out)
        self.assertIn("alpha", out)

    def test_an_unknown_report_name_gives_the_exit_code_2(self):
        code, out, err = self.run_cli(
            ["--catalog", str(self.catalog_dir), "report", "nonexistent"])
        self.assertEqual(code, 2)
        self.assertIn("Unknown report", out + err)


if __name__ == "__main__":
    unittest.main()
