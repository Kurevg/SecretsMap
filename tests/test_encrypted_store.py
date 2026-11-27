# SPDX-License-Identifier: GPL-3.0-only
"""
Test sets 4 and 5 of 3.13: the writing of the encrypted catalog (3.8) and
the open errors.
"""
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from catalogtool.protect.cipher import DecryptionError, SubstituteCipher
from catalogtool.protect.container import encode_container
from catalogtool.protect.encrypted_store import EncryptedStore
from catalogtool.store import StoreError


PASSPHRASE = "correct horse battery staple and more words"
OTHER_PASSPHRASE = "another correct horse battery staple phrase"


def make_encrypted(path: Path, files=None, passphrase=PASSPHRASE) -> Path:
    """Create an encrypted catalog file with the substitute cipher."""
    cipher = SubstituteCipher()
    path.write_bytes(cipher.encrypt(encode_container(files or {}), passphrase))
    return path


class OperationRecorder:
    """
    A recorder of the file operations of a directory.

    The os.replace and the writes of the files are recorded, so that the
    order of the steps of 3.8 can be checked.
    """

    def __init__(self, directory: Path):
        self.directory = directory
        self.operations = []
        self._real_replace = os.replace
        self._real_open = open

    def __enter__(self):
        recorder = self

        def recording_replace(source, target):
            recorder.operations.append(
                ("replace", Path(source).name, Path(target).name))
            return recorder._real_replace(source, target)

        def recording_open(file, mode="r", *args, **kwargs):
            name = Path(file).name if isinstance(file, (str, Path)) else str(file)
            if "w" in mode:
                recorder.operations.append(("write", name, ""))
            elif "r" in mode:
                recorder.operations.append(("read", name, ""))
            return recorder._real_open(file, mode, *args, **kwargs)

        os.replace = recording_replace
        self._real_open = open
        import builtins
        builtins.open = recording_open
        self._recording_open = recording_open
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        os.replace = self._real_replace
        import builtins
        builtins.open = self._real_open
        return False


class TestEncryptedStoreWriting(unittest.TestCase):
    """The writing of the encrypted catalog (3.8)."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.root = Path(self.temp_dir)
        self.path = self.root / "catalog.age"
        self.cipher = SubstituteCipher()
        make_encrypted(self.path, {"test-a1b2.yaml": "id: test-a1b2\n"})

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def open_store(self, passphrase=PASSPHRASE):
        return EncryptedStore(self.path, cipher=self.cipher,
                              passphrase_source=lambda: passphrase)

    def test_the_write_changes_the_memory_only(self):
        store = self.open_store()
        store.write("test-c3d4.yaml", "id: test-c3d4\n")
        self.assertIn("test-c3d4.yaml", store.names())
        # Nothing reached the disk yet
        self.assertNotIn(b"test-c3d4", self.path.read_bytes())
        store.close()

    def test_the_delete_changes_the_memory_only(self):
        store = self.open_store()
        store.delete("test-a1b2.yaml")
        self.assertNotIn("test-a1b2.yaml", store.names())
        store.close()

    def test_the_commit_writes_the_file(self):
        store = self.open_store()
        store.write("test-c3d4.yaml", "id: test-c3d4\n")
        store.commit()
        store.close()
        # The file on disk holds the new record
        store = self.open_store()
        self.assertIn("test-c3d4.yaml", store.names())
        self.assertIn("test-a1b2.yaml", store.names())
        store.close()

    def test_the_commit_leaves_no_temporary_file(self):
        store = self.open_store()
        store.write("test-c3d4.yaml", "id: test-c3d4\n")
        store.commit()
        store.close()
        names = sorted(p.name for p in self.root.iterdir())
        self.assertEqual(names, ["catalog.age", "catalog.age.prev"])

    def test_the_order_of_the_steps_of_38(self):
        """The order of the file operations of 3.8."""
        store = self.open_store()
        store.write("test-c3d4.yaml", "id: test-c3d4\n")
        with OperationRecorder(self.root) as recorder:
            store.commit()
        operations = recorder.operations
        # The temporary file is written first
        self.assertEqual(operations[0][0], "write")
        self.assertEqual(operations[0][1], ".catalog.age.tmp")
        # Then it is read back
        self.assertEqual(operations[1][0], "read")
        self.assertEqual(operations[1][1], ".catalog.age.tmp")
        # Then the previous generation is written and replaced
        writes = [op for op in operations if op[0] == "write"]
        replaces = [op for op in operations if op[0] == "replace"]
        self.assertEqual(writes[1][1], ".catalog.age.prev.tmp")
        self.assertEqual(replaces[0], ("replace", ".catalog.age.prev.tmp",
                                       "catalog.age.prev"))
        # And the working file is replaced last
        self.assertEqual(replaces[1], ("replace", ".catalog.age.tmp",
                                       "catalog.age"))

    def test_the_previous_generation_is_refreshed_once_per_session(self):
        store = self.open_store()
        store.write("test-c3d4.yaml", "id: test-c3d4\n")
        store.commit()
        first = (self.root / "catalog.age.prev").read_bytes()
        store.write("test-e5f6.yaml", "id: test-e5f6\n")
        store.commit()
        second = (self.root / "catalog.age.prev").read_bytes()
        # The previous generation was not refreshed a second time
        self.assertEqual(first, second)
        store.close()

    def test_the_previous_generation_is_built_from_the_bytes_read_at_open(self):
        before = self.path.read_bytes()
        store = self.open_store()
        store.write("test-c3d4.yaml", "id: test-c3d4\n")
        store.commit()
        previous = (self.root / "catalog.age.prev").read_bytes()
        self.assertEqual(previous, before)
        store.close()

    def test_the_previous_generation_of_a_new_session_is_refreshed(self):
        store = self.open_store()
        store.write("test-c3d4.yaml", "id: test-c3d4\n")
        store.commit()
        store.close()
        # A new session
        store = self.open_store()
        store.write("test-e5f6.yaml", "id: test-e5f6\n")
        store.commit()
        store.close()
        # The previous generation holds the state of the end of the first
        # session now
        previous = (self.root / "catalog.age.prev").read_bytes()
        cipher = SubstituteCipher()
        content = cipher.decrypt(previous, PASSPHRASE)
        self.assertIn(b"test-c3d4.yaml", content)
        self.assertNotIn(b"test-e5f6.yaml", content)

    def test_a_failed_check_leaves_the_working_file_intact(self):
        """The check of step 2 fails: the working file is not touched."""
        before = self.path.read_bytes()
        store = self.open_store()

        class BrokenCipher(SubstituteCipher):
            def encrypt(self, data, passphrase):
                return super().encrypt(data, passphrase + "other")

        store._cipher = BrokenCipher()
        store.write("test-c3d4.yaml", "id: test-c3d4\n")
        with self.assertRaises(StoreError):
            store.commit()
        self.assertEqual(self.path.read_bytes(), before)
        # No temporary file is left behind
        names = sorted(p.name for p in self.root.iterdir())
        self.assertEqual(names, ["catalog.age"])
        store.close()

    def test_a_failed_write_of_the_previous_generation_stops_the_commit(self):
        before = self.path.read_bytes()
        store = self.open_store()
        store.write("test-c3d4.yaml", "id: test-c3d4\n")

        real_replace = os.replace

        def failing_replace(source, target):
            if str(target).endswith(".prev"):
                raise OSError("simulated failure")
            return real_replace(source, target)

        os.replace = failing_replace
        try:
            with self.assertRaises(StoreError):
                store.commit()
        finally:
            os.replace = real_replace
        # The working file is untouched and no temporary file is left
        self.assertEqual(self.path.read_bytes(), before)
        names = sorted(p.name for p in self.root.iterdir())
        self.assertEqual(names, ["catalog.age"])
        store.close()

    def test_a_multi_step_operation_is_atomic(self):
        """Nothing reaches the disk before the commit (3.7)."""
        store = self.open_store()
        store.write("test-c3d4.yaml", "id: test-c3d4\n")
        store.delete("test-a1b2.yaml")
        # Neither the new file nor the deletion is on the disk
        self.assertNotIn(b"test-c3d4", self.path.read_bytes())
        store.commit()
        store.close()
        content = self.cipher.decrypt(self.path.read_bytes(), PASSPHRASE)
        self.assertIn(b"test-c3d4.yaml", content)
        self.assertNotIn(b"test-a1b2.yaml", content)

    def test_the_close_drops_the_catalog_and_the_passphrase(self):
        store = self.open_store()
        store.close()
        self.assertIsNone(store.raw_bytes)
        self.assertIsNone(store.passphrase)
        with self.assertRaises(StoreError):
            store.names()


class TestEncryptedStoreOpenErrors(unittest.TestCase):
    """The open errors (3.4, 3.5)."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.root = Path(self.temp_dir)
        self.path = self.root / "catalog.age"
        self.cipher = SubstituteCipher()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_a_wrong_passphrase_gives_an_error(self):
        make_encrypted(self.path)
        with self.assertRaises(StoreError) as context:
            EncryptedStore(self.path, cipher=self.cipher,
                           passphrase_source=lambda: OTHER_PASSPHRASE)
        self.assertIn("wrong passphrase or damaged file", str(context.exception))

    def test_a_damaged_file_gives_the_same_error(self):
        make_encrypted(self.path)
        data = bytearray(self.path.read_bytes())
        data[-5] = data[-5] ^ 0xFF
        self.path.write_bytes(bytes(data))
        with self.assertRaises(StoreError) as context:
            EncryptedStore(self.path, cipher=self.cipher,
                           passphrase_source=lambda: PASSPHRASE)
        self.assertIn("wrong passphrase or damaged file", str(context.exception))

    def test_a_file_without_the_header_gives_the_other_error(self):
        self.path.write_bytes(b"not an age file\n")
        with self.assertRaises(StoreError) as context:
            EncryptedStore(self.path, cipher=self.cipher,
                           passphrase_source=lambda: PASSPHRASE)
        self.assertIn("not an encrypted catalog", str(context.exception))

    def test_the_error_message_contains_no_content(self):
        secret = "the secret content of the record"
        make_encrypted(self.path, {"test-a1b2.yaml": secret})
        with self.assertRaises(StoreError) as context:
            EncryptedStore(self.path, cipher=self.cipher,
                           passphrase_source=lambda: OTHER_PASSPHRASE)
        message = str(context.exception)
        self.assertNotIn(secret, message)
        self.assertNotIn(PASSPHRASE, message)
        self.assertNotIn(OTHER_PASSPHRASE, message)

    def test_a_missing_file_gives_an_error(self):
        with self.assertRaises(StoreError):
            EncryptedStore(self.root / "missing.age", cipher=self.cipher,
                           passphrase_source=lambda: PASSPHRASE)

    def test_the_container_error_is_mapped_to_the_open_error(self):
        """A damaged container gives the error of 3.5."""
        data = self.cipher.encrypt(b'{"format":9,"files":{}}', PASSPHRASE)
        self.path.write_bytes(data)
        with self.assertRaises(StoreError) as context:
            EncryptedStore(self.path, cipher=self.cipher,
                           passphrase_source=lambda: PASSPHRASE)
        self.assertIn("wrong passphrase or damaged file", str(context.exception))


class TestSubstituteCipher(unittest.TestCase):
    """The substitute cipher of the tests."""

    def test_the_round_trip(self):
        cipher = SubstituteCipher()
        data = cipher.encrypt(b"hello", PASSPHRASE)
        self.assertEqual(cipher.decrypt(data, PASSPHRASE), b"hello")

    def test_the_output_starts_with_the_magic(self):
        cipher = SubstituteCipher()
        data = cipher.encrypt(b"hello", PASSPHRASE)
        self.assertTrue(data.startswith(b"age-encryption.org/v1"))

    def test_a_wrong_passphrase_gives_a_decryption_error(self):
        cipher = SubstituteCipher()
        data = cipher.encrypt(b"hello", PASSPHRASE)
        with self.assertRaises(DecryptionError):
            cipher.decrypt(data, OTHER_PASSPHRASE)

    def test_a_damaged_file_gives_a_decryption_error(self):
        cipher = SubstituteCipher()
        data = bytearray(cipher.encrypt(b"hello", PASSPHRASE))
        data[-1] = data[-1] ^ 0xFF
        with self.assertRaises(DecryptionError):
            cipher.decrypt(bytes(data), PASSPHRASE)

    def test_the_error_message_contains_no_content(self):
        cipher = SubstituteCipher()
        data = cipher.encrypt(b"the secret content", PASSPHRASE)
        with self.assertRaises(DecryptionError) as context:
            cipher.decrypt(data, OTHER_PASSPHRASE)
        self.assertNotIn("secret", str(context.exception))
        self.assertNotIn(OTHER_PASSPHRASE, str(context.exception))


class TestRealAgeCipher(unittest.TestCase):
    """Real pyrage tests (skipped when pyrage is not installed)."""

    @unittest.skipUnless(
        __import__("importlib.util").util.find_spec("pyrage") is not None,
        "pyrage not installed"
    )
    def test_real_cipher_round_trip(self):
        from catalogtool.protect.age_cipher import AgeCipher
        from catalogtool.protect.cipher import AGE_MAGIC, DecryptionError
        cipher = AgeCipher()
        data = cipher.encrypt(b"hello world", PASSPHRASE)
        self.assertEqual(cipher.decrypt(data, PASSPHRASE), b"hello world")

    @unittest.skipUnless(
        __import__("importlib.util").util.find_spec("pyrage") is not None,
        "pyrage not installed"
    )
    def test_real_cipher_wrong_passphrase(self):
        from catalogtool.protect.age_cipher import AgeCipher
        from catalogtool.protect.cipher import DecryptionError
        cipher = AgeCipher()
        data = cipher.encrypt(b"hello", PASSPHRASE)
        with self.assertRaises(DecryptionError):
            cipher.decrypt(data, OTHER_PASSPHRASE)

    @unittest.skipUnless(
        __import__("importlib.util").util.find_spec("pyrage") is not None,
        "pyrage not installed"
    )
    def test_real_cipher_output_starts_with_magic(self):
        from catalogtool.protect.age_cipher import AgeCipher
        from catalogtool.protect.cipher import AGE_MAGIC
        cipher = AgeCipher()
        data = cipher.encrypt(b"test", PASSPHRASE)
        self.assertTrue(data.startswith(AGE_MAGIC + b"\n"))


if __name__ == "__main__":
    unittest.main()
