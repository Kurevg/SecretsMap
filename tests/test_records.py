"""
Tests for records.py: YAML loading, duplicate key detection, BOM, date normalization.
"""
import unittest
import tempfile
import os
from pathlib import Path

from catalogtool.records import (
    load_yaml, normalize_record_dates, load_record, load_all_records,
    assemble_record_for_write, dump_yaml, DuplicateKeyError
)
from catalogtool.store import write_file_atomic


class TestLoadYAML(unittest.TestCase):
    def test_load_basic(self):
        content = "key: value\nnumber: 42\n"
        result = load_yaml(content)
        self.assertEqual(result, {"key": "value", "number": 42})

    def test_load_nested(self):
        content = "auth_methods:\n  - type: password\n    storage: vault1\n"
        result = load_yaml(content)
        self.assertEqual(result["auth_methods"][0]["type"], "password")

    def test_load_duplicate_keys_raises(self):
        content = "key: value1\nkey: value2\n"
        with self.assertRaises(DuplicateKeyError):
            load_yaml(content)

    def test_load_duplicate_keys_nested(self):
        content = "auth_methods:\n  - type: password\n    type: totp\n"
        with self.assertRaises(DuplicateKeyError):
            load_yaml(content)

    def test_load_yaml_traps(self):
        # YAML traps: no, on, 1e3 should be strings if quoted
        content = 'bool_false: "no"\nbool_true: "on"\nsci_notation: "1e3"\n'
        result = load_yaml(content)
        self.assertEqual(result["bool_false"], "no")
        self.assertEqual(result["bool_true"], "on")
        self.assertEqual(result["sci_notation"], "1e3")

    def test_load_yaml_unquoted_traps(self):
        # Unquoted these become bool/string in YAML 1.2
        # PyYAML with SafeLoader follows YAML 1.2: no/on are bool, but 1e3 is string
        content = "bool_false: no\nbool_true: on\nsci_notation: 1e3\n"
        result = load_yaml(content)
        self.assertEqual(result["bool_false"], False)
        self.assertEqual(result["bool_true"], True)
        self.assertEqual(result["sci_notation"], "1e3")  # YAML 1.2 treats as string

    def test_load_cyrillic(self):
        content = "title: Сбербанк\nnotes: Примечание\n"
        result = load_yaml(content)
        self.assertEqual(result["title"], "Сбербанк")
        self.assertEqual(result["notes"], "Примечание")

    def test_load_root_not_mapping(self):
        content = "- item1\n- item2\n"
        result = load_yaml(content)
        self.assertIsInstance(result, list)
        # load_record will catch this and raise ValueError


class TestNormalizeRecordDates(unittest.TestCase):
    def test_normalize_created(self):
        record = {"created": "2024-03-01"}
        normalize_record_dates(record)
        self.assertEqual(record["created"], "2024-03-01")

    def test_normalize_archive_date(self):
        record = {"archive": {"date": "2024-03-01", "reason": "test"}}
        normalize_record_dates(record)
        self.assertEqual(record["archive"]["date"], "2024-03-01")

    def test_normalize_rotated_auth_methods(self):
        record = {"auth_methods": [{"type": "password", "storage": "vault1", "rotated": "2024-03-01"}]}
        normalize_record_dates(record)
        self.assertEqual(record["auth_methods"][0]["rotated"], "2024-03-01")

    def test_normalize_rotated_recovery(self):
        record = {"recovery": [{"type": "recovery_codes", "storage": "vault1", "rotated": "2024-03-01"}]}
        normalize_record_dates(record)
        self.assertEqual(record["recovery"][0]["rotated"], "2024-03-01")

    def test_normalize_date_objects(self):
        from datetime import date, datetime
        record = {
            "created": date(2024, 3, 1),
            "archive": {"date": date(2024, 3, 1), "reason": "test"},
            "auth_methods": [{"type": "password", "storage": "vault1", "rotated": date(2024, 3, 1)}],
            "recovery": [{"type": "recovery_codes", "storage": "vault1", "rotated": date(2024, 3, 1)}],
        }
        normalize_record_dates(record)
        self.assertEqual(record["created"], "2024-03-01")
        self.assertEqual(record["archive"]["date"], "2024-03-01")
        self.assertEqual(record["auth_methods"][0]["rotated"], "2024-03-01")
        self.assertEqual(record["recovery"][0]["rotated"], "2024-03-01")


class TestLoadRecord(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.catalog_dir = Path(self.temp_dir) / "catalog"
        self.catalog_dir.mkdir()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_load_record_basic(self):
        content = """schema_version: 1
id: test-a1b2
title: Test
service: test
status: active
criticality: trivial
created: "2024-03-01"
auth_methods: []
"""
        write_file_atomic(self.catalog_dir, "test-a1b2.yaml", content)
        record = load_record(self.catalog_dir, "test-a1b2.yaml")
        self.assertEqual(record["id"], "test-a1b2")
        self.assertEqual(record["title"], "Test")

    def test_load_record_with_bom(self):
        content = """schema_version: 1
id: test-a1b2
title: Test
service: test
status: active
criticality: trivial
created: "2024-03-01"
auth_methods: []
"""
        filepath = self.catalog_dir / "test-a1b2.yaml"
        with open(filepath, "wb") as f:
            f.write(b"\xef\xbb\xbf")  # UTF-8 BOM
            f.write(content.encode("utf-8"))
        record = load_record(self.catalog_dir, "test-a1b2.yaml")
        self.assertEqual(record["id"], "test-a1b2")

    def test_load_record_unquoted_date(self):
        content = """schema_version: 1
id: test-a1b2
title: Test
service: test
status: active
criticality: trivial
created: 2024-03-01
auth_methods: []
"""
        write_file_atomic(self.catalog_dir, "test-a1b2.yaml", content)
        record = load_record(self.catalog_dir, "test-a1b2.yaml")
        # Unquoted dates are parsed as date objects by YAML
        from datetime import date
        self.assertEqual(record["created"], date(2024, 3, 1))

    def test_load_record_duplicate_keys(self):
        content = """schema_version: 1
id: test-a1b2
id: test-c3d4
title: Test
service: test
status: active
criticality: trivial
created: "2024-03-01"
auth_methods: []
"""
        write_file_atomic(self.catalog_dir, "test-a1b2.yaml", content)
        with self.assertRaises(DuplicateKeyError):
            load_record(self.catalog_dir, "test-a1b2.yaml")

    def test_load_record_not_mapping(self):
        content = "- item1\n- item2\n"
        write_file_atomic(self.catalog_dir, "test-a1b2.yaml", content)
        with self.assertRaises(ValueError):
            load_record(self.catalog_dir, "test-a1b2.yaml")


class TestAssembleRecordForWrite(unittest.TestCase):
    def test_assemble_preserves_dates_as_strings(self):
        record = {
            "created": "2024-03-01",
            "archive": {"date": "2024-03-01", "reason": "test"},
            "auth_methods": [{"type": "password", "storage": "vault1", "rotated": "2024-03-01"}],
            "recovery": [{"type": "recovery_codes", "storage": "vault1", "rotated": "2024-03-01"}],
        }
        result = assemble_record_for_write(record)
        self.assertIsInstance(result["created"], str)
        self.assertIsInstance(result["archive"]["date"], str)
        self.assertIsInstance(result["auth_methods"][0]["rotated"], str)
        self.assertIsInstance(result["recovery"][0]["rotated"], str)

    def test_assemble_deep_copy(self):
        record = {"created": "2024-03-01", "auth_methods": []}
        result = assemble_record_for_write(record)
        result["created"] = "2025-01-01"
        self.assertEqual(record["created"], "2024-03-01")


class TestDumpYAML(unittest.TestCase):
    def test_dump_basic(self):
        record = {"schema_version": 1, "id": "test-a1b2", "auth_methods": []}
        yaml_str = dump_yaml(record)
        self.assertIn("schema_version: 1", yaml_str)
        self.assertIn("id: test-a1b2", yaml_str)

    def test_dump_unicode(self):
        record = {"title": "Сбербанк", "notes": "Примечание"}
        yaml_str = dump_yaml(record)
        self.assertIn("Сбербанк", yaml_str)
        self.assertIn("Примечание", yaml_str)

    def test_dump_key_order(self):
        # dump_yaml uses sort_keys=False so order is preserved
        record = {"z": 1, "a": 2}
        yaml_str = dump_yaml(record)
        # In Python 3.7+, dict preserves insertion order
        self.assertTrue(yaml_str.index("z:") < yaml_str.index("a:"))


if __name__ == "__main__":
    unittest.main()