# SPDX-License-Identifier: GPL-3.0-only
"""
Test set 9 of 3.13: no plaintext on disk.

After the operations of the encrypted mode no file of the catalog folder and
no file of the temporary directory may contain a known marker string. The
decrypt-catalog command is the documented exception (it writes plaintext on
purpose) and is therefore not covered here.
"""
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from catalogtool.protect.cipher import SubstituteCipher
from catalogtool.protect.container import encode_container
from catalogtool.protect.encrypted_store import EncryptedStore
from catalogtool.records import assemble_record_for_write, dump_yaml


# The marker of the fictional test data: it must never reach the disk
MARKER = "PLAINTEXT-MARKER-7f3a91"

PASSPHRASE = "correct horse battery staple and more words"


def make_record(record_id: str = "test-a1b2") -> dict:
    """A fictional record that carries the marker."""
    return {
        "schema_version": 1,
        "id": record_id,
        "title": "Test Record",
        "service": "testservice",
        "status": "active",
        "criticality": "trivial",
        "created": "2024-03-01",
        "auth_methods": [{"type": "password", "storage": "vault3",
                          "notes": MARKER}],
        "recovery": [],
        "notes": MARKER,
    }


class TestNoPlaintextOnDisk(unittest.TestCase):
    """No file on disk may hold the marker of the records."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.work_dir = Path(self.temp_dir) / "work"
        self.work_dir.mkdir()
        self.catalog_path = self.work_dir / "catalog.age"

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    # --- the helpers --------------------------------------------------------

    def open_store(self, files=None) -> EncryptedStore:
        """Create the encrypted catalog file and open it."""
        cipher = SubstituteCipher()
        self.catalog_path.write_bytes(
            cipher.encrypt(encode_container(files or {}), PASSPHRASE))
        return EncryptedStore(
            self.catalog_path,
            cipher=SubstituteCipher(),
            passphrase_source=lambda: PASSPHRASE,
        )

    def scan(self) -> list:
        """
        The files of the catalog folder and of the temporary directory that
        contain the marker.
        """
        found = []
        directories = [self.work_dir, Path(tempfile.gettempdir())]
        seen = set()
        for directory in directories:
            try:
                resolved = directory.resolve()
            except OSError:
                continue
            if resolved in seen:
                continue
            seen.add(resolved)
            for path in resolved.rglob("*"):
                if not path.is_file():
                    continue
                try:
                    data = path.read_bytes()
                except OSError:
                    continue
                if MARKER.encode("utf-8") in data:
                    found.append(str(path))
        return found

    # --- the tests ----------------------------------------------------------

    def test_the_marker_of_a_new_record_does_not_reach_the_disk(self):
        store = self.open_store()
        content = dump_yaml(assemble_record_for_write(make_record()))
        store.write("test-a1b2.yaml", content)
        store.commit()
        store.close()
        self.assertEqual(self.scan(), [])

    def test_the_marker_of_an_edited_record_does_not_reach_the_disk(self):
        store = self.open_store({"test-a1b2.yaml":
                                 dump_yaml(assemble_record_for_write(make_record()))})
        record = make_record()
        record["notes"] = MARKER + " edited"
        store.write("test-a1b2.yaml", dump_yaml(assemble_record_for_write(record)))
        store.commit()
        store.close()
        self.assertEqual(self.scan(), [])

    def test_the_marker_of_a_deleted_record_does_not_reach_the_disk(self):
        store = self.open_store({"test-a1b2.yaml":
                                 dump_yaml(assemble_record_for_write(make_record()))})
        store.delete("test-a1b2.yaml")
        store.commit()
        store.close()
        self.assertEqual(self.scan(), [])

    def test_the_marker_does_not_reach_the_disk_after_a_failed_commit(self):
        store = self.open_store()
        content = dump_yaml(assemble_record_for_write(make_record()))
        store.write("test-a1b2.yaml", content)

        # The check of step 2 of 3.8 fails: the file on disk is damaged.
        original_decrypt = store._cipher.decrypt

        def failing_decrypt(data, passphrase):
            return b"a different content"

        store._cipher.decrypt = failing_decrypt
        with self.assertRaises(Exception):
            store.commit()
        store._cipher.decrypt = original_decrypt
        store.close()
        self.assertEqual(self.scan(), [])

    def test_the_marker_does_not_reach_the_disk_after_a_passphrase_change(self):
        store = self.open_store({"test-a1b2.yaml":
                                 dump_yaml(assemble_record_for_write(make_record()))})
        store.commit(passphrase="another long correct horse battery phrase")
        store.close()
        self.assertEqual(self.scan(), [])

    def test_the_catalog_file_holds_no_plaintext(self):
        store = self.open_store()
        content = dump_yaml(assemble_record_for_write(make_record()))
        store.write("test-a1b2.yaml", content)
        store.commit()
        store.close()
        raw = self.catalog_path.read_bytes()
        self.assertNotIn(MARKER.encode("utf-8"), raw)
        self.assertNotIn(b"testservice", raw)

    def test_the_previous_generation_holds_no_plaintext(self):
        store = self.open_store()
        content = dump_yaml(assemble_record_for_write(make_record()))
        store.write("test-a1b2.yaml", content)
        store.commit()
        store.close()
        previous = self.work_dir / "catalog.age.prev"
        self.assertTrue(previous.exists())
        raw = previous.read_bytes()
        self.assertNotIn(MARKER.encode("utf-8"), raw)
        self.assertNotIn(b"testservice", raw)

    def test_no_temporary_file_is_left_behind(self):
        store = self.open_store()
        content = dump_yaml(assemble_record_for_write(make_record()))
        store.write("test-a1b2.yaml", content)
        store.commit()
        store.close()
        leftovers = [p.name for p in self.work_dir.iterdir() if p.name.endswith(".tmp")]
        self.assertEqual(leftovers, [])


if __name__ == "__main__":
    unittest.main()
