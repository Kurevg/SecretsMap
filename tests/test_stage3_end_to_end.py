# SPDX-License-Identifier: GPL-3.0-only
"""
The end-to-end scenario of stage 3 (SPEC 4.14, the acceptance criteria).

A fictional catalog in a temporary directory is built with

- a cycle of three records (the `via` graph),
- a password label shared between two records,
- an overdue rotation,
- a critical record without a second factor,
- a critical record with `sso` only (the exempt one),
- an archived record,
- an unreadable file.

Then every report is run, `audit` is run with and without `--details` and
with `--strict`, `export-graph` is run (the files are checked) and
`--clean` is run (the folder disappears, the siblings stay).

The same scenario is repeated in the encrypted mode (the substitute cipher
of 3.13) inside a shell session, with the repeated passphrase and with the
shell form of `decrypt-catalog`.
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
from catalogtool.audit import audit_command
from catalogtool.export_graph import clean_export_command, export_graph_command
from catalogtool.protect.cipher import SubstituteCipher
from catalogtool.protect.session import ShellSession
from catalogtool.records import assemble_record_for_write, dump_yaml
from catalogtool.settings import (DECRYPT_DIR_NAME, EXPORT_DIR_NAME,
                                  EXPORT_MARKER_NAME)
from catalogtool.store import FolderStore

from tests.store_modes import PASSPHRASE, make_encrypted_file


# The marker of the fictional data: it must never reach the disk in the
# encrypted mode (3.13, test set 9).
MARKER = "PLAINTEXT-MARKER-3c9d21"

# The IDs of the fictional records
CYCLE_A = "cycle-a1b2"
CYCLE_B = "cycle-b2c3"
CYCLE_C = "cycle-c3d4"
SHARED = "shared-d4e5"
OVERDUE = "overdue-f6g7"
NOSEC = "nosec-h8j9"
SSOWAY = "ssoway-k2m4"
ARCHIVED = "archiv-n3p4"
UNREADABLE_NAME = "bad-c3d4.yaml"
UNREADABLE_ID = "bad-c3d4"


def base_record(record_id, **overrides):
    """A fictional record of the scenario."""
    record = {
        "schema_version": 1,
        "id": record_id,
        "title": f"Title of {record_id}",
        "service": f"service-{record_id}",
        "kind": "email",
        "status": "active",
        "criticality": "trivial",
        "created": "2024-01-15",
        "auth_methods": [{"type": "password", "factor": "first",
                          "role": "main", "storage": "vault3"}],
        "recovery": [],
        "notes": "",
    }
    record.update(overrides)
    return record


def the_records():
    """The records of the scenario, as (name, record) pairs."""
    records = []

    # The cycle of three records: each one points to the next one.
    records.append(("cycle-a1b2.yaml", base_record(
        CYCLE_A,
        criticality="critical",
        created="2024-01-15",
        auth_methods=[
            {"type": "password", "factor": "first", "role": "main",
             "storage": "vault1", "label": "pw-shared"},
            {"type": "sso", "factor": "first", "role": "main",
             "via": CYCLE_B},
        ],
        recovery=[{"type": "recovery_codes", "storage": "vault1"}],
    )))
    records.append(("cycle-b2c3.yaml", base_record(
        CYCLE_B,
        criticality="useful",
        created="2024-06-01",
        auth_methods=[
            {"type": "password", "factor": "first", "role": "main",
             "storage": "vault2"},
            {"type": "sms", "label": "phone-two"},
            {"type": "sso", "factor": "first", "role": "main",
             "via": CYCLE_C},
        ],
    )))
    records.append(("cycle-c3d4.yaml", base_record(
        CYCLE_C,
        criticality="useful",
        created="2025-03-10",
        auth_methods=[
            {"type": "password", "factor": "first", "role": "main",
             "storage": "vault2"},
            {"type": "sso", "factor": "first", "role": "main",
             "via": CYCLE_A},
        ],
    )))

    # The password label shared with the critical record CYCLE_A.
    records.append(("shared-d4e5.yaml", base_record(
        SHARED,
        criticality="useful",
        created="2024-09-20",
        auth_methods=[
            {"type": "password", "factor": "first", "role": "main",
             "storage": "vault2", "label": "pw-shared"},
            {"type": "sms", "label": "phone-main"},
        ],
        notes=MARKER,
    )))

    # The overdue rotation.
    records.append(("overdue-f6g7.yaml", base_record(
        OVERDUE,
        criticality="useful",
        created="2023-02-02",
        auth_methods=[
            {"type": "password", "factor": "first", "role": "main",
             "storage": "vault2", "rotation_days": 30,
             "rotated": "2023-03-01"},
        ],
    )))

    # The critical record without a second factor.
    records.append(("nosec-h8j9.yaml", base_record(
        NOSEC,
        criticality="critical",
        created="2024-04-04",
        auth_methods=[
            {"type": "password", "factor": "first", "role": "main",
             "storage": "vault1"},
        ],
    )))

    # The critical record with `sso` only: the exempt one.
    records.append(("ssoway-k2m4.yaml", base_record(
        SSOWAY,
        criticality="critical",
        created="2024-05-05",
        auth_methods=[
            {"type": "sso", "factor": "first", "role": "main",
             "via": CYCLE_A},
        ],
    )))

    # The archived record.
    archived = base_record(ARCHIVED, status="archived", criticality="trivial")
    archived["archive"] = {"date": "2025-01-01", "reason": "not used"}
    records.append(("archiv-n3p4.archived.yaml", archived))

    return records


def the_files():
    """The files of the scenario: the records and the unreadable one."""
    files = {}
    for name, record in the_records():
        files[name] = dump_yaml(assemble_record_for_write(record))
    # The unreadable file (E01).
    files[UNREADABLE_NAME] = "bad: [yaml\n"
    return files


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


class Stage3EndToEndTestCase(unittest.TestCase):
    """The temporary directory of the scenario."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.root = Path(self.temp_dir)
        self.catalog_dir = self.root / "catalog"
        self.catalog_dir.mkdir()
        self.dst = self.root / "export"
        self.dst.mkdir()
        self.cipher = SubstituteCipher()
        self.output = io.StringIO()
        self.error = io.StringIO()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    # --- the helpers --------------------------------------------------------

    def write_plain_catalog(self):
        """Write the fictional catalog into the plain folder."""
        for name, content in the_files().items():
            (self.catalog_dir / name).write_text(content, encoding="utf-8")
        return self.catalog_dir

    def make_encrypted_catalog(self, name="catalog.age"):
        """Write the fictional catalog into an encrypted file."""
        path = self.root / name
        make_encrypted_file(path, the_files(), PASSPHRASE)
        return path

    @property
    def out(self):
        return self.output.getvalue()

    @property
    def err(self):
        return self.error.getvalue()

    def run_report(self, store, *args, **kwargs):
        """Run a report and return (code, stdout)."""
        out = io.StringIO()
        err = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = report_command(store, *args, **kwargs)
        return code, out.getvalue()

    def run_audit(self, store, *args, **kwargs):
        """Run the audit and return (code, stdout)."""
        out = io.StringIO()
        err = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = audit_command(store, *args, **kwargs)
        return code, out.getvalue()

    def assert_every_report(self, store):
        """Run every report of 4.7 and check the columns and the content."""
        # --- count ---
        for by in ("service", "kind", "status", "criticality",
                   "method-type", "storage"):
            code, text = self.run_report(store, "count", by=by)
            self.assertEqual(code, 0, text)
            self.assertIn("VALUE | COUNT", text)
            self.assertIn("total: ", text)
        # The spelling line is printed for `service` and for `kind` only.
        _, text = self.run_report(store, "count", by="service")
        self.assertIn("spell them consistently", text)
        _, text = self.run_report(store, "count", by="criticality")
        self.assertNotIn("spell them consistently", text)
        # The rows of `count --by kind`: the values are counted as written.
        _, text = self.run_report(store, "count", by="kind")
        self.assertIn("email", text)

        # --- created ---
        code, text = self.run_report(store, "created")
        self.assertEqual(code, 0, text)
        self.assertIn("ID | CRITICALITY | CREATED | AGE_DAYS | TITLE", text)
        # The default order is the oldest first.
        self.assertLess(text.index(CYCLE_A), text.index(CYCLE_B))
        self.assertLess(text.index(CYCLE_B), text.index(CYCLE_C))
        # The strict bounds.
        code, text = self.run_report(store, "created",
                                     created_after="2024-01-15")
        self.assertEqual(code, 0, text)
        self.assertNotIn(CYCLE_A, text)
        self.assertIn(CYCLE_B, text)
        # The other order.
        code, text = self.run_report(store, "created", order="newest-first")
        self.assertEqual(code, 0, text)
        self.assertLess(text.index(CYCLE_C), text.index(CYCLE_B))

        # --- auth-methods ---
        code, text = self.run_report(store, "auth-methods")
        self.assertEqual(code, 0, text)
        self.assertIn("ID | CRITICALITY | COUNT | TYPES", text)
        self.assertIn("password,sso", text)
        code, text = self.run_report(store, "auth-methods",
                                     order="fewest-first")
        self.assertEqual(code, 0, text)

        # --- recovery ---
        code, text = self.run_report(store, "recovery", has_recovery=True)
        self.assertEqual(code, 0, text)
        self.assertIn("ID | CRITICALITY | TYPES", text)
        self.assertIn(CYCLE_A, text)
        self.assertNotIn(NOSEC, text)
        code, text = self.run_report(store, "recovery", no_recovery=True)
        self.assertEqual(code, 0, text)
        self.assertIn(NOSEC, text)
        self.assertNotIn(CYCLE_A, text)
        # The invalid combinations give the exit code 2.
        code, _ = self.run_report(store, "recovery", has_recovery=True,
                                   no_recovery=True)
        self.assertEqual(code, 2)
        code, _ = self.run_report(store, "recovery")
        self.assertEqual(code, 2)
        code, _ = self.run_report(store, "recovery", no_recovery=True,
                                   recovery_type="recovery_codes")
        self.assertEqual(code, 2)

        # --- vaults ---
        code, text = self.run_report(store, "vaults")
        self.assertEqual(code, 0, text)
        self.assertIn("ID | CRITICALITY | VAULT | TYPE | LABEL | ROTATED | "
                      "ROTATION_DAYS", text)
        self.assertIn("vault1", text)
        # The type that cannot have a storage gives the exit code 2.
        code, _ = self.run_report(store, "vaults", method_type="hardware_key")
        self.assertEqual(code, 2)

        # --- sms ---
        code, text = self.run_report(store, "sms")
        self.assertEqual(code, 0, text)
        self.assertIn("LABEL | ID | CRITICALITY | SECTION | FACTOR | ROLE", text)
        self.assertIn("phone-main", text)
        self.assertIn("phone-two", text)
        # The option --method is not accepted.
        code, _ = self.run_report(store, "sms", method_type="sms")
        self.assertEqual(code, 2)

        # --- phones ---
        code, text = self.run_report(store, "phones")
        self.assertEqual(code, 0, text)
        self.assertIn("LABEL | RECORDS | CRITICAL | USEFUL | TRIVIAL", text)
        self.assertIn("phone-main", text)
        code, _ = self.run_report(store, "phones", method_type="sms")
        self.assertEqual(code, 2)

    def assert_the_audit(self, store):
        """Run the audit with and without --details and with --strict."""
        code, text = self.run_audit(store)
        # There is an ALERT (A02 and A05), so the exit code is 1.
        self.assertEqual(code, 1, text)
        lines = [line for line in text.split("\n") if line.strip()]
        self.assertEqual(lines[0], "archived not checked: 1")
        self.assertEqual(lines[1], "unreadable records skipped: 1")
        self.assertIn("CODE | CHECK | STATUS | FINDINGS", text)
        # The summary is the last line.
        self.assertTrue(lines[-1].startswith("OK "))
        self.assertIn("WARNING ", lines[-1])
        self.assertIn("ALERT ", lines[-1])
        # The checks that fire.
        self.assertIn("A01", text)
        self.assertIn("A05", text)
        self.assertIn("A07", text)

        # With --details: the blocks instead of the table.
        code, text = self.run_audit(store, details=["all"])
        self.assertEqual(code, 1, text)
        self.assertNotIn("CODE | CHECK | STATUS | FINDINGS", text)
        self.assertIn("A02 Critical record without a main second factor", text)
        self.assertIn(NOSEC, text)
        # The cycle is one finding.
        self.assertIn("cycle of 3 records", text)

        # With --details and one code.
        code, text = self.run_audit(store, details=["A01"])
        self.assertEqual(code, 1, text)
        self.assertIn("A01 ", text)
        self.assertNotIn("A02 ", text)

        # With --strict the warnings are an error too.
        code, _ = self.run_audit(store, strict=True)
        self.assertEqual(code, 1)

        # An unknown code gives the exit code 2.
        code, _ = self.run_audit(store, details=["A99"])
        self.assertEqual(code, 2)


class TestEndToEndPlainFolder(Stage3EndToEndTestCase):
    """The scenario in the plain-folder mode."""

    def test_every_report_and_the_audit(self):
        catalog = self.write_plain_catalog()
        store = FolderStore(catalog)
        self.assert_every_report(store)
        self.assert_the_audit(store)

    def test_the_export_and_the_clean(self):
        """`export-graph` writes the files, `--clean` removes the folder."""
        catalog = self.write_plain_catalog()
        target = self.dst / EXPORT_DIR_NAME

        code = export_graph_command(
            self.dst,
            catalog_path=catalog,
            input_func=lambda prompt: "export",
            output=self.output.write,
            error=self.error.write,
        )
        self.assertEqual(code, 0, self.err)
        self.assertTrue(target.is_dir())
        self.assertTrue((target / EXPORT_MARKER_NAME).is_file())
        self.assertIn(str(target), self.out)

        # One file per record (the unreadable one too).
        names = sorted(p.name for p in target.iterdir())
        self.assertIn(f"{CYCLE_A}.md", names)
        self.assertIn(f"{UNREADABLE_ID}.md", names)
        self.assertIn(f"{ARCHIVED}.md", names)
        # The files of the export: the marker and one file per record.
        self.assertEqual(len(names), len(the_files()) + 1)

        # The content of the files (4.10).
        # The critical record is a parent: the tag line and the links.
        self.assertEqual(
            (target / f"{CYCLE_A}.md").read_text(encoding="utf-8"),
            f"#critical\n\n- [[{CYCLE_C}]]\n- [[{SSOWAY}]]\n")
        self.assertEqual((target / f"{UNREADABLE_ID}.md").read_text(
            encoding="utf-8"), "#unreadable\n")
        self.assertEqual((target / f"{ARCHIVED}.md").read_text(encoding="utf-8"),
                         "#trivial #archived\n")
        # A record without children and without parents holds only the tag.
        self.assertEqual((target / f"{SHARED}.md").read_text(encoding="utf-8"),
                         "#useful\n")
        # The links are written in the parent.
        text = (target / f"{CYCLE_A}.md").read_text(encoding="utf-8")
        self.assertIn(f"- [[{SSOWAY}]]", text)
        self.assertIn(f"- [[{CYCLE_C}]]", text)
        # The files hold no title, no note and no label.
        for path in target.glob("*.md"):
            content = path.read_text(encoding="utf-8")
            self.assertNotIn("Title of", content)
            self.assertNotIn(MARKER, content)
            self.assertNotIn("pw-shared", content)
            self.assertNotIn("phone-main", content)

        # The sibling of the target folder stays.
        sibling = self.dst / "keep-me.txt"
        sibling.write_text("keep me", encoding="utf-8")

        # `--clean` removes the target folder and nothing else.
        code = clean_export_command(
            self.dst,
            input_func=lambda prompt: "y",
            output=self.output.write,
            error=self.error.write,
        )
        self.assertEqual(code, 0, self.err)
        self.assertFalse(target.exists())
        self.assertTrue(sibling.exists())
        self.assertEqual(sibling.read_text(encoding="utf-8"), "keep me")
        self.assertIn("md files", self.out)

    def test_the_scenario_in_the_shell(self):
        """The same scenario in a shell session of the plain-folder mode."""
        catalog = self.write_plain_catalog()
        target = self.dst / EXPORT_DIR_NAME

        lines = ScriptedInput([
            "report count --by service",
            "report created",
            "report auth-methods",
            "report recovery --has",
            "report vaults",
            "report sms",
            "report phones",
            "audit",
            f"export-graph {self.dst}",
            "export",
            f"export-graph {self.dst} --clean",
            "y",
            "exit",
        ])
        session = ShellSession(
            catalog,
            cipher=self.cipher,
            input_func=lines,
            output_func=self.output.write,
            error_func=self.error.write,
        )
        with redirect_stdout(self.output), redirect_stderr(self.error):
            code = session.run()
        self.assertEqual(code, 0, self.err)

        text = self.out
        for header in ("VALUE | COUNT",
                       "ID | CRITICALITY | CREATED | AGE_DAYS | TITLE",
                       "ID | CRITICALITY | COUNT | TYPES",
                       "ID | CRITICALITY | TYPES",
                       "ID | CRITICALITY | VAULT | TYPE | LABEL | ROTATED | "
                       "ROTATION_DAYS",
                       "LABEL | ID | CRITICALITY | SECTION | FACTOR | ROLE",
                       "LABEL | RECORDS | CRITICAL | USEFUL | TRIVIAL",
                       "CODE | CHECK | STATUS | FINDINGS"):
            self.assertIn(header, text)
        # The export and the clean worked.
        self.assertFalse(target.exists())
        # The catalog was not changed.
        self.assertEqual(sorted(p.name for p in catalog.iterdir()),
                         sorted(the_files()))


class TestEndToEndEncryptedShell(Stage3EndToEndTestCase):
    """The scenario in the encrypted mode, in a shell session."""

    def test_the_scenario_in_the_shell(self):
        path = self.make_encrypted_catalog()
        target = self.dst / EXPORT_DIR_NAME
        plain = self.root / "plain"
        plain.mkdir()

        lines = ScriptedInput([
            "report count --by service",
            "report created",
            "report auth-methods",
            "report recovery --has",
            "report vaults",
            "report sms",
            "report phones",
            "audit",
            "audit --details all",
            f"export-graph {self.dst}",
            f"export-graph {self.dst} --clean",
            "y",
            f"decrypt-catalog {plain}",
            "exit",
        ])
        asked = []

        def reentry(prompt):
            asked.append(prompt)
            return PASSPHRASE

        session = ShellSession(
            path,
            cipher=self.cipher,
            passphrase_source=lambda: PASSPHRASE,
            reentry_prompt_source=reentry,
            input_func=lines,
            output_func=self.output.write,
            error_func=self.error.write,
        )
        with redirect_stdout(self.output), redirect_stderr(self.error):
            code = session.run()
        self.assertEqual(code, 0, self.err)

        text = self.out
        for header in ("VALUE | COUNT",
                       "ID | CRITICALITY | CREATED | AGE_DAYS | TITLE",
                       "ID | CRITICALITY | COUNT | TYPES",
                       "ID | CRITICALITY | TYPES",
                       "ID | CRITICALITY | VAULT | TYPE | LABEL | ROTATED | "
                       "ROTATION_DAYS",
                       "LABEL | ID | CRITICALITY | SECTION | FACTOR | ROLE",
                       "LABEL | RECORDS | CRITICAL | USEFUL | TRIVIAL",
                       "CODE | CHECK | STATUS | FINDINGS"):
            self.assertIn(header, text)
        # The details of the audit are shown too.
        self.assertIn("A02 Critical record without a main second factor", text)

        # The repeated passphrase was asked for `export-graph` and for
        # `decrypt-catalog` (the word `export` was not asked). The form
        # `--clean` asks for no passphrase at all (4.11).
        self.assertEqual(len(asked), 2)
        for prompt in asked:
            self.assertNotIn("export", prompt.lower())

        # The export was written and then cleaned.
        self.assertFalse(target.exists())

        # The shell form of decrypt-catalog wrote the files into the
        # subfolder.
        decrypted = plain / DECRYPT_DIR_NAME
        self.assertTrue(decrypted.is_dir())
        self.assertEqual(sorted(p.name for p in decrypted.iterdir()),
                         sorted(the_files()))
        self.assertEqual(sorted(p.name for p in plain.iterdir()),
                         [DECRYPT_DIR_NAME])

        # The catalog file itself was not changed by the read-only commands.
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         sorted(["catalog", "catalog.age", "export", "plain"]))
        # The encrypted catalog file still holds no plaintext (3.13).
        raw = path.read_bytes()
        self.assertNotIn(MARKER.encode("utf-8"), raw)
        self.assertNotIn(b"pw-shared", raw)
        # No previous generation was created by the read-only commands.
        self.assertFalse((self.root / "catalog.age.prev").exists())

    def test_the_repeated_passphrase_refuses_and_the_session_goes_on(self):
        """A wrong passphrase refuses the command only (4.12)."""
        path = self.make_encrypted_catalog()
        plain = self.root / "plain"

        lines = ScriptedInput([
            f"decrypt-catalog {plain}",
            "report count --by service",
            "exit",
        ])
        session = ShellSession(
            path,
            cipher=self.cipher,
            passphrase_source=lambda: PASSPHRASE,
            reentry_prompt_source=lambda prompt: "a wrong passphrase here",
            input_func=lines,
            output_func=self.output.write,
            error_func=self.error.write,
        )
        with redirect_stdout(self.output), redirect_stderr(self.error):
            code = session.run()
        self.assertEqual(code, 0, self.err)
        self.assertFalse((plain / DECRYPT_DIR_NAME).exists())
        # The session goes on: the next command worked.
        self.assertIn("VALUE | COUNT", self.out)


class TestEndToEndOnTheCommandLine(Stage3EndToEndTestCase):
    """The reports and the audit on the command line (the plain mode)."""

    def run_cli(self, args):
        result = subprocess.run(
            [sys.executable, str(Path(__file__).parent.parent / "catalog.py")]
            + args,
            cwd=self.temp_dir,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        return result.returncode, result.stdout, result.stderr

    def test_the_reports_and_the_audit_on_the_command_line(self):
        catalog = self.write_plain_catalog()
        code, out, err = self.run_cli(
            ["--catalog", str(catalog), "report", "count", "--by", "service"])
        self.assertEqual(code, 0, err)
        self.assertIn("VALUE | COUNT", out)

        # The audit gives the exit code 1 (there is an ALERT).
        code, out, err = self.run_cli(["--catalog", str(catalog), "audit"])
        self.assertEqual(code, 1, err)
        self.assertIn("CODE | CHECK | STATUS | FINDINGS", out)

        # The details.
        code, out, err = self.run_cli(
            ["--catalog", str(catalog), "audit", "--details", "all"])
        self.assertEqual(code, 1, err)
        self.assertIn("A01 ", out)

        # The strict mode.
        code, out, err = self.run_cli(
            ["--catalog", str(catalog), "audit", "--strict"])
        self.assertEqual(code, 1, err)


if __name__ == "__main__":
    unittest.main()
