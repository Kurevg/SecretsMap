# SPDX-License-Identifier: GPL-3.0-only
"""
The commands part of test set 6 of 3.13: encrypt-catalog, decrypt-catalog
and change-passphrase (SPEC 3.9).
"""
import io
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from catalogtool.protect.cipher import SubstituteCipher
from catalogtool.protect.container import decode_container, encode_container
from catalogtool.protect.encrypted_store import EncryptedStore
from catalogtool.protect.ops import (
    REMINDER_DELETION,
    REMINDER_OLD_PASSPHRASE,
    WARNING_PLAINTEXT,
    change_passphrase,
    decrypt_catalog,
    encrypt_catalog,
)
from catalogtool.records import assemble_record_for_write, dump_yaml


PASSPHRASE = "correct horse battery staple and more words"
NEW_PASSPHRASE = "a brand new correct horse battery staple phrase"


def make_record(record_id="test-a1b2", **overrides):
    """A valid record (fictional data)."""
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


def write_record(folder: Path, record, archived=False):
    """Write a record file into a folder."""
    name = f"{record['id']}.archived.yaml" if archived else f"{record['id']}.yaml"
    (folder / name).write_text(dump_yaml(assemble_record_for_write(record)),
                               encoding="utf-8")
    return name


class OpsTestCase(unittest.TestCase):
    """The temporary directory and the captured output."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.root = Path(self.temp_dir)
        self.cipher = SubstituteCipher()
        self.output = io.StringIO()
        self.error = io.StringIO()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def run_op(self, function, *args, **kwargs):
        """Run an operation and capture its output."""
        with redirect_stdout(self.output), redirect_stderr(self.error):
            code = function(*args, **kwargs)
        return code

    @property
    def out(self):
        return self.output.getvalue()

    @property
    def err(self):
        return self.error.getvalue()


class TestEncryptCatalog(OpsTestCase):
    """encrypt-catalog SRC_DIR DST_FILE (3.9)."""

    def setUp(self):
        super().setUp()
        self.src = self.root / "source"
        self.src.mkdir()
        self.dst = self.root / "catalog.age"

    def encrypt(self, **kwargs):
        options = dict(cipher=self.cipher,
                       passphrase_source=lambda: PASSPHRASE,
                       input_func=lambda prompt: "")
        options.update(kwargs)
        return self.run_op(encrypt_catalog, self.src, self.dst, **options)

    def test_an_empty_folder_gives_an_empty_catalog(self):
        code = self.encrypt()
        self.assertEqual(code, 0)
        self.assertTrue(self.dst.exists())
        content = self.cipher.decrypt(self.dst.read_bytes(), PASSPHRASE)
        self.assertEqual(decode_container(content), {})

    def test_the_record_files_go_into_the_container(self):
        write_record(self.src, make_record("test-a1b2"))
        write_record(self.src, make_record("test-c3d4", title="Second"))
        code = self.encrypt()
        self.assertEqual(code, 0)
        content = self.cipher.decrypt(self.dst.read_bytes(), PASSPHRASE)
        files = decode_container(content)
        self.assertEqual(sorted(files), ["test-a1b2.yaml", "test-c3d4.yaml"])

    def test_the_other_files_are_not_touched(self):
        write_record(self.src, make_record("test-a1b2"))
        (self.src / "notes.txt").write_text("not a record", encoding="utf-8")
        code = self.encrypt()
        self.assertEqual(code, 0)
        self.assertTrue((self.src / "notes.txt").exists())

    def test_the_verification_compares_every_file(self):
        write_record(self.src, make_record("test-a1b2"))
        code = self.encrypt()
        self.assertEqual(code, 0)
        content = self.cipher.decrypt(self.dst.read_bytes(), PASSPHRASE)
        files = decode_container(content)
        original = (self.src / "test-a1b2.yaml").read_text(encoding="utf-8")
        self.assertEqual(files["test-a1b2.yaml"], original)

    def test_an_existing_destination_is_refused(self):
        self.dst.write_bytes(b"already there")
        code = self.encrypt()
        self.assertEqual(code, 1)
        self.assertIn("already exists", self.err)

    def test_a_missing_source_is_refused(self):
        code = self.run_op(encrypt_catalog, self.root / "missing", self.dst,
                           cipher=self.cipher,
                           passphrase_source=lambda: PASSPHRASE,
                           input_func=lambda prompt: "")
        self.assertEqual(code, 1)
        self.assertFalse(self.dst.exists())

    def test_the_validation_errors_stop_the_command(self):
        """A record with an error (E03: no title) stops the command."""
        record = make_record("test-a1b2")
        del record["title"]
        (self.src / "test-a1b2.yaml").write_text(
            dump_yaml(assemble_record_for_write(record)), encoding="utf-8")
        code = self.encrypt()
        self.assertEqual(code, 1)
        self.assertFalse(self.dst.exists())
        self.assertIn("E03", self.out)

    def test_the_validation_warnings_do_not_stop_the_command(self):
        """A record with a warning (W02: no methods) does not stop it."""
        record = make_record("test-a1b2", auth_methods=[])
        (self.src / "test-a1b2.yaml").write_text(
            dump_yaml(assemble_record_for_write(record)), encoding="utf-8")
        code = self.encrypt()
        self.assertEqual(code, 0)
        self.assertTrue(self.dst.exists())

    def test_an_unreadable_file_is_an_error(self):
        (self.src / "test-a1b2.yaml").write_bytes(b"\xff\xfe\x00")
        code = self.encrypt()
        self.assertEqual(code, 1)
        self.assertFalse(self.dst.exists())

    def test_the_offer_of_deletion_asks_for_the_word_delete(self):
        write_record(self.src, make_record("test-a1b2"))
        asked = []

        def input_func(prompt):
            asked.append(prompt)
            return "delete"

        code = self.encrypt(input_func=input_func)
        self.assertEqual(code, 0)
        self.assertEqual(len(asked), 1)
        self.assertIn("delete", asked[0])
        # The included record file is deleted
        self.assertFalse((self.src / "test-a1b2.yaml").exists())

    def test_the_offer_keeps_the_files_when_another_word_is_typed(self):
        write_record(self.src, make_record("test-a1b2"))
        code = self.encrypt(input_func=lambda prompt: "no")
        self.assertEqual(code, 0)
        self.assertTrue((self.src / "test-a1b2.yaml").exists())

    def test_only_the_included_record_files_are_deleted(self):
        write_record(self.src, make_record("test-a1b2"))
        (self.src / "notes.txt").write_text("not a record", encoding="utf-8")
        code = self.encrypt(input_func=lambda prompt: "delete")
        self.assertEqual(code, 0)
        self.assertFalse((self.src / "test-a1b2.yaml").exists())
        self.assertTrue((self.src / "notes.txt").exists())

    def test_the_folder_is_removed_only_when_it_is_empty(self):
        write_record(self.src, make_record("test-a1b2"))
        (self.src / "notes.txt").write_text("not a record", encoding="utf-8")
        code = self.encrypt(input_func=lambda prompt: "delete")
        self.assertEqual(code, 0)
        self.assertTrue(self.src.exists())

    def test_the_folder_is_removed_when_it_becomes_empty(self):
        write_record(self.src, make_record("test-a1b2"))
        code = self.encrypt(input_func=lambda prompt: "delete")
        self.assertEqual(code, 0)
        self.assertFalse(self.src.exists())

    def test_no_offer_under_no_input(self):
        write_record(self.src, make_record("test-a1b2"))
        asked = []

        def input_func(prompt):
            asked.append(prompt)
            return "delete"

        code = self.encrypt(no_input=True, input_func=input_func)
        self.assertEqual(code, 0)
        self.assertEqual(asked, [])
        self.assertTrue((self.src / "test-a1b2.yaml").exists())

    def test_no_offer_for_an_empty_folder(self):
        asked = []

        def input_func(prompt):
            asked.append(prompt)
            return "delete"

        code = self.encrypt(input_func=input_func)
        self.assertEqual(code, 0)
        self.assertEqual(asked, [])

    def test_the_reminder_about_the_storage_is_printed(self):
        code = self.encrypt()
        self.assertEqual(code, 0)
        self.assertIn(REMINDER_DELETION, self.out)

    def test_the_passphrase_is_never_printed(self):
        write_record(self.src, make_record("test-a1b2"))
        code = self.encrypt()
        self.assertEqual(code, 0)
        self.assertNotIn(PASSPHRASE, self.out)
        self.assertNotIn(PASSPHRASE, self.err)

    def test_the_temporary_file_is_removed(self):
        code = self.encrypt()
        self.assertEqual(code, 0)
        names = sorted(p.name for p in self.root.iterdir() if p.name.endswith(".tmp"))
        self.assertEqual(names, [])


class TestDecryptCatalog(OpsTestCase):
    """decrypt-catalog SRC_FILE DST_DIR (3.9)."""

    def setUp(self):
        super().setUp()
        self.src = self.root / "catalog.age"
        self.dst = self.root / "plain"
        self.dst.mkdir()
        self.files = {"test-a1b2.yaml": "schema_version: 1\nid: test-a1b2\n"}
        self.src.write_bytes(self.cipher.encrypt(
            encode_container(self.files), PASSPHRASE))

    def decrypt(self, **kwargs):
        options = dict(cipher=self.cipher,
                       passphrase_source=lambda: PASSPHRASE,
                       input_func=lambda prompt: "decrypt")
        options.update(kwargs)
        return self.run_op(decrypt_catalog, self.src, self.dst, **options)

    def test_the_files_are_written(self):
        code = self.decrypt()
        self.assertEqual(code, 0)
        self.assertEqual((self.dst / "test-a1b2.yaml").read_text(encoding="utf-8"),
                         self.files["test-a1b2.yaml"])

    def test_the_source_file_is_not_changed(self):
        before = self.src.read_bytes()
        code = self.decrypt()
        self.assertEqual(code, 0)
        self.assertEqual(self.src.read_bytes(), before)

    def test_a_missing_destination_is_refused(self):
        shutil.rmtree(self.dst)
        code = self.decrypt()
        self.assertEqual(code, 1)
        self.assertIn("does not exist", self.err)

    def test_a_non_empty_destination_is_refused(self):
        (self.dst / "other.txt").write_text("x", encoding="utf-8")
        code = self.decrypt()
        self.assertEqual(code, 1)
        self.assertIn("not empty", self.err)

    def test_the_word_decrypt_is_required(self):
        code = self.decrypt(input_func=lambda prompt: "yes")
        self.assertEqual(code, 1)
        self.assertEqual(list(self.dst.iterdir()), [])

    def test_the_word_decrypt_is_not_bypassed_by_no_input(self):
        code = self.decrypt(no_input=True, input_func=lambda prompt: "yes")
        self.assertEqual(code, 1)
        self.assertEqual(list(self.dst.iterdir()), [])

    def test_the_word_decrypt_is_asked(self):
        asked = []

        def input_func(prompt):
            asked.append(prompt)
            return "decrypt"

        code = self.decrypt(input_func=input_func)
        self.assertEqual(code, 0)
        self.assertEqual(len(asked), 1)
        self.assertIn("decrypt", asked[0])

    def test_the_plaintext_warning_is_printed(self):
        code = self.decrypt()
        self.assertEqual(code, 0)
        self.assertIn(WARNING_PLAINTEXT, self.out)

    def test_a_wrong_passphrase_gives_an_error(self):
        code = self.decrypt(passphrase_source=lambda: "a wrong passphrase here")
        self.assertEqual(code, 1)
        self.assertIn("wrong passphrase or damaged file", self.err)

    def test_a_file_without_the_header_is_refused(self):
        self.src.write_bytes(b"not an age file\n")
        code = self.decrypt()
        self.assertEqual(code, 1)
        self.assertIn("not an encrypted catalog", self.err)

    def test_no_temporary_file_is_left(self):
        code = self.decrypt()
        self.assertEqual(code, 0)
        self.assertEqual(sorted(p.name for p in self.dst.iterdir()),
                         ["test-a1b2.yaml"])


class TestChangePassphrase(OpsTestCase):
    """change-passphrase (3.9)."""

    def setUp(self):
        super().setUp()
        self.path = self.root / "catalog.age"
        self.path.write_bytes(self.cipher.encrypt(
            encode_container({"test-a1b2.yaml": "id: test-a1b2\n"}), PASSPHRASE))

    def change(self, **kwargs):
        options = dict(cipher=self.cipher,
                       passphrase_source=lambda: PASSPHRASE,
                       new_passphrase_source=lambda: NEW_PASSPHRASE)
        options.update(kwargs)
        return self.run_op(change_passphrase, self.path, **options)

    def test_the_new_passphrase_opens_the_catalog(self):
        code = self.change()
        self.assertEqual(code, 0)
        store = EncryptedStore(self.path, cipher=self.cipher,
                               passphrase_source=lambda: NEW_PASSPHRASE)
        self.assertIn("test-a1b2.yaml", store.names())
        store.close()

    def test_the_old_passphrase_does_not_open_the_catalog(self):
        code = self.change()
        self.assertEqual(code, 0)
        with self.assertRaises(Exception):
            EncryptedStore(self.path, cipher=self.cipher,
                           passphrase_source=lambda: PASSPHRASE)

    def test_the_previous_generation_stays_and_opens_with_the_old_passphrase(self):
        code = self.change()
        self.assertEqual(code, 0)
        previous = self.root / "catalog.age.prev"
        self.assertTrue(previous.exists())
        store = EncryptedStore(previous, cipher=self.cipher,
                               passphrase_source=lambda: PASSPHRASE)
        self.assertIn("test-a1b2.yaml", store.names())
        store.close()

    def test_the_reminder_about_the_old_passphrase_is_printed(self):
        code = self.change()
        self.assertEqual(code, 0)
        self.assertIn("catalog.age.prev", self.out)
        self.assertIn(REMINDER_OLD_PASSPHRASE.split("{")[0].strip(), self.out)

    def test_the_passphrases_are_never_printed(self):
        code = self.change()
        self.assertEqual(code, 0)
        self.assertNotIn(PASSPHRASE, self.out)
        self.assertNotIn(NEW_PASSPHRASE, self.out)
        self.assertNotIn(PASSPHRASE, self.err)
        self.assertNotIn(NEW_PASSPHRASE, self.err)

    def test_a_wrong_current_passphrase_gives_an_error(self):
        code = self.change(passphrase_source=lambda: "a wrong passphrase here")
        self.assertEqual(code, 1)
        self.assertIn("wrong passphrase or damaged file", self.err)

    def test_no_temporary_file_is_left(self):
        code = self.change()
        self.assertEqual(code, 0)
        names = sorted(p.name for p in self.root.iterdir())
        self.assertEqual(names, ["catalog.age", "catalog.age.prev"])


if __name__ == "__main__":
    unittest.main()
