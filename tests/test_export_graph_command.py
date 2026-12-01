# SPDX-License-Identifier: GPL-3.0-only
"""
The command part of test set 8 of 4.14: `export-graph` (SPEC 4.10) and its
form in the shell session (SPEC 4.12).
"""
import io
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from catalogtool.export_graph import (
    WARNING_EXPORT,
    export_graph_command,
)
from catalogtool.protect.cipher import SubstituteCipher
from catalogtool.protect.container import encode_container
from catalogtool.protect.session import COMMAND_REGISTRY, ShellSession
from catalogtool.records import assemble_record_for_write, dump_yaml
from catalogtool.settings import EXPORT_DIR_NAME, EXPORT_MARKER_NAME


PASSPHRASE = "correct horse battery staple and more words"


def make_record(record_id="test-a1b2", **overrides):
    """A fictional record."""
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


class ScriptedInput:
    """An input function that returns the given lines in order."""

    def __init__(self, lines):
        self.lines = list(lines)
        self.prompts = []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        if not self.lines:
            raise EOFError()
        return self.lines.pop(0)


class ExportGraphTestCase(unittest.TestCase):
    """The temporary directory and the captured output."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.root = Path(self.temp_dir)
        self.catalog = self.root / "catalog"
        self.catalog.mkdir()
        self.dst = self.root / "export"
        self.dst.mkdir()
        self.cipher = SubstituteCipher()
        self.output = io.StringIO()
        self.error = io.StringIO()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def write_record(self, record, archived=False):
        """Write a record file into the catalog folder."""
        name = (f"{record['id']}.archived.yaml" if archived
                else f"{record['id']}.yaml")
        (self.catalog / name).write_text(
            dump_yaml(assemble_record_for_write(record)), encoding="utf-8")
        return name

    def make_encrypted(self, files=None):
        """Create an encrypted catalog file and return its path."""
        path = self.root / "catalog.age"
        path.write_bytes(self.cipher.encrypt(
            encode_container(files or {}), PASSPHRASE))
        return path

    def run_export(self, **kwargs):
        """Run the command and capture its output."""
        options = dict(input_func=lambda prompt: "export")
        options.update(kwargs)
        with redirect_stdout(self.output), redirect_stderr(self.error):
            code = export_graph_command(self.dst, **options)
        return code

    @property
    def out(self):
        return self.output.getvalue()

    @property
    def err(self):
        return self.error.getvalue()

    @property
    def target(self):
        return self.dst / EXPORT_DIR_NAME


class TestExportGraphCommand(ExportGraphTestCase):
    """The command `export-graph DST_DIR` (4.10)."""

    def test_the_folder_the_marker_and_the_files_are_created(self):
        self.write_record(make_record("test-a1b2"))
        code = self.run_export(catalog_path=self.catalog)
        self.assertEqual(code, 0)
        self.assertTrue(self.target.is_dir())
        self.assertTrue((self.target / EXPORT_MARKER_NAME).is_file())
        self.assertEqual((self.target / EXPORT_MARKER_NAME).read_text(), "")
        self.assertTrue((self.target / "test-a1b2.md").is_file())

    def test_the_content_of_the_file(self):
        self.write_record(make_record("test-a1b2", criticality="critical"))
        code = self.run_export(catalog_path=self.catalog)
        self.assertEqual(code, 0)
        self.assertEqual((self.target / "test-a1b2.md").read_text(encoding="utf-8"),
                         "#critical\n")

    def test_the_count_and_the_path_are_printed(self):
        self.write_record(make_record("test-a1b2"))
        code = self.run_export(catalog_path=self.catalog)
        self.assertEqual(code, 0)
        self.assertIn("1", self.out)
        self.assertIn(str(self.target), self.out)

    def test_the_warning_is_printed(self):
        self.write_record(make_record("test-a1b2"))
        code = self.run_export(catalog_path=self.catalog)
        self.assertEqual(code, 0)
        self.assertIn(WARNING_EXPORT, self.out)

    def test_an_existing_folder_is_refused(self):
        self.write_record(make_record("test-a1b2"))
        self.target.mkdir()
        code = self.run_export(catalog_path=self.catalog)
        self.assertEqual(code, 1)
        self.assertIn("already exists", self.err)
        self.assertEqual(list(self.target.iterdir()), [])

    def test_a_missing_destination_is_refused(self):
        self.write_record(make_record("test-a1b2"))
        missing = self.root / "missing"
        code = 0
        with redirect_stdout(self.output), redirect_stderr(self.error):
            code = export_graph_command(missing, catalog_path=self.catalog,
                                        input_func=lambda prompt: "export")
        self.assertEqual(code, 1)
        self.assertIn("does not exist", self.err)
        self.assertFalse(missing.exists())

    def test_the_passphrase_is_not_asked_when_the_cheap_checks_fail(self):
        """The cheap checks come before the passphrase (4.10, step 1)."""
        asked = []
        path = self.make_encrypted({"test-a1b2.yaml":
                                    dump_yaml(assemble_record_for_write(
                                        make_record("test-a1b2")))})
        self.target.mkdir()
        code = self.run_export(
            catalog_path=path,
            cipher=self.cipher,
            passphrase_source=lambda: asked.append(1) or PASSPHRASE,
        )
        self.assertEqual(code, 1)
        self.assertEqual(asked, [])

    def test_the_passphrase_is_not_asked_when_the_destination_is_missing(self):
        asked = []
        missing = self.root / "missing"
        path = self.make_encrypted({"test-a1b2.yaml":
                                    dump_yaml(assemble_record_for_write(
                                        make_record("test-a1b2")))})
        with redirect_stdout(self.output), redirect_stderr(self.error):
            code = export_graph_command(
                missing,
                catalog_path=path,
                cipher=self.cipher,
                passphrase_source=lambda: asked.append(1) or PASSPHRASE)
        self.assertEqual(code, 1)
        self.assertEqual(asked, [])

    def test_the_passphrase_is_asked_in_the_encrypted_mode(self):
        path = self.make_encrypted({"test-a1b2.yaml":
                                    dump_yaml(assemble_record_for_write(
                                        make_record("test-a1b2")))})
        asked = []
        code = self.run_export(
            catalog_path=path,
            cipher=self.cipher,
            passphrase_source=lambda: asked.append(1) or PASSPHRASE,
        )
        self.assertEqual(code, 0)
        self.assertEqual(len(asked), 1)
        self.assertTrue((self.target / "test-a1b2.md").is_file())

    def test_the_word_export_is_asked(self):
        self.write_record(make_record("test-a1b2"))
        asked = []

        def input_func(prompt):
            asked.append(prompt)
            return "export"

        code = self.run_export(catalog_path=self.catalog, input_func=input_func)
        self.assertEqual(code, 0)
        self.assertEqual(len(asked), 1)
        self.assertIn("export", asked[0])

    def test_a_wrong_word_creates_nothing(self):
        self.write_record(make_record("test-a1b2"))
        code = self.run_export(catalog_path=self.catalog,
                               input_func=lambda prompt: "yes")
        self.assertEqual(code, 1)
        self.assertFalse(self.target.exists())

    def test_the_word_is_required_under_no_input(self):
        """--no-input does not bypass the word (4.10, step 4)."""
        self.write_record(make_record("test-a1b2"))
        code = self.run_export(catalog_path=self.catalog, no_input=True,
                               input_func=lambda prompt: "yes")
        self.assertEqual(code, 1)
        self.assertFalse(self.target.exists())

    def test_no_terminal_gives_the_exit_code_1(self):
        """Without a terminal the confirmation is refused."""
        self.write_record(make_record("test-a1b2"))
        original_stdin = sys.stdin
        sys.stdin = io.StringIO("")  # not a terminal
        try:
            code = self.run_export(catalog_path=self.catalog, input_func=None)
        finally:
            sys.stdin = original_stdin
        self.assertEqual(code, 1)
        self.assertFalse(self.target.exists())
        self.assertIn("No terminal", self.err)

    def test_the_files_are_written_directly(self):
        """No temporary file is left behind (4.10, step 5)."""
        self.write_record(make_record("test-a1b2"))
        code = self.run_export(catalog_path=self.catalog)
        self.assertEqual(code, 0)
        leftovers = [p.name for p in self.target.iterdir()
                     if p.name.endswith(".tmp")]
        self.assertEqual(leftovers, [])

    def test_the_files_are_utf8_with_newlines(self):
        self.write_record(make_record("test-a1b2"))
        code = self.run_export(catalog_path=self.catalog)
        self.assertEqual(code, 0)
        raw = (self.target / "test-a1b2.md").read_bytes()
        self.assertNotIn(b"\r\n", raw)
        raw.decode("utf-8")

    def test_the_archived_record_is_exported(self):
        self.write_record(make_record("test-a1b2", status="archived",
                                      criticality="trivial"), archived=True)
        code = self.run_export(catalog_path=self.catalog)
        self.assertEqual(code, 0)
        self.assertEqual((self.target / "test-a1b2.md").read_text(encoding="utf-8"),
                         "#trivial #archived\n")

    def test_an_unreadable_record_gives_a_node(self):
        self.write_record(make_record("test-a1b2"))
        (self.catalog / "test-c3d4.yaml").write_bytes(b"\xff\xfe\x00")
        code = self.run_export(catalog_path=self.catalog)
        self.assertEqual(code, 0)
        self.assertEqual((self.target / "test-c3d4.md").read_text(encoding="utf-8"),
                         "#unreadable\n")

    def test_the_catalog_is_not_changed(self):
        self.write_record(make_record("test-a1b2"))
        before = sorted(p.name for p in self.catalog.iterdir())
        code = self.run_export(catalog_path=self.catalog)
        self.assertEqual(code, 0)
        self.assertEqual(sorted(p.name for p in self.catalog.iterdir()), before)

    def test_the_encrypted_mode_writes_the_same_files(self):
        """Both stores give the same result."""
        self.write_record(make_record("test-a1b2", criticality="useful"))
        code = self.run_export(catalog_path=self.catalog)
        self.assertEqual(code, 0)
        plain = (self.target / "test-a1b2.md").read_text(encoding="utf-8")

        path = self.make_encrypted({"test-a1b2.yaml":
                                    dump_yaml(assemble_record_for_write(
                                        make_record("test-a1b2",
                                                    criticality="useful")))})
        shutil.rmtree(self.target)
        code = self.run_export(catalog_path=path, cipher=self.cipher,
                               passphrase_source=lambda: PASSPHRASE)
        self.assertEqual(code, 0)
        encrypted = (self.target / "test-a1b2.md").read_text(encoding="utf-8")
        self.assertEqual(plain, encrypted)


class TestExportGraphInTheShell(ExportGraphTestCase):
    """The command `export-graph` in the shell session (4.12)."""

    def session(self, path, lines, reentry=None, **kwargs):
        """Run a session with the given input lines."""
        options = dict(
            cipher=self.cipher,
            passphrase_source=lambda: PASSPHRASE,
            input_func=ScriptedInput(lines),
            output_func=self.output.write,
            error_func=self.error.write,
        )
        if reentry is not None:
            options["reentry_prompt_source"] = reentry
        options.update(kwargs)
        session = ShellSession(path, **options)
        with redirect_stdout(self.output), redirect_stderr(self.error):
            code = session.run()
        return code

    def test_the_command_is_registered_in_the_shell(self):
        self.assertIn("export-graph", COMMAND_REGISTRY)

    def test_no_word_is_asked_in_the_encrypted_mode(self):
        """The repeated passphrase replaces the word (4.12)."""
        path = self.make_encrypted({"test-a1b2.yaml":
                                    dump_yaml(assemble_record_for_write(
                                        make_record("test-a1b2")))})
        asked = []

        def reentry(prompt):
            asked.append(prompt)
            return PASSPHRASE

        code = self.session(path, [f"export-graph {self.dst}", "exit"], reentry)
        self.assertEqual(code, 0)
        self.assertEqual(len(asked), 1)
        self.assertNotIn("export", asked[0].lower())
        self.assertTrue((self.target / "test-a1b2.md").is_file())

    def test_a_wrong_passphrase_refuses_and_the_session_goes_on(self):
        path = self.make_encrypted({"test-a1b2.yaml":
                                    dump_yaml(assemble_record_for_write(
                                        make_record("test-a1b2")))})
        code = self.session(path, [f"export-graph {self.dst}",
                                   "show test-a1b2", "exit"],
                             lambda prompt: "a wrong passphrase here")
        self.assertEqual(code, 0)
        self.assertFalse(self.target.exists())
        # The session goes on: the next command worked
        self.assertIn("test-a1b2", self.out)

    def test_the_warning_is_printed_in_the_shell(self):
        path = self.make_encrypted({"test-a1b2.yaml":
                                    dump_yaml(assemble_record_for_write(
                                        make_record("test-a1b2")))})
        code = self.session(path, [f"export-graph {self.dst}", "exit"],
                             lambda prompt: PASSPHRASE)
        self.assertEqual(code, 0)
        self.assertIn(WARNING_EXPORT, self.out)

    def test_the_plain_folder_mode_asks_the_word(self):
        self.write_record(make_record("test-a1b2"))
        code = self.session(self.catalog, [f"export-graph {self.dst}", "exit"])
        self.assertEqual(code, 0)
        # The scripted input gave "exit" as the answer to the word: the
        # export was cancelled.
        self.assertFalse(self.target.exists())

    def test_the_plain_folder_mode_works_with_the_word(self):
        self.write_record(make_record("test-a1b2"))
        code = self.session(self.catalog,
                            [f"export-graph {self.dst}", "export", "exit"])
        self.assertEqual(code, 0)
        self.assertTrue((self.target / "test-a1b2.md").is_file())

    def test_the_plain_folder_mode_asks_no_passphrase(self):
        self.write_record(make_record("test-a1b2"))
        asked = []

        def passphrase_source():
            asked.append(1)
            return PASSPHRASE

        code = self.session(self.catalog,
                            [f"export-graph {self.dst}", "export", "exit"],
                            passphrase_source=passphrase_source)
        self.assertEqual(code, 0)
        self.assertEqual(asked, [])

    def test_an_existing_folder_is_refused_in_the_shell(self):
        path = self.make_encrypted({"test-a1b2.yaml":
                                    dump_yaml(assemble_record_for_write(
                                        make_record("test-a1b2")))})
        self.target.mkdir()
        code = self.session(path, [f"export-graph {self.dst}", "exit"],
                             lambda prompt: PASSPHRASE)
        self.assertEqual(code, 0)
        self.assertIn("already exists", self.err)
        self.assertEqual(list(self.target.iterdir()), [])

    def test_a_missing_destination_is_refused_in_the_shell(self):
        path = self.make_encrypted({"test-a1b2.yaml":
                                    dump_yaml(assemble_record_for_write(
                                        make_record("test-a1b2")))})
        missing = self.root / "missing"
        code = self.session(path, [f"export-graph {missing}", "exit"],
                             lambda prompt: PASSPHRASE)
        self.assertEqual(code, 0)
        self.assertIn("does not exist", self.err)
        self.assertFalse(missing.exists())

    def test_the_passphrase_is_not_asked_when_the_cheap_checks_fail(self):
        asked = []
        path = self.make_encrypted({})
        self.target.mkdir()
        code = self.session(path, [f"export-graph {self.dst}", "exit"],
                             lambda prompt: asked.append(1) or PASSPHRASE)
        self.assertEqual(code, 0)
        self.assertEqual(asked, [])


class TestExportGraphOnTheCommandLine(unittest.TestCase):
    """The command `export-graph` on the command line (4.10)."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.root = Path(self.temp_dir)
        self.catalog_dir = self.root / "catalog"
        self.catalog_dir.mkdir()
        self.dst = self.root / "out"
        self.dst.mkdir()
        self.script_dir = Path(__file__).parent.parent

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def write_record(self, record: dict):
        (self.catalog_dir / f"{record['id']}.yaml").write_text(
            dump_yaml(assemble_record_for_write(record)), encoding="utf-8")

    def run_cli(self, args: list):
        result = subprocess.run(
            [sys.executable, str(self.script_dir / "catalog.py")] + args,
            cwd=self.temp_dir,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        return result.returncode, result.stdout, result.stderr

    def test_the_command_is_known(self):
        result = subprocess.run(
            [sys.executable, str(self.script_dir / "catalog.py"), "--help"],
            cwd=self.temp_dir, capture_output=True, text=True, encoding="utf-8")
        self.assertIn("export-graph", result.stdout)

    def test_a_missing_destination_is_refused(self):
        """The cheap checks come first: no passphrase, exit code 1."""
        self.write_record(make_record("test-a1b2"))
        code, out, err = self.run_cli(
            ["--catalog", str(self.catalog_dir), "export-graph",
             str(self.root / "missing")])
        self.assertEqual(code, 1)
        self.assertIn("does not exist", err + out)
        self.assertFalse((self.root / "missing").exists())

    def test_without_a_terminal_the_export_is_refused(self):
        """The word `export` is always asked: a pipe is not a terminal."""
        self.write_record(make_record("test-a1b2"))
        code, out, err = self.run_cli(
            ["--catalog", str(self.catalog_dir), "export-graph", str(self.dst)])
        self.assertEqual(code, 1)
        self.assertFalse((self.dst / EXPORT_DIR_NAME).exists())

    def test_the_warning_is_printed(self):
        self.write_record(make_record("test-a1b2"))
        code, out, err = self.run_cli(
            ["--catalog", str(self.catalog_dir), "export-graph", str(self.dst)])
        self.assertEqual(code, 1)
        self.assertIn(WARNING_EXPORT, out)


if __name__ == "__main__":
    unittest.main()
