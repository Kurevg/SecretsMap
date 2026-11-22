"""
Tests for validate.py: one test per rule E01-E14, W01-W08, plus reference catalog test.
"""
import unittest
import tempfile
import os
from pathlib import Path

from catalogtool.validate import (
    validate_record, validate_catalog, format_validation_report,
    validate_command, ValidationMessage
)
from catalogtool.store import write_file_atomic
from catalogtool.model import generate_id


def create_valid_record(record_id: str = None, **overrides) -> dict:
    """Create a valid record for testing."""
    if record_id is None:
        record_id = generate_id("test", set())
    record = {
        "schema_version": 1,
        "id": record_id,
        "title": "Test Record",
        "service": "testservice",
        "status": "active",
        "criticality": "trivial",
        "created": "2024-03-01",
        "auth_methods": [
            {"type": "password", "storage": "vault3"}
        ],
        "recovery": [],
        "notes": ""
    }
    record.update(overrides)
    return record


def create_archived_record(record_id: str = None, **overrides) -> dict:
    """Create a valid archived record for testing."""
    if record_id is None:
        record_id = generate_id("test", set())
    record = create_valid_record(record_id)
    record["status"] = "archived"
    record["criticality"] = "trivial"
    record["archive"] = {"date": "2024-03-01", "reason": "test"}
    # Remove password label for archived
    for m in record["auth_methods"]:
        if m["type"] == "password" and "label" in m:
            del m["label"]
    record.update(overrides)
    return record


class TestValidateRecord(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.catalog_dir = Path(self.temp_dir) / "catalog"
        self.catalog_dir.mkdir()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def write_record(self, record: dict, is_archived: bool = False):
        """Write a record to the catalog directory."""
        from catalogtool.records import assemble_record_for_write, dump_yaml
        filename = f"{record['id']}.archived.yaml" if is_archived else f"{record['id']}.yaml"
        content = dump_yaml(assemble_record_for_write(record))
        write_file_atomic(self.catalog_dir, filename, content)

    def test_E01_file_unreadable(self):
        """E01: File unreadable (not UTF-8, not YAML, duplicate keys, root not mapping)."""
        # This is tested via validate_catalog which catches load errors
        # Create a file with invalid UTF-8 that matches the record pattern
        filepath = self.catalog_dir / "test-a1b2.yaml"
        with open(filepath, "wb") as f:
            f.write(b"\xff\xfe")  # Invalid UTF-8
        
        messages, _ = validate_catalog(self.catalog_dir)
        e01_messages = [m for m in messages if m.code == "E01"]
        self.assertEqual(len(e01_messages), 1)
        self.assertIn("unreadable", e01_messages[0].message)

    def test_E02_schema_version(self):
        """E02: schema_version missing or not equal to 1."""
        # Missing
        record = create_valid_record()
        del record["schema_version"]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e02 = [m for m in messages if m.code == "E02"]
        self.assertEqual(len(e02), 1)
        self.assertIn("is missing", e02[0].message)
        
        # Wrong value
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record()
        record["schema_version"] = 2
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e02 = [m for m in messages if m.code == "E02"]
        self.assertEqual(len(e02), 1)
        self.assertIn("must be equal to 1", e02[0].message)

    def test_E03_required_field_missing_or_wrong_type(self):
        """E03: Required field missing or wrong type."""
        # Missing title
        record = create_valid_record()
        del record["title"]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e03 = [m for m in messages if m.code == "E03" and m.field == "title"]
        self.assertEqual(len(e03), 1)
        
        # Wrong type for auth_methods (not a list)
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record()
        record["auth_methods"] = "not a list"
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e03 = [m for m in messages if m.code == "E03" and "auth_methods" in m.field]
        self.assertEqual(len(e03), 1)
        self.assertIn("must be a list", e03[0].message)

    def test_E04_id_format_or_filename_mismatch(self):
        """E04: id does not match format or does not match file name."""
        # Invalid format - write file with valid name but invalid ID inside
        import shutil
        from catalogtool.records import assemble_record_for_write, dump_yaml
        record = create_valid_record(record_id="test-a1b2")
        record["id"] = "INVALID-ID"
        content = dump_yaml(assemble_record_for_write(record))
        write_file_atomic(self.catalog_dir, "test-a1b2.yaml", content)
        messages, _ = validate_catalog(self.catalog_dir)
        e04 = [m for m in messages if m.code == "E04"]
        self.assertTrue(len(e04) >= 1)
        
        # Filename mismatch
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record(record_id="test-a1b2")
        # Write with different filename
        content = dump_yaml(assemble_record_for_write(record))
        write_file_atomic(self.catalog_dir, "other-c3d4.yaml", content)
        messages, _ = validate_catalog(self.catalog_dir)
        e04 = [m for m in messages if m.code == "E04" and "does not match the file name" in m.message]
        self.assertEqual(len(e04), 1)

    def test_E05_duplicate_ids(self):
        """E05: Two files with the same id."""
        record = create_valid_record(record_id="test-a1b2")
        self.write_record(record)
        # Write another file with same ID (archived)
        record2 = create_archived_record(record_id="test-a1b2")
        self.write_record(record2, is_archived=True)
        messages, _ = validate_catalog(self.catalog_dir)
        e05 = [m for m in messages if m.code == "E05"]
        self.assertEqual(len(e05), 1)
        self.assertIn("duplicate ID", e05[0].message)

    def test_E06_status_invalid_or_mismatch(self):
        """E06: status invalid or does not match file name suffix."""
        # Invalid status
        record = create_valid_record()
        record["status"] = "invalid"
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e06 = [m for m in messages if m.code == "E06"]
        self.assertTrue(len(e06) >= 1)
        
        # Status mismatch (active file, archived status)
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record()
        record["status"] = "archived"
        self.write_record(record)  # writes as .yaml (active)
        messages, _ = validate_catalog(self.catalog_dir)
        e06 = [m for m in messages if m.code == "E06" and "does not match the file suffix" in m.message]
        self.assertEqual(len(e06), 1)

    def test_E07_criticality_invalid(self):
        """E07: criticality invalid."""
        record = create_valid_record()
        record["criticality"] = "invalid"
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e07 = [m for m in messages if m.code == "E07"]
        self.assertEqual(len(e07), 1)
        self.assertIn("invalid criticality", e07[0].message)

    def test_E08_date_format(self):
        """E08: Date not in ISO format."""
        # created
        record = create_valid_record()
        record["created"] = "01-03-2024"
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e08 = [m for m in messages if m.code == "E08" and "created" in m.field]
        self.assertEqual(len(e08), 1)
        
        # rotated in auth_methods
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record()
        record["auth_methods"][0]["rotated"] = "01-03-2024"
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e08 = [m for m in messages if m.code == "E08" and "rotated" in m.field]
        self.assertEqual(len(e08), 1)
        
        # archive.date
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_archived_record()
        record["archive"]["date"] = "01-03-2024"
        self.write_record(record, is_archived=True)
        messages, _ = validate_catalog(self.catalog_dir)
        e08 = [m for m in messages if m.code == "E08" and "archive.date" in m.field]
        self.assertEqual(len(e08), 1)

    def test_E09_unknown_method_type(self):
        """E09: Unknown method type."""
        record = create_valid_record()
        record["auth_methods"] = [{"type": "unknown_type", "storage": "vault3"}]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e09 = [m for m in messages if m.code == "E09"]
        self.assertEqual(len(e09), 1)
        self.assertIn("unknown method type", e09[0].message)

    def test_E10_required_binding_missing(self):
        """E10: Required binding for the type is missing."""
        # password without storage
        record = create_valid_record()
        record["auth_methods"] = [{"type": "password"}]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e10 = [m for m in messages if m.code == "E10" and "storage" in m.message]
        self.assertEqual(len(e10), 1)
        
        # sso without via
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record()
        record["auth_methods"] = [{"type": "sso"}]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e10 = [m for m in messages if m.code == "E10" and "via" in m.message]
        self.assertEqual(len(e10), 1)
        
        # passkey without storage or label
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record()
        record["auth_methods"] = [{"type": "passkey"}]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e10 = [m for m in messages if m.code == "E10" and "storage or label" in m.message]
        self.assertEqual(len(e10), 1)
        
        # totp without storage
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record()
        record["auth_methods"] = [{"type": "totp"}]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e10 = [m for m in messages if m.code == "E10" and "storage" in m.message]
        self.assertEqual(len(e10), 1)
        
        # sms without label
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record()
        record["auth_methods"] = [{"type": "sms"}]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e10 = [m for m in messages if m.code == "E10" and "label" in m.message]
        self.assertEqual(len(e10), 1)
        
        # code_delivery without via
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record()
        record["auth_methods"] = [{"type": "code_delivery"}]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e10 = [m for m in messages if m.code == "E10" and "via" in m.message]
        self.assertEqual(len(e10), 1)
        
        # hardware_key without label
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record()
        record["auth_methods"] = [{"type": "hardware_key"}]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e10 = [m for m in messages if m.code == "E10" and "label" in m.message]
        self.assertEqual(len(e10), 1)
        
        # other without note
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record()
        record["auth_methods"] = [{"type": "other"}]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e10 = [m for m in messages if m.code == "E10" and "note" in m.message]
        self.assertEqual(len(e10), 1)
        
        # recovery: account_recovery without via
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record()
        record["recovery"] = [{"type": "account_recovery"}]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e10 = [m for m in messages if m.code == "E10" and "via" in m.message]
        self.assertEqual(len(e10), 1)
        
        # recovery: recovery_codes without storage
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record()
        record["recovery"] = [{"type": "recovery_codes"}]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e10 = [m for m in messages if m.code == "E10" and "storage" in m.message]
        self.assertEqual(len(e10), 1)
        
        # recovery: other without note
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record()
        record["recovery"] = [{"type": "other"}]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e10 = [m for m in messages if m.code == "E10" and "note" in m.message]
        self.assertEqual(len(e10), 1)
        
        # recovery: sms without label
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record()
        record["recovery"] = [{"type": "sms"}]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e10 = [m for m in messages if m.code == "E10" and "label" in m.field]
        self.assertEqual(len(e10), 1)
        
        # recovery: sms with label is valid
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record()
        record["recovery"] = [{"type": "sms", "label": "phone-main"}]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e10 = [m for m in messages if m.code == "E10"]
        self.assertEqual(len(e10), 0)

    def test_E14_storage_on_hardware_key(self):
        """E14: storage is forbidden for hardware_key."""
        record = create_valid_record()
        record["auth_methods"] = [{"type": "hardware_key", "label": "yubikey-main", "storage": "vault1"}]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e14 = [m for m in messages if m.code == "E14" and "storage" in m.field]
        self.assertEqual(len(e14), 1)

    def test_E14_factor_role_valid_in_auth_methods(self):
        """factor/role with valid values in auth_methods give no message."""
        record = create_valid_record()
        record["auth_methods"] = [
            {"type": "password", "factor": "first", "role": "main", "storage": "vault3"},
            {"type": "sso", "factor": "first", "role": "alternative", "via": "other-c3d4"},
            {"type": "totp", "factor": "second", "role": "main", "storage": "vault3"},
        ]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e14 = [m for m in messages if m.code == "E14"]
        self.assertEqual(len(e14), 0)

    def test_E11_invalid_values(self):
        """E11: Invalid value: storage, via, label."""
        # Invalid storage
        record = create_valid_record()
        record["auth_methods"] = [{"type": "password", "storage": "vault4"}]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e11 = [m for m in messages if m.code == "E11" and "storage" in m.field]
        self.assertEqual(len(e11), 1)
        
        # Invalid via format
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record()
        record["auth_methods"] = [{"type": "sso", "via": "not-an-id"}]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e11 = [m for m in messages if m.code == "E11" and "via" in m.field]
        self.assertEqual(len(e11), 1)
        
        # Empty label
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record()
        record["auth_methods"] = [{"type": "sms", "label": ""}]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e11 = [m for m in messages if m.code == "E11" and "label" in m.field]
        self.assertEqual(len(e11), 1)

    def test_E12_via_nonexistent_or_self(self):
        """E12: via points to nonexistent record or to the record itself."""
        # Nonexistent
        record = create_valid_record(record_id="test-a1b2")
        record["auth_methods"] = [{"type": "sso", "via": "other-c3d4"}]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e12 = [m for m in messages if m.code == "E12" and "nonexistent record" in m.message]
        self.assertEqual(len(e12), 1)
        
        # Self reference
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record(record_id="test-a1b2")
        record["auth_methods"] = [{"type": "sso", "via": "test-a1b2"}]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e12 = [m for m in messages if m.code == "E12" and "the record itself" in m.message]
        self.assertEqual(len(e12), 1)

    def test_E13_archive_block(self):
        """E13: archive block missing/incomplete for archived, present for active."""
        # Archived without archive block
        record = create_archived_record()
        del record["archive"]
        self.write_record(record, is_archived=True)
        messages, _ = validate_catalog(self.catalog_dir)
        e13 = [m for m in messages if m.code == "E13" and "must have an archive block" in m.message]
        self.assertEqual(len(e13), 1)
        
        # Archived with incomplete archive block (missing date)
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_archived_record()
        record["archive"] = {"reason": "test"}
        self.write_record(record, is_archived=True)
        messages, _ = validate_catalog(self.catalog_dir)
        e13 = [m for m in messages if m.code == "E13" and "date" in m.field]
        self.assertEqual(len(e13), 1)
        
        # Active with archive block
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record()
        record["archive"] = {"date": "2024-03-01", "reason": "test"}
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e13 = [m for m in messages if m.code == "E13" and "must not have an archive block" in m.message]
        self.assertEqual(len(e13), 1)

    def test_E14_wrong_optional_field_types(self):
        """E14: Wrong types of optional fields."""
        # rotation_days not positive int
        record = create_valid_record()
        record["auth_methods"] = [{"type": "password", "storage": "vault3", "rotation_days": 0}]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e14 = [m for m in messages if m.code == "E14" and "rotation_days" in m.field]
        self.assertEqual(len(e14), 1)
        
        # rotation_days on method without storage
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record()
        record["auth_methods"] = [{"type": "sso", "via": "other-c3d4", "rotation_days": 365}]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e14 = [m for m in messages if m.code == "E14" and "rotation_days" in m.field and "storage" in m.message]
        self.assertEqual(len(e14), 1)
        
        # rotated on method without storage
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record()
        record["auth_methods"] = [{"type": "sso", "via": "other-c3d4", "rotated": "2024-03-01"}]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e14 = [m for m in messages if m.code == "E14" and "rotated" in m.field and "storage" in m.message]
        self.assertEqual(len(e14), 1)
        
        # role in recovery
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record()
        record["recovery"] = [{"type": "recovery_codes", "storage": "vault3", "role": "first"}]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e14 = [m for m in messages if m.code == "E14" and "role" in m.field and "auth_methods" in m.message]
        self.assertEqual(len(e14), 1)
        
        # factor in recovery
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record()
        record["recovery"] = [{"type": "recovery_codes", "storage": "vault3", "factor": "first"}]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e14 = [m for m in messages if m.code == "E14" and "factor" in m.field and "auth_methods" in m.message]
        self.assertEqual(len(e14), 1)
        
        # invalid role value
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record()
        record["auth_methods"] = [{"type": "password", "storage": "vault3", "role": "third"}]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e14 = [m for m in messages if m.code == "E14" and "role" in m.field and "invalid role value" in m.message]
        self.assertEqual(len(e14), 1)
        
        # invalid factor value
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record()
        record["auth_methods"] = [{"type": "password", "storage": "vault3", "factor": "third"}]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        e14 = [m for m in messages if m.code == "E14" and "factor" in m.field and "invalid factor value" in m.message]
        self.assertEqual(len(e14), 1)


class TestWarnings(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.catalog_dir = Path(self.temp_dir) / "catalog"
        self.catalog_dir.mkdir()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def write_record(self, record: dict, is_archived: bool = False):
        from catalogtool.records import assemble_record_for_write, dump_yaml
        filename = f"{record['id']}.archived.yaml" if is_archived else f"{record['id']}.yaml"
        content = dump_yaml(assemble_record_for_write(record))
        write_file_atomic(self.catalog_dir, filename, content)

    def write_raw(self, record: dict, is_archived: bool = False):
        """Write the record as-is (without the writer stripping removed fields)."""
        import yaml
        filename = f"{record['id']}.archived.yaml" if is_archived else f"{record['id']}.yaml"
        content = yaml.safe_dump(record, sort_keys=False, allow_unicode=True,
                                 default_flow_style=False)
        write_file_atomic(self.catalog_dir, filename, content)

    def test_W01_unknown_fields(self):
        """W01: Unknown top-level field or unknown field inside method."""
        # Unknown top-level field
        record = create_valid_record()
        record["unknown_field"] = "value"
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        w01 = [m for m in messages if m.code == "W01" and "unknown top-level field" in m.message]
        self.assertEqual(len(w01), 1)
        
        # Unknown field in method
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record()
        record["auth_methods"] = [{"type": "password", "storage": "vault3", "unknown_method_field": "value"}]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        w01 = [m for m in messages if m.code == "W01" and "unknown field in method" in m.message]
        self.assertEqual(len(w01), 1)
        
        # Auth-only field in recovery
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record()
        record["recovery"] = [{"type": "recovery_codes", "storage": "vault3", "role": "main"}]
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        w01 = [m for m in messages if m.code == "W01" and "not allowed in recovery" in m.message]
        self.assertEqual(len(w01), 1)

    def test_W01_description_ext_required(self):
        """C01/C06: the removed fields description, ext, required now give W01 (no error)."""
        # description at top level (written raw: the writer would strip it)
        record = create_valid_record()
        record["description"] = "Salary card and savings account"
        self.write_raw(record)
        messages, _ = validate_catalog(self.catalog_dir)
        w01 = [m for m in messages if m.code == "W01" and m.field == "description"]
        self.assertEqual(len(w01), 1)
        errors = [m for m in messages if m.is_error]
        self.assertEqual(len(errors), 0)
        
        # ext at top level
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record()
        record["ext"] = {"foo": "bar"}
        self.write_raw(record)
        messages, _ = validate_catalog(self.catalog_dir)
        w01 = [m for m in messages if m.code == "W01" and m.field == "ext"]
        self.assertEqual(len(w01), 1)
        errors = [m for m in messages if m.is_error]
        self.assertEqual(len(errors), 0)
        
        # required inside a method
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_valid_record()
        record["auth_methods"] = [{"type": "password", "storage": "vault3", "required": True}]
        self.write_raw(record)
        messages, _ = validate_catalog(self.catalog_dir)
        w01 = [m for m in messages if m.code == "W01" and "required" in m.field]
        self.assertEqual(len(w01), 1)
        errors = [m for m in messages if m.is_error]
        self.assertEqual(len(errors), 0)

    def test_W02_empty_auth_methods(self):
        """W02: Empty auth_methods."""
        record = create_valid_record()
        record["auth_methods"] = []
        self.write_record(record)
        messages, _ = validate_catalog(self.catalog_dir)
        w02 = [m for m in messages if m.code == "W02"]
        self.assertEqual(len(w02), 1)
        self.assertIn("is empty", w02[0].message)

    def test_W03_extra_files(self):
        """W03: Extra file in catalog (not matching pattern, including *.sync-conflict-*)."""
        # Create a valid record
        record = create_valid_record()
        self.write_record(record)
        # Create extra file
        extra_file = self.catalog_dir / "extra.txt"
        extra_file.write_text("test")
        # Create sync-conflict file
        sync_file = self.catalog_dir / "test.sync-conflict-123.yaml"
        sync_file.write_text("test")
        messages, _ = validate_catalog(self.catalog_dir)
        w03 = [m for m in messages if m.code == "W03"]
        self.assertEqual(len(w03), 2)  # extra.txt and sync-conflict

    def test_W04_archived_criticality_not_trivial(self):
        """W04: Archived record: criticality is not trivial."""
        record = create_archived_record()
        record["criticality"] = "critical"
        self.write_record(record, is_archived=True)
        messages, _ = validate_catalog(self.catalog_dir)
        w04 = [m for m in messages if m.code == "W04"]
        self.assertEqual(len(w04), 1)
        self.assertIn("trivial", w04[0].message)

    def test_W05_archived_storage_not_vault3(self):
        """W05: Archived record: some storage is not vault3."""
        record = create_archived_record()
        record["auth_methods"] = [{"type": "password", "storage": "vault1"}]
        self.write_record(record, is_archived=True)
        messages, _ = validate_catalog(self.catalog_dir)
        w05 = [m for m in messages if m.code == "W05"]
        self.assertEqual(len(w05), 1)
        self.assertIn("vault3", w05[0].message)

    def test_W05_ignores_methods_without_storage(self):
        """C08: methods without storage (hardware_key, sms) give no W05."""
        record = create_archived_record()
        record["auth_methods"] = [
            {"type": "hardware_key", "label": "yubikey-main"},
            {"type": "sms", "label": "phone-main"},
        ]
        record["recovery"] = [
            {"type": "sms", "label": "phone-main"},
        ]
        self.write_record(record, is_archived=True)
        messages, _ = validate_catalog(self.catalog_dir)
        w05 = [m for m in messages if m.code == "W05"]
        self.assertEqual(len(w05), 0)

    def test_W06_archived_password_has_label(self):
        """W06: Archived record: password method has a label."""
        record = create_archived_record()
        record["auth_methods"] = [{"type": "password", "storage": "vault3", "label": "pw-a"}]
        self.write_record(record, is_archived=True)
        messages, _ = validate_catalog(self.catalog_dir)
        w06 = [m for m in messages if m.code == "W06"]
        self.assertEqual(len(w06), 1)
        self.assertIn("label", w06[0].message)

    def test_W07_archived_password_rotated(self):
        """W07: Archived record: password has no rotated, or rotated earlier than archive.date."""
        # No rotated
        record = create_archived_record()
        record["auth_methods"] = [{"type": "password", "storage": "vault3"}]
        self.write_record(record, is_archived=True)
        messages, _ = validate_catalog(self.catalog_dir)
        w07 = [m for m in messages if m.code == "W07" and "must have rotated" in m.message]
        self.assertEqual(len(w07), 1)
        
        # rotated earlier than archive.date
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        record = create_archived_record()
        record["archive"]["date"] = "2024-06-01"
        record["auth_methods"] = [{"type": "password", "storage": "vault3", "rotated": "2024-01-01"}]
        self.write_record(record, is_archived=True)
        messages, _ = validate_catalog(self.catalog_dir)
        w07 = [m for m in messages if m.code == "W07" and "must not be earlier than" in m.message]
        self.assertEqual(len(w07), 1)

    def test_W08_archived_referenced_by_active(self):
        """W08: An archived record is referenced via via from active records."""
        # Create archived record
        archived = create_archived_record(record_id="archived-a1b2")
        self.write_record(archived, is_archived=True)
        # Create active record referencing it
        active = create_valid_record(record_id="active-c3d4")
        active["auth_methods"] = [{"type": "sso", "via": "archived-a1b2"}]
        self.write_record(active)
        messages, _ = validate_catalog(self.catalog_dir)
        w08 = [m for m in messages if m.code == "W08"]
        self.assertEqual(len(w08), 1)
        self.assertIn("referenced", w08[0].message)
        
        # References from archived records are allowed (no W08)
        import shutil
        shutil.rmtree(self.catalog_dir)
        self.catalog_dir.mkdir()
        archived = create_archived_record(record_id="archived-a1b2")
        self.write_record(archived, is_archived=True)
        archived2 = create_archived_record(record_id="archived2-c3d4")
        archived2["auth_methods"] = [{"type": "sso", "via": "archived-a1b2"}]
        self.write_record(archived2, is_archived=True)
        messages, _ = validate_catalog(self.catalog_dir)
        w08 = [m for m in messages if m.code == "W08"]
        self.assertEqual(len(w08), 0)


class TestReferenceCatalog(unittest.TestCase):
    """Test a reference catalog with no messages."""
    
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.catalog_dir = Path(self.temp_dir) / "catalog"
        self.catalog_dir.mkdir()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def write_record(self, record: dict, is_archived: bool = False):
        from catalogtool.records import assemble_record_for_write, dump_yaml
        filename = f"{record['id']}.archived.yaml" if is_archived else f"{record['id']}.yaml"
        content = dump_yaml(assemble_record_for_write(record))
        write_file_atomic(self.catalog_dir, filename, content)

    def test_reference_catalog_clean(self):
        """Reference catalog with no errors or warnings."""
        # Active record
        active = create_valid_record(record_id="gmail-m3q9")
        active["title"] = "Gmail"
        active["service"] = "gmail"
        active["criticality"] = "useful"
        active["auth_methods"] = [
            {"type": "password", "storage": "vault2", "label": "pw-a", "rotation_days": 365, "rotated": "2025-06-01"},
            {"type": "totp", "storage": "vault2"},
        ]
        active["recovery"] = [
            {"type": "recovery_codes", "storage": "vault2"}
        ]
        self.write_record(active)
        
        # Another active record referencing the first
        active2 = create_valid_record(record_id="bank-x7k2")
        active2["title"] = "Main bank"
        active2["service"] = "examplebank"
        active2["kind"] = "bank"
        active2["criticality"] = "critical"
        active2["auth_methods"] = [
            {"type": "password", "storage": "vault1", "label": "pw-b", "rotation_days": 365, "rotated": "2025-06-01"},
            {"type": "totp", "storage": "vault1"},
            {"type": "sms", "label": "phone-main"},
            {"type": "code_delivery", "via": "gmail-m3q9"},
        ]
        active2["recovery"] = [
            {"type": "account_recovery", "via": "gmail-m3q9"},
            {"type": "recovery_codes", "storage": "vault1"}
        ]
        self.write_record(active2)
        
        # Archived record (properly neutralized)
        archived = create_archived_record(record_id="forum-a1b2")
        archived["title"] = "Old forum"
        archived["service"] = "forum"
        archived["archive"]["date"] = "2026-11-15"
        archived["archive"]["reason"] = "service does not allow account deletion (previous criticality: trivial)"
        archived["auth_methods"] = [
            {"type": "password", "storage": "vault3", "rotated": "2026-11-15"},
        ]
        self.write_record(archived, is_archived=True)
        
        messages, records = validate_catalog(self.catalog_dir)
        self.assertEqual(len(messages), 0, f"Expected no messages, got: {[str(m) for m in messages]}")
        self.assertEqual(len(records), 3)


class TestValidateCommand(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.catalog_dir = Path(self.temp_dir) / "catalog"
        self.catalog_dir.mkdir()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def write_record(self, record: dict, is_archived: bool = False):
        from catalogtool.records import assemble_record_for_write, dump_yaml
        filename = f"{record['id']}.archived.yaml" if is_archived else f"{record['id']}.yaml"
        content = dump_yaml(assemble_record_for_write(record))
        write_file_atomic(self.catalog_dir, filename, content)

    def test_validate_command_success(self):
        """validate command returns 0 for clean catalog."""
        record = create_valid_record()
        self.write_record(record)
        exit_code = validate_command(self.catalog_dir, strict=False)
        self.assertEqual(exit_code, 0)

    def test_validate_command_error(self):
        """validate command returns 1 for catalog with errors."""
        record = create_valid_record()
        del record["title"]
        self.write_record(record)
        exit_code = validate_command(self.catalog_dir, strict=False)
        self.assertEqual(exit_code, 1)

    def test_validate_command_strict_warning(self):
        """validate --strict returns 1 for warnings."""
        record = create_valid_record()
        record["auth_methods"] = []  # W02
        self.write_record(record)
        exit_code = validate_command(self.catalog_dir, strict=True)
        self.assertEqual(exit_code, 1)
        exit_code = validate_command(self.catalog_dir, strict=False)
        self.assertEqual(exit_code, 0)


if __name__ == "__main__":
    unittest.main()