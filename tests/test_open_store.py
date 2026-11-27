# SPDX-License-Identifier: GPL-3.0-only
"""
Test set 3 of 3.13: the choice of the mode by the path (3.4).
"""
import shutil
import tempfile
import unittest
from pathlib import Path

from catalogtool.protect.cipher import AGE_MAGIC, SubstituteCipher
from catalogtool.protect.container import encode_container
from catalogtool.protect.encrypted_store import EncryptedStore
from catalogtool.store import FolderStore, StoreError, open_store


PASSPHRASE = "correct horse battery staple and more words"


class CountingPassphraseSource:
    """A passphrase source that counts the calls."""

    def __init__(self, passphrase=PASSPHRASE):
        self.passphrase = passphrase
        self.calls = 0

    def __call__(self):
        self.calls += 1
        return self.passphrase


class TestOpenStore(unittest.TestCase):
    """open_store chooses the implementation by the type of the path."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.root = Path(self.temp_dir)
        self.source = CountingPassphraseSource()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _write_encrypted(self, name="catalog.age", files=None):
        path = self.root / name
        cipher = SubstituteCipher()
        path.write_bytes(cipher.encrypt(
            encode_container(files or {}), PASSPHRASE))
        return path

    def test_a_folder_gives_a_folder_store(self):
        folder = self.root / "catalog"
        folder.mkdir()
        store = open_store(folder)
        self.assertIsInstance(store, FolderStore)
        self.assertEqual(store.names(), [])
        # The passphrase is never asked in the plain-folder mode
        self.assertEqual(self.source.calls, 0)

    def test_a_file_gives_an_encrypted_store(self):
        path = self._write_encrypted()
        store = open_store(path, cipher=SubstituteCipher(),
                           passphrase_source=self.source)
        self.assertIsInstance(store, EncryptedStore)
        self.assertEqual(store.names(), [])
        self.assertEqual(self.source.calls, 1)
        store.close()

    def test_a_nonexistent_path_is_an_error(self):
        with self.assertRaises(StoreError) as context:
            open_store(self.root / "missing")
        self.assertIn("does not exist", str(context.exception))
        # Nothing is created
        self.assertFalse((self.root / "missing").exists())
        self.assertEqual(self.source.calls, 0)

    def test_an_empty_file_is_not_an_encrypted_catalog(self):
        path = self.root / "empty.age"
        path.write_bytes(b"")
        with self.assertRaises(StoreError) as context:
            open_store(path, cipher=SubstituteCipher(),
                       passphrase_source=self.source)
        self.assertIn("not an encrypted catalog", str(context.exception))
        # The passphrase source is never called
        self.assertEqual(self.source.calls, 0)

    def test_a_file_without_the_age_header_is_refused(self):
        path = self.root / "plain.age"
        path.write_text("this is not an age file at all\n")
        with self.assertRaises(StoreError) as context:
            open_store(path, cipher=SubstituteCipher(),
                       passphrase_source=self.source)
        self.assertIn("not an encrypted catalog", str(context.exception))
        self.assertEqual(self.source.calls, 0)

    def test_an_armored_file_is_refused(self):
        """The armored format is not accepted (3.4)."""
        path = self.root / "armored.age"
        path.write_bytes(b"-----BEGIN AGE ENCRYPTED FILE-----\n"
                          b"YWdlLWVuY3J5cHRpb24ub3JnL3Yx\n"
                          b"-----END AGE ENCRYPTED FILE-----\n")
        with self.assertRaises(StoreError) as context:
            open_store(path, cipher=SubstituteCipher(),
                       passphrase_source=self.source)
        self.assertIn("not an encrypted catalog", str(context.exception))
        self.assertEqual(self.source.calls, 0)

    def test_the_previous_generation_can_be_opened(self):
        """<name>.prev is a normal encrypted file (3.4)."""
        path = self._write_encrypted("catalog.age")
        previous = self.root / "catalog.age.prev"
        previous.write_bytes(path.read_bytes())
        store = open_store(previous, cipher=SubstituteCipher(),
                           passphrase_source=self.source)
        self.assertIsInstance(store, EncryptedStore)
        store.close()

    def test_a_file_with_any_name_can_be_opened(self):
        path = self._write_encrypted("my catalog (copy).age")
        store = open_store(path, cipher=SubstituteCipher(),
                           passphrase_source=self.source)
        self.assertIsInstance(store, EncryptedStore)
        store.close()

    def test_the_magic_is_the_header_of_the_age_format(self):
        self.assertEqual(AGE_MAGIC, b"age-encryption.org/v1")
        self.assertEqual(SubstituteCipher.magic, AGE_MAGIC)


if __name__ == "__main__":
    unittest.main()
