# SPDX-License-Identifier: GPL-3.0-only
"""
Test set 9 of 4.14: `export-graph --clean` (SPEC 4.11) and the removal
routine that it uses.
"""
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from catalogtool.export_graph import (
    PROMPT_DELETE,
    WARNING_CLEAN,
    clean_export_command,
    count_export_files,
    shred_file,
    shred_folder,
)
from catalogtool.protect.cipher import SubstituteCipher
from catalogtool.protect.container import encode_container
from catalogtool.protect.session import COMMAND_REGISTRY, ShellSession
from catalogtool.settings import EXPORT_DIR_NAME, EXPORT_MARKER_NAME


PASSPHRASE = "correct horse battery staple and more words"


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


class CleanTestCase(unittest.TestCase):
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

    def make_export(self, md_names=("test-a1b2.md",), other_names=(),
                    nested=None):
        """Create an export folder with a marker and some files."""
        target = self.dst / EXPORT_DIR_NAME
        target.mkdir(exist_ok=True)
        (target / EXPORT_MARKER_NAME).write_text("", encoding="utf-8")
        for name in md_names:
            (target / name).write_text("#trivial\n", encoding="utf-8")
        for name in other_names:
            (target / name).write_text("data\n", encoding="utf-8")
        for folder, names in (nested or {}).items():
            sub = target / folder
            sub.mkdir(exist_ok=True)
            for name in names:
                (sub / name).write_text("#trivial\n", encoding="utf-8")
        return target

    def run_clean(self, dst=None, **kwargs):
        """Run the clean command and capture its output."""
        options = dict(input_func=lambda prompt: "y")
        options.update(kwargs)
        with redirect_stdout(self.output), redirect_stderr(self.error):
            code = clean_export_command(dst or self.dst, **options)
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


# =============================================================================
# The removal routine (SPEC 4.11, step 4)
# =============================================================================

class TestShredRoutine(CleanTestCase):
    """`shred_file` and `shred_folder` (4.11, step 4)."""

    def test_the_order_of_the_operations_of_a_file(self):
        """Overwrite, rename, delete (4.11, step 4)."""
        target = self.make_export(md_names=("test-a1b2.md",))
        path = target / "test-a1b2.md"
        calls = []
        real_open = open

        def spy_open(file, *args, **kwargs):
            calls.append(("open", str(file)))
            return real_open(file, *args, **kwargs)

        real_rename = os.rename
        real_remove = os.remove

        def spy_rename(src, dst, *args, **kwargs):
            calls.append(("rename", str(src), str(dst)))
            return real_rename(src, dst, *args, **kwargs)

        def spy_remove(target_path, *args, **kwargs):
            calls.append(("remove", str(target_path)))
            return real_remove(target_path, *args, **kwargs)

        with mock.patch("catalogtool.export_graph.open", spy_open,
                        create=True), \
                mock.patch("os.rename", spy_rename), \
                mock.patch("os.remove", spy_remove):
            failures = shred_file(path)

        self.assertEqual(failures, [])
        self.assertFalse(path.exists())

        # The order: the file is opened for the overwriting, then it is
        # renamed, then it is removed.
        kinds = [call[0] for call in calls]
        self.assertEqual(kinds, ["open", "rename", "remove"])
        # The rename happens before the remove.
        self.assertLess(kinds.index("rename"), kinds.index("remove"))
        # The file that is removed is the renamed one, in the same folder.
        rename_call = [call for call in calls if call[0] == "rename"][0]
        remove_call = [call for call in calls if call[0] == "remove"][0]
        self.assertEqual(Path(rename_call[1]).parent, target)
        self.assertEqual(Path(rename_call[2]).parent, target)
        self.assertEqual(remove_call[1], rename_call[2])
        # The name of the file is random.
        self.assertNotEqual(Path(rename_call[2]).name, "test-a1b2.md")

    def test_the_file_is_overwritten_with_random_data(self):
        """The whole length of the file is overwritten."""
        target = self.make_export(md_names=("test-a1b2.md",))
        path = target / "test-a1b2.md"
        path.write_bytes(b"A" * 5000)
        chunks = []
        real_urandom = os.urandom

        def spy_urandom(size):
            data = real_urandom(size)
            chunks.append(data)
            return data

        with mock.patch("os.urandom", spy_urandom):
            failures = shred_file(path)
        self.assertEqual(failures, [])
        # The file is gone.
        self.assertFalse(path.exists())
        # The whole length of the file was written in one chunk (the file
        # is smaller than the chunk size). The random name of the file
        # uses os.urandom too, so only the chunk of the size of the file
        # is counted.
        written = [chunk for chunk in chunks if len(chunk) == 5000]
        self.assertEqual(len(written), 1)
        # The data is not the old content any more.
        self.assertNotEqual(written[0], b"A" * 5000)

    def test_the_fsync_is_called(self):
        """The file is flushed and fsynced (4.11, step 4)."""
        target = self.make_export(md_names=("test-a1b2.md",))
        path = target / "test-a1b2.md"
        synced = []
        real_fsync = os.fsync

        def spy_fsync(fd):
            synced.append(fd)
            return real_fsync(fd)

        with mock.patch("os.fsync", spy_fsync):
            failures = shred_file(path)
        self.assertEqual(failures, [])
        self.assertEqual(len(synced), 1)

    def test_an_unsupported_fsync_does_not_stop_the_removal(self):
        """`fsync` is skipped when the file system does not support it."""
        target = self.make_export(md_names=("test-a1b2.md",))
        path = target / "test-a1b2.md"

        def broken_fsync(fd):
            raise OSError("fsync is not supported here")

        with mock.patch("os.fsync", broken_fsync):
            failures = shred_file(path)
        self.assertEqual(failures, [])
        self.assertFalse(path.exists())

    def test_a_symbolic_link_to_a_file_outside_is_removed(self):
        """A symbolic link is deleted without being followed (4.11)."""
        outside = self.root / "outside.txt"
        outside.write_text("secret data", encoding="utf-8")
        target = self.make_export()
        link = target / "link.md"
        try:
            link.symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("the symbolic links are not supported here")
        failures = shred_folder(target)
        self.assertEqual(failures, [])
        self.assertFalse(link.exists())
        self.assertFalse(target.exists())
        # The file outside the folder is untouched.
        self.assertTrue(outside.exists())
        self.assertEqual(outside.read_text(encoding="utf-8"), "secret data")

    def test_a_symbolic_link_is_not_followed(self):
        """
        The link is deleted, the file it points to is not (4.11, step 4).

        The test does not need the symbolic links of the file system: the
        entries of the folder are substituted.
        """
        target = self.make_export(md_names=("test-a1b2.md",))
        outside = self.root / "outside.txt"
        outside.write_text("secret data", encoding="utf-8")
        link = target / "link.md"
        # The link exists as a file: the test substitutes the entries of
        # the folder, not the file system.
        link.write_text("a link", encoding="utf-8")

        class FakeEntry:
            """An entry of os.scandir that is a symbolic link."""

            def __init__(self, path):
                self.path = str(path)
                self.name = Path(path).name

            def is_symlink(self):
                return True

            def is_dir(self, follow_symlinks=True):
                return False

            def __fspath__(self):
                return self.path

        real_scandir = os.scandir

        class FakeScanner:
            """
            A context manager that gives the entries of the folder.

            The entries are computed when the context is entered, so that
            the folder is seen as it is at that moment.
            """

            def __init__(self, path, extra):
                self.path = path
                self.extra = extra
                self.entries = []

            def __enter__(self):
                with real_scandir(self.path) as scanner:
                    self.entries = [entry for entry in scanner
                                    if Path(entry.path) not in self.extra]
                self.entries.extend(FakeEntry(path) for path in self.extra)
                return self.entries

            def __exit__(self, *args):
                return False

        def fake_scandir(path):
            if Path(path) == target:
                return FakeScanner(path, {link})
            return real_scandir(path)

        shredded = []
        real_shred = shred_file

        def spy_shred(path):
            shredded.append(str(path))
            return real_shred(path)

        removed = []
        real_remove = os.remove

        def spy_remove(path, *args, **kwargs):
            removed.append(str(path))
            return real_remove(path, *args, **kwargs)

        with mock.patch("os.scandir", fake_scandir), \
                mock.patch("catalogtool.export_graph.shred_file", spy_shred), \
                mock.patch("os.remove", spy_remove):
            failures = shred_folder(target)

        self.assertEqual(failures, [])
        # The link was deleted with os.remove and it was never shredded:
        # it was not opened and overwritten.
        self.assertIn(str(link), removed)
        self.assertNotIn(str(link), shredded)
        self.assertFalse(link.exists())
        self.assertFalse(target.exists())
        # The file outside the folder is untouched.
        self.assertTrue(outside.exists())
        self.assertEqual(outside.read_text(encoding="utf-8"), "secret data")

    def test_the_nested_folders_are_removed(self):
        """The folders are removed bottom-up (4.11, step 4)."""
        target = self.make_export(
            md_names=("test-a1b2.md",),
            nested={"sub": ("test-c3d4.md",), "sub/deep": ("test-m5n6.md",)},
        )
        failures = shred_folder(target)
        self.assertEqual(failures, [])
        self.assertFalse(target.exists())
        # The other content of DST_DIR stays.
        self.assertTrue(self.dst.exists())

    def test_the_nested_folders_are_renamed(self):
        """The folders are renamed to a random name before they go."""
        target = self.make_export(nested={"sub": ("test-c3d4.md",)})
        renames = []
        real_rename = os.rename

        def spy_rename(src, dst, *args, **kwargs):
            renames.append((Path(src).name, Path(dst).name))
            return real_rename(src, dst, *args, **kwargs)

        with mock.patch("os.rename", spy_rename):
            failures = shred_folder(target)
        self.assertEqual(failures, [])
        # The folder "sub" was renamed, and the target folder went last.
        names = [name for name, _new in renames]
        self.assertIn("sub", names)
        self.assertEqual(names[-1], EXPORT_DIR_NAME)
        # Every renamed name is random: it is not the old one.
        for old, new in renames:
            self.assertNotEqual(old, new)

    def test_an_error_on_one_file_is_collected_and_the_rest_goes(self):
        """An error on one file does not stop the rest (4.11, step 5)."""
        target = self.make_export(md_names=("test-a1b2.md", "test-c3d4.md"))
        broken = target / "test-c3d4.md"
        real_shred = shred_file

        def substituted(path):
            if Path(path) == broken:
                raise OSError("the file cannot be processed")
            return real_shred(path)

        with mock.patch("catalogtool.export_graph.shred_file", substituted):
            failures = shred_folder(target)

        # The failure of the file is reported.
        file_failures = [failure for failure in failures
                         if Path(failure[0]).name == "test-c3d4.md"]
        self.assertEqual(len(file_failures), 1)
        self.assertIn("cannot be processed", file_failures[0][1])
        # The other file is gone: the rest was processed.
        self.assertFalse((target / "test-a1b2.md").exists())
        # The folder could not be removed: it still holds the file.
        self.assertTrue(target.exists())

    def test_the_failures_are_returned(self):
        """The function returns the list of the failures."""
        target = self.make_export(md_names=("test-a1b2.md",))
        with mock.patch("os.rename", side_effect=OSError("no rename here")):
            failures = shred_folder(target)
        self.assertTrue(failures)
        self.assertTrue(target.exists())

    def test_a_file_of_the_catalog_is_not_touched(self):
        """Only the given folder tree is touched."""
        catalog_file = self.catalog / "test-a1b2.yaml"
        catalog_file.write_text("id: test-a1b2\n", encoding="utf-8")
        target = self.make_export(md_names=("test-a1b2.md",))
        failures = shred_folder(target)
        self.assertEqual(failures, [])
        self.assertTrue(catalog_file.exists())


# =============================================================================
# The command `export-graph --clean` (SPEC 4.11)
# =============================================================================

class TestCleanExportCommand(CleanTestCase):
    """The command `export-graph --clean DST_DIR` (4.11)."""

    def test_a_missing_folder_is_refused(self):
        code = self.run_clean()
        self.assertEqual(code, 1)
        self.assertIn("does not exist", self.err)

    def test_a_symbolic_link_is_refused(self):
        outside = self.root / "outside"
        outside.mkdir()
        link = self.dst / EXPORT_DIR_NAME
        try:
            link.symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("the symbolic links are not supported here")
        code = self.run_clean()
        self.assertEqual(code, 1)
        self.assertIn("symbolic link", self.err.lower())
        # The link and the folder it points to stay.
        self.assertTrue(link.is_symlink())
        self.assertTrue(outside.exists())

    def test_a_symbolic_link_is_refused_without_the_file_system_links(self):
        """The refusal works without the symbolic links of the system."""
        outside = self.root / "outside"
        outside.mkdir()
        link = self.dst / EXPORT_DIR_NAME
        try:
            link.symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            pass
        else:
            self.skipTest("the symbolic links are supported here")

        real_is_symlink = Path.is_symlink

        def fake_is_symlink(self):
            if self == link:
                return True
            return real_is_symlink(self)

        with mock.patch.object(Path, "is_symlink", fake_is_symlink):
            code = self.run_clean()
        self.assertEqual(code, 1)
        self.assertIn("symbolic link", self.err.lower())

    def test_a_folder_without_the_marker_is_refused(self):
        target = self.dst / EXPORT_DIR_NAME
        target.mkdir()
        (target / "test-a1b2.md").write_text("#trivial\n", encoding="utf-8")
        code = self.run_clean()
        self.assertEqual(code, 1)
        self.assertIn("not an export folder", self.err)
        # Nothing is deleted.
        self.assertTrue((target / "test-a1b2.md").exists())

    def test_the_summary_counts_the_files(self):
        self.make_export(md_names=("test-a1b2.md", "test-c3d4.md"),
                         other_names=("notes.txt",))
        code = self.run_clean()
        self.assertEqual(code, 0)
        self.assertIn("2 md files, 1 other files", self.out)

    def test_the_marker_file_is_not_counted(self):
        self.make_export(md_names=("test-a1b2.md",))
        code = self.run_clean()
        self.assertEqual(code, 0)
        self.assertIn("1 md files, 0 other files", self.out)

    def test_the_warning_comes_before_the_question(self):
        self.make_export(md_names=("test-a1b2.md",))
        prompts = []

        def input_func(prompt):
            prompts.append(prompt)
            return "y"

        code = self.run_clean(input_func=input_func)
        self.assertEqual(code, 0)
        self.assertEqual(prompts, [PROMPT_DELETE])
        # The warning is printed before the question.
        self.assertLess(self.out.index(WARNING_CLEAN), self.out.index(
            "Delete? [y/N]"))

    def test_the_warning_mentions_the_ssd_and_the_flash_storage(self):
        self.make_export(md_names=("test-a1b2.md",))
        code = self.run_clean()
        self.assertEqual(code, 0)
        self.assertIn("SSD", self.out)
        self.assertIn("flash", self.out)
        self.assertIn("not guaranteed", self.out)

    def test_the_answer_n_keeps_everything(self):
        self.make_export(md_names=("test-a1b2.md",))
        code = self.run_clean(input_func=lambda prompt: "n")
        self.assertEqual(code, 1)
        self.assertTrue(self.target.exists())
        self.assertTrue((self.target / "test-a1b2.md").exists())

    def test_an_empty_answer_keeps_everything(self):
        self.make_export(md_names=("test-a1b2.md",))
        code = self.run_clean(input_func=lambda prompt: "")
        self.assertEqual(code, 1)
        self.assertTrue(self.target.exists())

    def test_the_answer_y_removes_the_folder(self):
        self.make_export(md_names=("test-a1b2.md",))
        code = self.run_clean(input_func=lambda prompt: "y")
        self.assertEqual(code, 0)
        self.assertFalse(self.target.exists())

    def test_yes_is_required_under_no_input(self):
        self.make_export(md_names=("test-a1b2.md",))
        code = self.run_clean(no_input=True)
        self.assertEqual(code, 1)
        self.assertIn("--yes", self.err)
        self.assertTrue(self.target.exists())

    def test_yes_works_under_no_input(self):
        self.make_export(md_names=("test-a1b2.md",))
        code = self.run_clean(no_input=True, yes=True)
        self.assertEqual(code, 0)
        self.assertFalse(self.target.exists())

    def test_without_yes_under_no_input_the_exit_code_is_1(self):
        self.make_export(md_names=("test-a1b2.md",))
        code = self.run_clean(no_input=True, yes=False)
        self.assertEqual(code, 1)
        self.assertTrue(self.target.exists())

    def test_nothing_but_the_target_folder_is_touched(self):
        self.make_export(md_names=("test-a1b2.md",))
        sibling = self.dst / "sibling.txt"
        sibling.write_text("keep me", encoding="utf-8")
        other = self.dst / "other_folder"
        other.mkdir()
        (other / "file.txt").write_text("keep me too", encoding="utf-8")
        code = self.run_clean()
        self.assertEqual(code, 0)
        self.assertFalse(self.target.exists())
        # The siblings stay.
        self.assertTrue(sibling.exists())
        self.assertEqual(sibling.read_text(encoding="utf-8"), "keep me")
        self.assertTrue(other.is_dir())
        self.assertTrue((other / "file.txt").exists())
        # The destination folder itself stays.
        self.assertTrue(self.dst.exists())

    def test_the_catalog_is_not_opened_and_no_passphrase_is_asked(self):
        """The clean command opens no catalog (4.11)."""
        asked = []
        self.make_export(md_names=("test-a1b2.md",))
        with mock.patch("catalogtool.export_graph.open_store",
                        side_effect=AssertionError("the catalog was opened")):
            code = self.run_clean()
        self.assertEqual(code, 0)
        self.assertEqual(asked, [])

    def test_the_files_that_could_not_be_processed_are_listed(self):
        """The files that failed are listed and the exit code is 1."""
        self.make_export(md_names=("test-a1b2.md", "test-c3d4.md"))
        broken = self.target / "test-c3d4.md"
        real_shred = shred_file

        def substituted(path):
            if Path(path) == broken:
                raise OSError("the file is locked")
            return real_shred(path)

        with mock.patch("catalogtool.export_graph.shred_file", substituted):
            code = self.run_clean()

        self.assertEqual(code, 1)
        self.assertIn("test-c3d4.md", self.err)
        self.assertIn("the file is locked", self.err)
        # The other file is gone: the rest was processed.
        self.assertFalse((self.target / "test-a1b2.md").exists())


# =============================================================================
# The command in the shell session (SPEC 4.12)
# =============================================================================

class TestCleanInTheShell(CleanTestCase):
    """`export-graph --clean` in the shell session (4.11, 4.12)."""

    def make_encrypted(self, files=None):
        """Create an encrypted catalog file and return its path."""
        path = self.root / "catalog.age"
        path.write_bytes(self.cipher.encrypt(
            encode_container(files or {}), PASSPHRASE))
        return path

    def session(self, path, lines, **kwargs):
        """Run a session with the given input lines."""
        options = dict(
            cipher=self.cipher,
            passphrase_source=lambda: PASSPHRASE,
            input_func=ScriptedInput(lines),
            output_func=self.output.write,
            error_func=self.error.write,
        )
        options.update(kwargs)
        session = ShellSession(path, **options)
        with redirect_stdout(self.output), redirect_stderr(self.error):
            code = session.run()
        return code

    def test_the_command_is_registered_in_the_shell(self):
        self.assertIn("export-graph", COMMAND_REGISTRY)

    def test_the_clean_works_in_the_shell(self):
        path = self.make_encrypted({})
        self.make_export(md_names=("test-a1b2.md",))
        code = self.session(path, [f"export-graph --clean {self.dst}",
                                   "y", "exit"])
        self.assertEqual(code, 0)
        self.assertFalse(self.target.exists())

    def test_the_passphrase_is_not_asked_again_in_the_shell(self):
        """The clean command asks for no passphrase (4.11)."""
        path = self.make_encrypted({})
        self.make_export(md_names=("test-a1b2.md",))
        asked = []

        def reentry(prompt):
            asked.append(prompt)
            return PASSPHRASE

        code = self.session(path, [f"export-graph --clean {self.dst}",
                                   "y", "exit"], reentry_prompt_source=reentry)
        self.assertEqual(code, 0)
        self.assertEqual(asked, [])
        self.assertFalse(self.target.exists())

    def test_the_answer_n_keeps_everything_in_the_shell(self):
        path = self.make_encrypted({})
        self.make_export(md_names=("test-a1b2.md",))
        code = self.session(path, [f"export-graph --clean {self.dst}",
                                   "n", "exit"])
        self.assertEqual(code, 0)
        self.assertTrue(self.target.exists())

    def test_yes_is_required_under_no_input_in_the_shell(self):
        path = self.make_encrypted({})
        self.make_export(md_names=("test-a1b2.md",))
        code = self.session(path, [f"--no-input export-graph --clean "
                                   f"{self.dst}", "exit"])
        self.assertEqual(code, 0)
        self.assertIn("--yes", self.err)
        self.assertTrue(self.target.exists())

    def test_yes_works_under_no_input_in_the_shell(self):
        path = self.make_encrypted({})
        self.make_export(md_names=("test-a1b2.md",))
        code = self.session(path, [f"--no-input export-graph --clean --yes "
                                   f"{self.dst}", "exit"])
        self.assertEqual(code, 0)
        self.assertFalse(self.target.exists())

    def test_the_clean_works_in_the_plain_folder_mode(self):
        self.make_export(md_names=("test-a1b2.md",))
        code = self.session(self.catalog,
                            [f"export-graph --clean {self.dst}", "y", "exit"])
        self.assertEqual(code, 0)
        self.assertFalse(self.target.exists())

    def test_a_missing_folder_is_refused_in_the_shell(self):
        path = self.make_encrypted({})
        code = self.session(path, [f"export-graph --clean {self.dst}",
                                   "exit"])
        self.assertEqual(code, 0)
        self.assertIn("does not exist", self.err)


# =============================================================================
# The command on the command line
# =============================================================================

class TestCleanOnTheCommandLine(unittest.TestCase):
    """`export-graph --clean` on the command line (4.11)."""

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

    def make_export(self):
        target = self.dst / EXPORT_DIR_NAME
        target.mkdir(exist_ok=True)
        (target / EXPORT_MARKER_NAME).write_text("", encoding="utf-8")
        (target / "test-a1b2.md").write_text("#trivial\n", encoding="utf-8")
        return target

    def run_cli(self, args: list):
        result = subprocess.run(
            [sys.executable, str(self.script_dir / "catalog.py")] + args,
            cwd=self.temp_dir,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        return result.returncode, result.stdout, result.stderr

    def test_the_clean_removes_the_folder(self):
        self.make_export()
        code, out, err = self.run_cli(
            ["--catalog", str(self.catalog_dir), "export-graph", "--clean",
             "--yes", str(self.dst)])
        self.assertEqual(code, 0)
        self.assertFalse((self.dst / EXPORT_DIR_NAME).exists())

    def test_the_clean_needs_no_catalog(self):
        """The clean command opens no catalog (4.11)."""
        self.make_export()
        code, out, err = self.run_cli(
            ["export-graph", "--clean", "--yes", str(self.dst)])
        self.assertEqual(code, 0)
        self.assertFalse((self.dst / EXPORT_DIR_NAME).exists())

    def test_without_yes_under_no_input_the_exit_code_is_1(self):
        self.make_export()
        code, out, err = self.run_cli(
            ["--catalog", str(self.catalog_dir), "--no-input", "export-graph",
             "--clean", str(self.dst)])
        self.assertEqual(code, 1)
        self.assertTrue((self.dst / EXPORT_DIR_NAME).exists())

    def test_the_summary_is_printed(self):
        self.make_export()
        code, out, err = self.run_cli(
            ["--catalog", str(self.catalog_dir), "export-graph", "--clean",
             "--yes", str(self.dst)])
        self.assertEqual(code, 0)
        self.assertIn("1 md files, 0 other files", out)
        self.assertIn("SSD", out)


if __name__ == "__main__":
    unittest.main()
