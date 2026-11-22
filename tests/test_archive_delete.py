"""
Tests for archive and delete commands.
"""
import unittest
import tempfile
import shutil
import sys
from pathlib import Path
from io import StringIO
from datetime import date

from catalogtool.commands import archive_command, delete_command
from catalogtool.model import generate_id
from catalogtool.store import write_file_atomic
from catalogtool.records import assemble_record_for_write, dump_yaml
from catalogtool.validate import validate_catalog


class TestArchiveCommand(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.catalog_dir = Path(self.temp_dir) / "catalog"
        self.catalog_dir.mkdir()
    
    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)
    
    def write_record(self, record: dict, is_archived: bool = False):
        content = dump_yaml(assemble_record_for_write(record))
        filename = f"{record['id']}.archived.yaml" if is_archived else f"{record['id']}.yaml"
        write_file_atomic(self.catalog_dir, filename, content)
    
    def capture_output(self, func, *args, **kwargs):
        old_stdout = sys.stdout
        old_stderr = sys.stderr
        sys.stdout = StringIO()
        sys.stderr = StringIO()
        try:
            result = func(*args, **kwargs)
            output = sys.stdout.getvalue()
            error = sys.stderr.getvalue()
            return result, output, error
        finally:
            sys.stdout = old_stdout
            sys.stderr = old_stderr
    
    def create_active_record(self, record_id: str, criticality: str = "critical", **overrides) -> dict:
        record = {
            "schema_version": 1,
            "id": record_id,
            "title": "Test",
            "service": "test",
            "status": "active",
            "criticality": criticality,
            "created": "2024-03-01",
            "auth_methods": [{"type": "password", "storage": "vault1", "label": "pw-a"}],
            "recovery": [{"type": "recovery_codes", "storage": "vault1"}],
            "notes": ""
        }
        record.update(overrides)
        return record
    
    def test_archive_basic(self):
        """Test basic archive with reason and neutralized."""
        record = self.create_active_record("test-a1b2", criticality="critical")
        self.write_record(record)
        
        code, output, error = self.capture_output(
            archive_command, self.catalog_dir, "test-a1b2",
            reason="test reason", neutralized=True, no_input=True
        )
        self.assertEqual(code, 0)
        self.assertIn("Record archived", output)
        
        # Check archived file exists
        archived_file = self.catalog_dir / "test-a1b2.archived.yaml"
        self.assertTrue(archived_file.exists())
        
        # Check active file deleted
        active_file = self.catalog_dir / "test-a1b2.yaml"
        self.assertFalse(active_file.exists())
        
        # Check archived record content
        messages, records = validate_catalog(self.catalog_dir)
        archived_record = records["test-a1b2"]
        self.assertEqual(archived_record["status"], "archived")
        self.assertEqual(archived_record["criticality"], "trivial")
        self.assertIn("test reason", archived_record["archive"]["reason"])
        self.assertIn("(previous criticality: critical)", archived_record["archive"]["reason"])
        
        # Check neutralized: storage -> vault3, password label removed, rotated = today
        for m in archived_record["auth_methods"]:
            self.assertEqual(m["storage"], "vault3")
            if m["type"] == "password":
                self.assertNotIn("label", m)
                self.assertEqual(m["rotated"], date.today().isoformat())
        for m in archived_record["recovery"]:
            self.assertEqual(m["storage"], "vault3")
    
    def test_archive_without_neutralized(self):
        """Test archive without neutralized - should produce W05, W06, W07 (W04 not triggered as criticality is set to trivial)."""
        record = self.create_active_record("test-a1b2", criticality="critical")
        self.write_record(record)
        
        code, output, error = self.capture_output(
            archive_command, self.catalog_dir, "test-a1b2",
            reason="test reason", neutralized=False, no_input=True
        )
        self.assertEqual(code, 0)  # Warnings don't cause exit code 1
        
        messages, records = validate_catalog(self.catalog_dir)
        archived_record = records["test-a1b2"]
        
        # W04 should NOT trigger because archive command sets criticality=trivial
        w04 = [m for m in messages if m.code == "W04" and m.record_id == "test-a1b2"]
        self.assertEqual(len(w04), 0)
        
        # Check W05: storage not vault3
        w05 = [m for m in messages if m.code == "W05" and m.record_id == "test-a1b2"]
        self.assertEqual(len(w05), 2)  # password and recovery_codes
        
        # Check W06: password has label
        w06 = [m for m in messages if m.code == "W06" and m.record_id == "test-a1b2"]
        self.assertEqual(len(w06), 1)
        
        # Check W07: password rotated missing or before archive.date
        w07 = [m for m in messages if m.code == "W07" and m.record_id == "test-a1b2"]
        self.assertEqual(len(w07), 1)

    def test_archive_reason_suffix_exact_text(self):
        """C17: the reason suffix is the literal English text."""
        record = self.create_active_record("test-a1b2", criticality="useful")
        self.write_record(record)
        
        code, output, error = self.capture_output(
            archive_command, self.catalog_dir, "test-a1b2",
            reason="test reason", neutralized=False, no_input=True
        )
        self.assertEqual(code, 0)
        
        messages, records = validate_catalog(self.catalog_dir)
        archived_record = records["test-a1b2"]
        self.assertEqual(archived_record["archive"]["reason"],
                         "test reason (previous criticality: useful)")

    def test_archive_reason_no_suffix_for_trivial(self):
        """C17: no suffix when the previous criticality was trivial."""
        record = self.create_active_record("test-a1b2", criticality="trivial")
        self.write_record(record)
        
        code, output, error = self.capture_output(
            archive_command, self.catalog_dir, "test-a1b2",
            reason="test reason", neutralized=False, no_input=True
        )
        self.assertEqual(code, 0)
        
        messages, records = validate_catalog(self.catalog_dir)
        archived_record = records["test-a1b2"]
        self.assertEqual(archived_record["archive"]["reason"], "test reason")

    def test_archive_neutralized_leaves_methods_without_storage(self):
        """C17: hardware_key and sms (no storage) are left untouched."""
        record = self.create_active_record("test-a1b2", criticality="critical")
        record["auth_methods"] = [
            {"type": "password", "storage": "vault1", "label": "pw-a"},
            {"type": "hardware_key", "label": "yubikey-main"},
            {"type": "sms", "label": "phone-main"},
        ]
        self.write_record(record)
        
        code, output, error = self.capture_output(
            archive_command, self.catalog_dir, "test-a1b2",
            reason="test reason", neutralized=True, no_input=True
        )
        self.assertEqual(code, 0)
        
        messages, records = validate_catalog(self.catalog_dir)
        archived_record = records["test-a1b2"]
        for m in archived_record["auth_methods"]:
            if m["type"] == "hardware_key":
                self.assertNotIn("storage", m)
                self.assertEqual(m["label"], "yubikey-main")
                self.assertNotIn("rotated", m)
            if m["type"] == "sms":
                self.assertNotIn("storage", m)
                self.assertEqual(m["label"], "phone-main")
            if m["type"] == "password":
                self.assertEqual(m["storage"], "vault3")
                self.assertNotIn("label", m)
                self.assertEqual(m["rotated"], date.today().isoformat())
    
    def test_archive_already_archived(self):
        """Test archive refuses already archived record."""
        record = self.create_active_record("test-a1b2", criticality="trivial")
        self.write_record(record, is_archived=True)
        
        code, output, error = self.capture_output(
            archive_command, self.catalog_dir, "test-a1b2",
            reason="test", neutralized=True, no_input=True
        )
        self.assertEqual(code, 1)
        self.assertIn("already archived", error)
    
    def test_archive_not_found(self):
        """Test archive refuses non-existent record."""
        code, output, error = self.capture_output(
            archive_command, self.catalog_dir, "nonexistent",
            reason="test", neutralized=True, no_input=True
        )
        self.assertEqual(code, 1)
        self.assertIn("not found", error)
    
    def test_archive_unreadable(self):
        """Test archive refuses unreadable record."""
        # Create a file with invalid YAML
        active_file = self.catalog_dir / "test-a1b2.yaml"
        active_file.write_text("invalid: yaml: [")
        
        code, output, error = self.capture_output(
            archive_command, self.catalog_dir, "test-a1b2",
            reason="test", neutralized=True, no_input=True
        )
        self.assertEqual(code, 1)
        self.assertIn("unreadable", error)
    
    def test_archive_no_input_requires_reason(self):
        """Test --no-input requires --reason."""
        record = self.create_active_record("test-a1b2")
        self.write_record(record)
        
        code, output, error = self.capture_output(
            archive_command, self.catalog_dir, "test-a1b2",
            neutralized=True, no_input=True
        )
        self.assertEqual(code, 1)
        self.assertIn("is required", error)
    
    def test_archive_atomicity(self):
        """Test atomicity: if interrupted between write and delete, E05 detects duplicate."""
        record = self.create_active_record("test-a1b2")
        self.write_record(record)
        
        # Simulate interruption: write archived file but don't delete active
        archived_file = self.catalog_dir / "test-a1b2.archived.yaml"
        archived_file.write_text("schema_version: 1\nid: test-a1b2\nstatus: archived\ncriticality: trivial\narchive: {date: '2024-03-01', reason: 'test'}\nauth_methods: []\n")
        
        # Now validate should show E05
        messages, _ = validate_catalog(self.catalog_dir)
        e05 = [m for m in messages if m.code == "E05"]
        self.assertEqual(len(e05), 1)


class TestDeleteCommand(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.catalog_dir = Path(self.temp_dir) / "catalog"
        self.catalog_dir.mkdir()
    
    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)
    
    def write_record(self, record: dict, is_archived: bool = False):
        content = dump_yaml(assemble_record_for_write(record))
        filename = f"{record['id']}.archived.yaml" if is_archived else f"{record['id']}.yaml"
        write_file_atomic(self.catalog_dir, filename, content)
    
    def capture_output(self, func, *args, **kwargs):
        old_stdout = sys.stdout
        old_stderr = sys.stderr
        sys.stdout = StringIO()
        sys.stderr = StringIO()
        try:
            result = func(*args, **kwargs)
            output = sys.stdout.getvalue()
            error = sys.stderr.getvalue()
            return result, output, error
        finally:
            sys.stdout = old_stdout
            sys.stderr = old_stderr
    
    def create_active_record(self, record_id: str, **overrides) -> dict:
        record = {
            "schema_version": 1,
            "id": record_id,
            "title": "Test",
            "service": "test",
            "status": "active",
            "criticality": "trivial",
            "created": "2024-03-01",
            "auth_methods": [{"type": "password", "storage": "vault3"}],
            "recovery": [],
            "notes": ""
        }
        record.update(overrides)
        return record
    
    def test_delete_basic(self):
        """Test basic delete with confirmation."""
        record = self.create_active_record("test-a1b2")
        self.write_record(record)
        
        code, output, error = self.capture_output(
            delete_command, self.catalog_dir, "test-a1b2",
            confirm_id="test-a1b2", no_input=True
        )
        self.assertEqual(code, 0)
        self.assertIn("Record deleted", output)
        
        # Check file deleted
        active_file = self.catalog_dir / "test-a1b2.yaml"
        self.assertFalse(active_file.exists())
    
    def test_delete_refused_on_reference_auth_methods(self):
        """Test delete refuses when referenced from auth_methods."""
        # Target record
        target = self.create_active_record("target-a1b2")
        self.write_record(target)
        
        # Referencing record
        ref = self.create_active_record("ref-c3d4")
        ref["auth_methods"] = [{"type": "sso", "via": "target-a1b2"}]
        self.write_record(ref)
        
        code, output, error = self.capture_output(
            delete_command, self.catalog_dir, "target-a1b2",
            confirm_id="target-a1b2", no_input=True
        )
        self.assertEqual(code, 1)
        self.assertIn("referenced", error)
        self.assertIn("ref-c3d4", error)
    
    def test_delete_refused_on_reference_recovery(self):
        """Test delete refuses when referenced from recovery."""
        target = self.create_active_record("target-a1b2")
        self.write_record(target)
        
        ref = self.create_active_record("ref-c3d4")
        ref["recovery"] = [{"type": "account_recovery", "via": "target-a1b2"}]
        self.write_record(ref)
        
        code, output, error = self.capture_output(
            delete_command, self.catalog_dir, "target-a1b2",
            confirm_id="target-a1b2", no_input=True
        )
        self.assertEqual(code, 1)
        self.assertIn("referenced", error)
    
    def test_delete_refused_on_reference_from_archived(self):
        """Test delete refuses when referenced from archived record."""
        target = self.create_active_record("target-a1b2")
        self.write_record(target)
        
        ref = self.create_active_record("ref-c3d4", status="archived")
        ref["status"] = "archived"
        ref["criticality"] = "trivial"
        ref["archive"] = {"date": "2024-03-01", "reason": "test"}
        ref["auth_methods"] = [{"type": "sso", "via": "target-a1b2"}]
        self.write_record(ref, is_archived=True)
        
        code, output, error = self.capture_output(
            delete_command, self.catalog_dir, "target-a1b2",
            confirm_id="target-a1b2", no_input=True
        )
        self.assertEqual(code, 1)
        self.assertIn("referenced", error)
    
    def test_delete_refused_on_unreadable_files(self):
        """Test delete refuses when catalog has unreadable files."""
        record = self.create_active_record("test-a1b2")
        self.write_record(record)
        
        # Create unreadable file
        bad_file = self.catalog_dir / "bad.yaml"
        bad_file.write_text("invalid: yaml: [")
        
        code, output, error = self.capture_output(
            delete_command, self.catalog_dir, "test-a1b2",
            confirm_id="test-a1b2", no_input=True
        )
        self.assertEqual(code, 1)
        self.assertIn("unreadable files", error)
    
    def test_delete_shared_labels_info(self):
        """Test delete shows shared labels info."""
        record1 = self.create_active_record("test-a1b2")
        record1["auth_methods"] = [{"type": "password", "storage": "vault3", "label": "shared-pw"}]
        self.write_record(record1)
        
        record2 = self.create_active_record("other-c3d4")
        record2["auth_methods"] = [{"type": "password", "storage": "vault3", "label": "shared-pw"}]
        self.write_record(record2)
        
        code, output, error = self.capture_output(
            delete_command, self.catalog_dir, "test-a1b2",
            confirm_id="test-a1b2", no_input=True
        )
        self.assertEqual(code, 0)
        self.assertIn("Labels shared with other records", output)
        self.assertIn("shared-pw", output)

    def test_delete_shared_labels_across_sections_and_types(self):
        """C11: shared label between different sections and types is printed with section and type."""
        record1 = self.create_active_record("test-a1b2")
        record1["auth_methods"] = [{"type": "sms", "label": "phone-main"}]
        self.write_record(record1)
        
        record2 = self.create_active_record("other-c3d4")
        record2["auth_methods"] = [{"type": "passkey", "label": "phone-main"}]
        record2["recovery"] = [{"type": "sms", "label": "phone-main"}]
        self.write_record(record2)
        
        code, output, error = self.capture_output(
            delete_command, self.catalog_dir, "test-a1b2",
            confirm_id="test-a1b2", no_input=True
        )
        self.assertEqual(code, 0)
        self.assertIn("Labels shared with other records", output)
        self.assertIn("phone-main", output)
        self.assertIn("other-c3d4", output)
        self.assertIn("auth_methods", output)
        self.assertIn("recovery", output)
        self.assertIn("passkey", output)
        self.assertIn("sms", output)

    def test_delete_references_list_includes_section_and_type(self):
        """C11: reference list output includes ID, status, section, method type."""
        target = self.create_active_record("target-a1b2")
        self.write_record(target)
        
        ref = self.create_active_record("ref-c3d4")
        ref["auth_methods"] = [{"type": "sso", "via": "target-a1b2"}]
        ref["recovery"] = [{"type": "account_recovery", "via": "target-a1b2"}]
        self.write_record(ref)
        
        code, output, error = self.capture_output(
            delete_command, self.catalog_dir, "target-a1b2",
            confirm_id="target-a1b2", no_input=True
        )
        self.assertEqual(code, 1)
        self.assertIn("ref-c3d4", error)
        self.assertIn("auth_methods", error)
        self.assertIn("recovery", error)
        self.assertIn("sso", error)
        self.assertIn("account_recovery", error)
        # The file must remain
        self.assertTrue((self.catalog_dir / "target-a1b2.yaml").exists())
    
    def test_delete_confirmation_required(self):
        """Test delete requires confirmation."""
        record = self.create_active_record("test-a1b2")
        self.write_record(record)
        
        code, output, error = self.capture_output(
            delete_command, self.catalog_dir, "test-a1b2",
            no_input=True  # No --confirm
        )
        self.assertEqual(code, 1)
        self.assertIn("Confirmation is required", error)
    
    def test_delete_wrong_confirm_id(self):
        """Test delete fails with wrong --confirm ID."""
        record = self.create_active_record("test-a1b2")
        self.write_record(record)
        
        code, output, error = self.capture_output(
            delete_command, self.catalog_dir, "test-a1b2",
            confirm_id="wrong-id", no_input=True
        )
        self.assertEqual(code, 1)
        self.assertIn("does not match", error)
    
    def test_delete_archived_record(self):
        """Test delete works on archived records."""
        record = self.create_active_record("test-a1b2", status="archived")
        record["status"] = "archived"
        record["criticality"] = "trivial"
        record["archive"] = {"date": "2024-03-01", "reason": "test"}
        self.write_record(record, is_archived=True)
        
        code, output, error = self.capture_output(
            delete_command, self.catalog_dir, "test-a1b2",
            confirm_id="test-a1b2", no_input=True
        )
        self.assertEqual(code, 0)
        self.assertIn("Record deleted", output)
        
        archived_file = self.catalog_dir / "test-a1b2.archived.yaml"
        self.assertFalse(archived_file.exists())


if __name__ == "__main__":
    unittest.main()