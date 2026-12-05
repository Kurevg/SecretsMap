# SPDX-License-Identifier: GPL-3.0-only
"""
The sweeps of step 4 of the stage 3 verification (SPEC 4.9 and 4.14, the
test set 7 and the rules of 2.8 and 3.2).

- In the encrypted mode, after every `report` and every `audit` run: no file
  of the catalog folder and no file of the temporary directory holds a known
  marker string, no file changed (the bytes and the list of the files),
  `commit()` was never called and no `<n>.prev` appeared.
- The source tree: no log files, no temporary files outside the data
  catalog, `pyrage` imported only in `catalogtool/protect/age_cipher.py`.
"""
import ast
import io
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from catalogtool.analytics import report_command
from catalogtool.audit import audit_command
from catalogtool.protect.cipher import SubstituteCipher
from catalogtool.protect.encrypted_store import EncryptedStore
from catalogtool.records import assemble_record_for_write, dump_yaml

from tests.store_modes import PASSPHRASE


# The marker of the fictional data: it must never reach the disk (3.13)
MARKER = "PLAINTEXT-MARKER-91ab34"

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
CATALOGTOOL_DIR = SCRIPTS_DIR / "catalogtool"
PROTECT_DIR = CATALOGTOOL_DIR / "protect"

SOURCE_FILES = ([SCRIPTS_DIR / "catalog.py"]
                + sorted(CATALOGTOOL_DIR.glob("*.py"))
                + sorted(PROTECT_DIR.glob("*.py")))

# The file that may import pyrage (3.7)
PYRAGE_FILE = PROTECT_DIR / "age_cipher.py"


def make_record(record_id="test-a1b2", **overrides):
    """A fictional record that carries the marker."""
    record = {
        "schema_version": 1,
        "id": record_id,
        "title": "Test Record",
        "service": "testservice",
        "status": "active",
        "criticality": "critical",
        "created": "2024-03-01",
        "auth_methods": [{"type": "password", "factor": "first",
                          "role": "main", "storage": "vault1"}],
        "recovery": [],
        "notes": MARKER,
    }
    record.update(overrides)
    return record


class CommitSpy(EncryptedStore):
    """
    An encrypted store that counts the calls of commit().
    The spy is used to prove that the read-only commands never commit.
    """

    def __init__(self, *args, **kwargs):
        self.commit_calls = 0
        super().__init__(*args, **kwargs)

    def commit(self, passphrase=None):
        self.commit_calls += 1
        return super().commit(passphrase)


class TestReadOnlyInTheEncryptedMode(unittest.TestCase):
    """
    The read-only rule of 4.9 in the encrypted mode: after every `report`
    and every `audit` run nothing changed on the disk.
    """

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.work_dir = Path(self.temp_dir) / "work"
        self.work_dir.mkdir()
        self.catalog_path = self.work_dir / "catalog.age"
        self.cipher = SubstituteCipher()
        self.output = io.StringIO()
        self.error = io.StringIO()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    # --- the helpers --------------------------------------------------------

    def open_spy(self):
        """Create the encrypted catalog and open it with the spy."""
        from catalogtool.protect.container import encode_container
        files = {
            "test-a1b2.yaml": dump_yaml(assemble_record_for_write(make_record())),
            "test-c3d4.yaml": dump_yaml(assemble_record_for_write(
                make_record("test-c3d4", criticality="useful",
                            notes=MARKER + " second"))),
        }
        self.catalog_path.write_bytes(self.cipher.encrypt(
            encode_container(files), PASSPHRASE))
        return CommitSpy(self.catalog_path, cipher=SubstituteCipher(),
                         passphrase_source=lambda: PASSPHRASE)

    def snapshot(self):
        """The bytes and the list of the files of the work folder."""
        files = {}
        for path in sorted(self.work_dir.rglob("*")):
            if path.is_file():
                files[str(path.relative_to(self.work_dir))] = path.read_bytes()
        return files

    def scan_for_the_marker(self):
        """The files that hold the marker (the whole temporary directory)."""
        found = []
        for path in sorted(Path(self.temp_dir).rglob("*")):
            if not path.is_file():
                continue
            try:
                data = path.read_bytes()
            except OSError:
                continue
            if MARKER.encode("utf-8") in data:
                found.append(str(path))
        return found

    def run_report(self, store, *args, **kwargs):
        with redirect_stdout(self.output), redirect_stderr(self.error):
            return report_command(store, *args, **kwargs)

    def run_audit(self, store, *args, **kwargs):
        with redirect_stdout(self.output), redirect_stderr(self.error):
            return audit_command(store, *args, **kwargs)

    def assert_nothing_changed(self, store, before):
        """The bytes, the list of the files and the commit counter."""
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(store.commit_calls, 0)
        # No previous generation appeared.
        self.assertFalse((self.work_dir / "catalog.age.prev").exists())
        # No temporary file is left behind.
        leftovers = [p.name for p in self.work_dir.iterdir()
                     if p.name.endswith(".tmp")]
        self.assertEqual(leftovers, [])
        # No marker reached the disk.
        self.assertEqual(self.scan_for_the_marker(), [])

    # --- the tests ----------------------------------------------------------

    def test_every_report_changes_nothing(self):
        store = self.open_spy()
        before = self.snapshot()
        runs = [
            ("count", {"by": "service"}),
            ("count", {"by": "kind"}),
            ("count", {"by": "status"}),
            ("count", {"by": "criticality"}),
            ("count", {"by": "method-type"}),
            ("count", {"by": "storage"}),
            ("created", {}),
            ("auth-methods", {}),
            ("recovery", {"has_recovery": True}),
            ("recovery", {"no_recovery": True}),
            ("vaults", {}),
            ("sms", {}),
            ("phones", {}),
        ]
        for name, kwargs in runs:
            with self.subTest(report=name):
                code = self.run_report(store, name, **kwargs)
                self.assertIn(code, (0, 1))
                self.assert_nothing_changed(store, before)
        store.close()

    def test_every_audit_changes_nothing(self):
        store = self.open_spy()
        before = self.snapshot()
        runs = [
            {},
            {"details": ["A01"]},
            {"details": ["all"]},
            {"strict": True},
            {"details": ["all"], "strict": True},
        ]
        for kwargs in runs:
            with self.subTest(audit=kwargs):
                code = self.run_audit(store, **kwargs)
                self.assertIn(code, (0, 1))
                self.assert_nothing_changed(store, before)
        store.close()

    def test_an_invalid_report_changes_nothing(self):
        """Even the refusal (the exit code 2) changes nothing."""
        store = self.open_spy()
        before = self.snapshot()
        code = self.run_report(store, "count")
        self.assertEqual(code, 2)
        self.assert_nothing_changed(store, before)
        code = self.run_report(store, "nonexistent")
        self.assertEqual(code, 2)
        self.assert_nothing_changed(store, before)
        code = self.run_audit(store, details=["A99"])
        self.assertEqual(code, 2)
        self.assert_nothing_changed(store, before)
        store.close()

    def test_the_marker_of_the_records_is_not_in_the_encrypted_file(self):
        store = self.open_spy()
        raw = self.catalog_path.read_bytes()
        self.assertNotIn(MARKER.encode("utf-8"), raw)
        self.assertNotIn(b"testservice", raw)
        store.close()


class TestTheSourceTreeRules(unittest.TestCase):
    """
    The rules of 2.8 and 3.2 that stage 3 could have broken:
    no log files, no temporary files outside the data catalog, `pyrage`
    imported only in `age_cipher.py`.
    """

    def test_no_log_file_is_written(self):
        """No source file opens a file for writing except the known ones."""
        writers = {"open", "write_text", "write_bytes"}
        allowed = {"store.py", "encrypted_store.py", "ops.py",
                   "export_graph.py", "config.py"}
        for path in SOURCE_FILES:
            tree = ast.parse(path.read_text(encoding="utf-8"),
                             filename=str(path))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                name = None
                if isinstance(node.func, ast.Name):
                    name = node.func.id
                elif isinstance(node.func, ast.Attribute):
                    name = node.func.attr
                if name in writers:
                    with self.subTest(file=path.name, call=name):
                        self.assertIn(path.name, allowed)

    def test_no_logging_module_is_used(self):
        """The project writes no log file (2.8)."""
        for path in SOURCE_FILES:
            tree = ast.parse(path.read_text(encoding="utf-8"),
                             filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        with self.subTest(file=path.name, module=alias.name):
                            self.assertNotEqual(alias.name.split(".")[0],
                                                "logging")
                elif isinstance(node, ast.ImportFrom):
                    if node.module:
                        with self.subTest(file=path.name, module=node.module):
                            self.assertNotEqual(node.module.split(".")[0],
                                                "logging")

    def test_no_temporary_file_outside_the_data_catalog(self):
        """
        The sources create no temporary file outside the catalog: no
        source calls a function of the tempfile module (2.8).
        """
        for path in SOURCE_FILES:
            tree = ast.parse(path.read_text(encoding="utf-8"),
                             filename=str(path))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                function = node.func
                if isinstance(function, ast.Attribute):
                    root = function.value
                    if isinstance(root, ast.Name) and root.id == "tempfile":
                        with self.subTest(file=path.name, call=function.attr):
                            self.fail("a temporary file is created outside "
                                      "the data catalog")

    def test_the_only_temporary_files_are_inside_the_catalog(self):
        """
        The temporary files of the plain-folder mode are written next to
        the record file (in the catalog folder): the name is built from the
        name of the record file (2.8).
        """
        source = (CATALOGTOOL_DIR / "store.py").read_text(encoding="utf-8")
        self.assertIn('temp_name = f".{filename}{TEMP_SUFFIX}"', source)
        self.assertIn("temp_path = catalog_dir / temp_name", source)
        # The temporary file of the encrypted mode is next to the catalog.
        source = (PROTECT_DIR / "encrypted_store.py").read_text(
            encoding="utf-8")
        self.assertIn('with_name(f".{self._path.name}.tmp")', source)

    def test_pyrage_is_imported_only_in_age_cipher(self):
        """The rule of 3.7: `pyrage` is imported in exactly one file."""
        for path in SOURCE_FILES:
            tree = ast.parse(path.read_text(encoding="utf-8"),
                             filename=str(path))
            names = []
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names.extend(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom):
                    if node.module:
                        names.append(node.module)
            has_pyrage = any(name.split(".")[0] == "pyrage" for name in names)
            with self.subTest(file=path.name):
                self.assertEqual(has_pyrage, path == PYRAGE_FILE)

    def test_the_analytics_modules_import_no_cryptography(self):
        """`analytics.py`, `audit.py` and `export_graph.py` import no
        cryptography (4.14, the test set 11)."""
        forbidden = {"pyrage", "cryptography", "Crypto", "nacl", "ssl"}
        for name in ("analytics.py", "audit.py", "export_graph.py"):
            path = CATALOGTOOL_DIR / name
            tree = ast.parse(path.read_text(encoding="utf-8"),
                             filename=str(path))
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names.extend(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom):
                    if node.module:
                        names.append(node.module)
                for module in names:
                    top = module.split(".")[0]
                    with self.subTest(file=name, module=module):
                        self.assertNotIn(top, forbidden)

    def test_the_repository_holds_no_log_file(self):
        """No file of the project looks like a log file (2.8)."""
        for path in SCRIPTS_DIR.rglob("*"):
            if not path.is_file():
                continue
            if ".git" in path.parts:
                continue
            with self.subTest(file=path.name):
                self.assertFalse(path.name.endswith(".log"))
                self.assertFalse(path.name.endswith(".tmp"))


if __name__ == "__main__":
    unittest.main()
