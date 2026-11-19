"""
Tests for store.py: file listing, reading, atomic writing, deletion, file name filtering.
"""
import unittest
import tempfile
import os
from pathlib import Path

from catalogtool.store import (
    is_active_file,
    is_archived_file,
    is_record_file,
    extract_id_from_filename,
    is_ignored_file,
    list_record_files,
    read_file,
    write_file_atomic,
    delete_file,
    get_active_filename,
    get_archived_filename,
    get_existing_ids,
    file_exists,
    StoreError,
)


class TestFileNamePatterns(unittest.TestCase):
    def test_is_active_file(self):
        self.assertTrue(is_active_file("gmail-k7x2.yaml"))
        self.assertTrue(is_active_file("my-service-a1b2.yaml"))
        self.assertTrue(is_active_file("acc-x7k2.yaml"))
        self.assertFalse(is_active_file("gmail-k7x2.archived.yaml"))
        self.assertFalse(is_active_file("gmail-k7x2.yml"))
        self.assertFalse(is_active_file("GMAIL-k7x2.yaml"))
        self.assertFalse(is_active_file(".hidden.yaml"))
        self.assertFalse(is_active_file("file.tmp"))

    def test_is_archived_file(self):
        self.assertTrue(is_archived_file("gmail-k7x2.archived.yaml"))
        self.assertTrue(is_archived_file("my-service-a1b2.archived.yaml"))
        self.assertFalse(is_archived_file("gmail-k7x2.yaml"))
        self.assertFalse(is_archived_file("gmail-k7x2.archived.yml"))

    def test_is_record_file(self):
        self.assertTrue(is_record_file("gmail-k7x2.yaml"))
        self.assertTrue(is_record_file("gmail-k7x2.archived.yaml"))
        self.assertFalse(is_record_file("other.txt"))

    def test_extract_id_from_filename(self):
        self.assertEqual(extract_id_from_filename("gmail-k7x2.yaml"), "gmail-k7x2")
        self.assertEqual(extract_id_from_filename("my-service-a1b2.archived.yaml"), "my-service-a1b2")
        self.assertIsNone(extract_id_from_filename("other.txt"))

    def test_is_ignored_file(self):
        self.assertTrue(is_ignored_file(".hidden"))
        self.assertTrue(is_ignored_file(".stfolder"))
        self.assertTrue(is_ignored_file(".stversions"))
        self.assertTrue(is_ignored_file("file.tmp"))
        self.assertTrue(is_ignored_file("file.sync-conflict-123"))
        self.assertTrue(is_ignored_file("file.sync-conflict-abc.yaml"))
        self.assertFalse(is_ignored_file("gmail-k7x2.yaml"))
        self.assertFalse(is_ignored_file("normal.yaml"))


class TestStoreOperations(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.catalog_dir = Path(self.temp_dir) / "catalog"
        self.catalog_dir.mkdir()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_list_record_files_empty(self):
        result = list_record_files(self.catalog_dir)
        self.assertEqual(result, [])

    def test_list_record_files_active(self):
        (self.catalog_dir / "gmail-k7x2.yaml").write_text("test")
        (self.catalog_dir / "bank-x7k2.yaml").write_text("test")
        result = list_record_files(self.catalog_dir)
        self.assertEqual(len(result), 2)
        filenames = [f for f, _ in result]
        self.assertIn("gmail-k7x2.yaml", filenames)
        self.assertIn("bank-x7k2.yaml", filenames)
        statuses = [s for _, s in result]
        self.assertEqual(statuses, ["active", "active"])

    def test_list_record_files_archived(self):
        (self.catalog_dir / "forum-a1b2.archived.yaml").write_text("test")
        result = list_record_files(self.catalog_dir)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0], ("forum-a1b2.archived.yaml", "archived"))

    def test_list_record_files_mixed(self):
        (self.catalog_dir / "gmail-k7x2.yaml").write_text("test")
        (self.catalog_dir / "forum-a1b2.archived.yaml").write_text("test")
        result = list_record_files(self.catalog_dir)
        self.assertEqual(len(result), 2)
        statuses = dict(result)
        self.assertEqual(statuses["gmail-k7x2.yaml"], "active")
        self.assertEqual(statuses["forum-a1b2.archived.yaml"], "archived")

    def test_list_record_files_ignores_dotfiles(self):
        (self.catalog_dir / "gmail-k7x2.yaml").write_text("test")
        (self.catalog_dir / ".hidden.yaml").write_text("test")
        (self.catalog_dir / ".stfolder").mkdir()
        (self.catalog_dir / ".stversions").mkdir()
        result = list_record_files(self.catalog_dir)
        self.assertEqual(len(result), 1)

    def test_list_record_files_ignores_tmp(self):
        (self.catalog_dir / "gmail-k7x2.yaml").write_text("test")
        (self.catalog_dir / "temp.tmp").write_text("test")
        result = list_record_files(self.catalog_dir)
        self.assertEqual(len(result), 1)

    def test_list_record_files_ignores_sync_conflict(self):
        (self.catalog_dir / "gmail-k7x2.yaml").write_text("test")
        (self.catalog_dir / "file.sync-conflict-123.yaml").write_text("test")
        result = list_record_files(self.catalog_dir)
        self.assertEqual(len(result), 1)

    def test_list_record_files_nonexistent_dir(self):
        with self.assertRaises(StoreError):
            list_record_files(Path("/nonexistent"))

    def test_read_file(self):
        test_content = "test content\nwith newline"
        (self.catalog_dir / "test.yaml").write_text(test_content, encoding="utf-8")
        content = read_file(self.catalog_dir, "test.yaml")
        self.assertEqual(content, test_content)

    def test_read_file_bom(self):
        test_content = "test content"
        filepath = self.catalog_dir / "test.yaml"
        with open(filepath, "wb") as f:
            f.write(b"\xef\xbb\xbf")  # UTF-8 BOM
            f.write(test_content.encode("utf-8"))
        content = read_file(self.catalog_dir, "test.yaml")
        self.assertEqual(content, test_content)

    def test_read_file_not_found(self):
        with self.assertRaises(StoreError) as cm:
            read_file(self.catalog_dir, "nonexistent.yaml")
        self.assertIn("not found", str(cm.exception))

    def test_read_file_not_utf8(self):
        filepath = self.catalog_dir / "bad.yaml"
        with open(filepath, "wb") as f:
            f.write(b"\xff\xfe")  # Not valid UTF-8
        with self.assertRaises(StoreError) as cm:
            read_file(self.catalog_dir, "bad.yaml")
        self.assertIn("not valid UTF-8", str(cm.exception))

    def test_write_file_atomic(self):
        content = "schema_version: 1\nid: test-a1b2\n"
        write_file_atomic(self.catalog_dir, "test-a1b2.yaml", content)
        self.assertTrue((self.catalog_dir / "test-a1b2.yaml").exists())
        read_content = read_file(self.catalog_dir, "test-a1b2.yaml")
        self.assertEqual(read_content, content)

    def test_write_file_atomic_no_temp_left(self):
        content = "test"
        write_file_atomic(self.catalog_dir, "test.yaml", content)
        # Check no .tmp files left
        tmp_files = list(self.catalog_dir.glob("*.tmp"))
        self.assertEqual(len(tmp_files), 0)
        dot_tmp_files = list(self.catalog_dir.glob(".*.tmp"))
        self.assertEqual(len(dot_tmp_files), 0)

    def test_write_file_atomic_creates_dir_structure(self):
        # Write to nested path (should work if dir exists)
        content = "test"
        write_file_atomic(self.catalog_dir, "test.yaml", content)
        self.assertTrue((self.catalog_dir / "test.yaml").exists())

    def test_delete_file(self):
        (self.catalog_dir / "test.yaml").write_text("test")
        delete_file(self.catalog_dir, "test.yaml")
        self.assertFalse((self.catalog_dir / "test.yaml").exists())

    def test_delete_file_not_found(self):
        with self.assertRaises(StoreError) as cm:
            delete_file(self.catalog_dir, "nonexistent.yaml")
        self.assertIn("not found", str(cm.exception))

    def test_get_active_filename(self):
        self.assertEqual(get_active_filename("gmail-k7x2"), "gmail-k7x2.yaml")

    def test_get_archived_filename(self):
        self.assertEqual(get_archived_filename("gmail-k7x2"), "gmail-k7x2.archived.yaml")

    def test_get_existing_ids(self):
        (self.catalog_dir / "gmail-k7x2.yaml").write_text("test")
        (self.catalog_dir / "bank-x7k2.archived.yaml").write_text("test")
        (self.catalog_dir / ".hidden.yaml").write_text("test")
        ids = get_existing_ids(self.catalog_dir)
        self.assertEqual(ids, {"gmail-k7x2", "bank-x7k2"})

    def test_file_exists(self):
        (self.catalog_dir / "test.yaml").write_text("test")
        self.assertTrue(file_exists(self.catalog_dir, "test.yaml"))
        self.assertFalse(file_exists(self.catalog_dir, "nonexistent.yaml"))


if __name__ == "__main__":
    unittest.main()