"""
Tests for new command: dialog via input substitution, --no-input mode, refusal on E errors.
"""
import unittest
import tempfile
import shutil
import sys
from pathlib import Path
from io import StringIO

from catalogtool.commands import new_command
from catalogtool.model import generate_id
from catalogtool.store import write_file_atomic
from catalogtool.records import assemble_record_for_write, dump_yaml
from catalogtool.validate import validate_catalog


class TestNewCommand(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.catalog_dir = Path(self.temp_dir) / "catalog"
        self.catalog_dir.mkdir()
    
    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)
    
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
    
    def test_new_command_no_input_minimal(self):
        """Test --no-input with the required params."""
        code, output, error = self.capture_output(
            new_command, self.catalog_dir,
            service="gmail",
            title="Gmail",
            criticality="trivial",
            no_input=True
        )
        self.assertEqual(code, 0)
        self.assertIn("Record created:", output)
        self.assertIn("gmail-", output)
    
    def test_new_command_no_input_with_method(self):
        """Test --no-input with --method."""
        code, output, error = self.capture_output(
            new_command, self.catalog_dir,
            service="bank",
            title="Main Bank",
            criticality="critical",
            method=["password:storage=vault1,label=pw-a,rotation_days=365,rotated=2025-06-01",
                    "totp:storage=vault1",
                    "sms:label=phone-main"],
            recovery=["recovery_codes:storage=vault1"],
            no_input=True
        )
        self.assertEqual(code, 0)
        self.assertIn("Record created:", output)
        
        # Verify record was created correctly
        messages, records = validate_catalog(self.catalog_dir)
        self.assertEqual(len(records), 1)
        record = list(records.values())[0]
        self.assertEqual(record["service"], "bank")
        self.assertEqual(record["title"], "Main Bank")
        self.assertEqual(record["criticality"], "critical")
        self.assertEqual(len(record["auth_methods"]), 3)
        self.assertEqual(len(record["recovery"]), 1)
    
    def test_new_command_no_input_missing_service(self):
        """Test --no-input without required service."""
        code, output, error = self.capture_output(
            new_command, self.catalog_dir,
            no_input=True
        )
        self.assertEqual(code, 1)
        self.assertIn("Refused", error)
    
    def test_new_command_no_input_writes_factor_and_role(self):
        """C13/C15: factor and role are always written explicitly."""
        code, output, error = self.capture_output(
            new_command, self.catalog_dir,
            service="bank",
            title="Main Bank",
            criticality="critical",
            method=["password:storage=vault1", "totp:storage=vault1", "sms:label=phone-main"],
            no_input=True
        )
        self.assertEqual(code, 0)
        
        messages, records = validate_catalog(self.catalog_dir)
        record = list(records.values())[0]
        methods = record["auth_methods"]
        self.assertEqual(len(methods), 3)
        for m in methods:
            self.assertIn("factor", m)
            self.assertIn("role", m)
        # Defaults: password -> first/main, totp -> second/main, sms -> second/alternative
        self.assertEqual(methods[0]["factor"], "first")
        self.assertEqual(methods[0]["role"], "main")
        self.assertEqual(methods[1]["factor"], "second")
        self.assertEqual(methods[1]["role"], "main")
        self.assertEqual(methods[2]["factor"], "second")
        self.assertEqual(methods[2]["role"], "alternative")
    
    def test_new_command_no_input_explicit_factor_and_role(self):
        """C15: explicit factor/role in --method are used as given."""
        # Create a referenced record so that the sso via is valid
        from catalogtool.records import assemble_record_for_write, dump_yaml
        from catalogtool.store import write_file_atomic
        existing = {
            "schema_version": 1,
            "id": "gmail-m3q9",
            "title": "Gmail",
            "service": "gmail",
            "status": "active",
            "criticality": "trivial",
            "created": "2024-03-01",
            "auth_methods": [{"type": "password", "storage": "vault3"}],
            "recovery": [],
            "notes": "",
        }
        write_file_atomic(self.catalog_dir, "gmail-m3q9.yaml",
                          dump_yaml(assemble_record_for_write(existing)))
        
        code, output, error = self.capture_output(
            new_command, self.catalog_dir,
            service="bank",
            title="Main Bank",
            criticality="critical",
            method=["password:storage=vault1,factor=second,role=alternative",
                    "sso:via=gmail-m3q9"],
            no_input=True
        )
        self.assertEqual(code, 0)
        
        messages, records = validate_catalog(self.catalog_dir)
        # Find the new record (not gmail-m3q9)
        new_records = [r for rid, r in records.items() if rid != "gmail-m3q9"]
        self.assertEqual(len(new_records), 1)
        methods = new_records[0]["auth_methods"]
        self.assertEqual(methods[0]["factor"], "second")
        self.assertEqual(methods[0]["role"], "alternative")
        # The sso has no explicit factor/role -> defaults (first / main)
        self.assertEqual(methods[1]["factor"], "first")
        self.assertEqual(methods[1]["role"], "main")
    
    def test_new_command_no_input_other_factor_rule(self):
        """C15: for 'other': first if it is the first method, otherwise second."""
        code, output, error = self.capture_output(
            new_command, self.catalog_dir,
            service="bank",
            title="Main Bank",
            criticality="critical",
            method=["password:storage=vault1", "other:note=custom"],
            no_input=True
        )
        self.assertEqual(code, 0)
        
        messages, records = validate_catalog(self.catalog_dir)
        record = list(records.values())[0]
        methods = record["auth_methods"]
        self.assertEqual(methods[1]["factor"], "second")
        # role: the password is first/first, the other is second -> main
        self.assertEqual(methods[1]["role"], "main")
    
    def test_new_command_no_input_other_first_method(self):
        """C15: 'other' as the first method gets factor first."""
        code, output, error = self.capture_output(
            new_command, self.catalog_dir,
            service="bank",
            title="Main Bank",
            criticality="critical",
            method=["other:note=custom"],
            no_input=True
        )
        self.assertEqual(code, 0)
        
        messages, records = validate_catalog(self.catalog_dir)
        record = list(records.values())[0]
        self.assertEqual(record["auth_methods"][0]["factor"], "first")
        self.assertEqual(record["auth_methods"][0]["role"], "main")
    
    def test_new_command_no_input_invalid_factor(self):
        """C15: an invalid factor value is an error."""
        code, output, error = self.capture_output(
            new_command, self.catalog_dir,
            service="bank",
            title="Main Bank",
            criticality="critical",
            method=["password:storage=vault1,factor=third"],
            no_input=True
        )
        self.assertEqual(code, 1)
        self.assertIn("Refused", error)
        self.assertEqual(len(list(self.catalog_dir.glob("*.yaml"))), 0)
    
    def test_new_command_no_input_invalid_role(self):
        """C15: an invalid role value is an error."""
        code, output, error = self.capture_output(
            new_command, self.catalog_dir,
            service="bank",
            title="Main Bank",
            criticality="critical",
            method=["password:storage=vault1,role=third"],
            no_input=True
        )
        self.assertEqual(code, 1)
        self.assertIn("Refused", error)
        self.assertEqual(len(list(self.catalog_dir.glob("*.yaml"))), 0)
    
    def test_new_command_recovery_rejects_factor(self):
        """C15: --recovery does not accept factor/role."""
        code, output, error = self.capture_output(
            new_command, self.catalog_dir,
            service="bank",
            title="Main Bank",
            criticality="critical",
            recovery=["recovery_codes:storage=vault1,factor=first"],
            no_input=True
        )
        self.assertEqual(code, 1)
        self.assertIn("Refused", error)
        self.assertEqual(len(list(self.catalog_dir.glob("*.yaml"))), 0)
    
    def test_new_command_recovery_rejects_role(self):
        """C15: --recovery does not accept factor/role."""
        code, output, error = self.capture_output(
            new_command, self.catalog_dir,
            service="bank",
            title="Main Bank",
            criticality="critical",
            recovery=["recovery_codes:storage=vault1,role=main"],
            no_input=True
        )
        self.assertEqual(code, 1)
        self.assertIn("Refused", error)
        self.assertEqual(len(list(self.catalog_dir.glob("*.yaml"))), 0)
    
    def test_new_command_no_input_missing_title_and_criticality(self):
        """C15: missing --service/--title/--criticality gives exit 1."""
        for kwargs in (
            {"service": None},
            {"service": "bank", "title": None},
            {"service": "bank", "title": "B", "criticality": None},
        ):
            code, output, error = self.capture_output(
                new_command, self.catalog_dir,
                no_input=True, **kwargs
            )
            self.assertEqual(code, 1)
            self.assertIn("Refused", error)
    
    def test_new_command_no_description_parameter(self):
        """C15/C16: --description is not accepted any more."""
        import argparse
        import catalog
        parser = catalog.create_parser()
        with self.assertRaises(SystemExit) as cm:
            parser.parse_args(["--catalog", str(self.catalog_dir), "--no-input",
                                "new", "--service", "bank", "--description", "x"])
        self.assertEqual(cm.exception.code, 2)
    
    def test_new_command_delete_keeps_confirm_option(self):
        """C11/C16: delete keeps --confirm ID."""
        import catalog
        parser = catalog.create_parser()
        args = parser.parse_args(["--catalog", str(self.catalog_dir), "--no-input",
                                  "delete", "test-a1b2", "--confirm", "test-a1b2"])
        self.assertEqual(args.command, "delete")
        self.assertEqual(args.confirm, "test-a1b2")
    
    def test_new_command_dialog_minimal(self):
        """Test interactive dialog with minimal inputs."""
        inputs = [
            "gmail",      # service
            "",           # title
            "3",          # criticality: trivial
            "",           # kind
            "",           # end auth methods
            "n",          # no recovery
            "y",          # confirm
        ]
        def input_func(prompt):
            return inputs.pop(0)
        
        # We need to monkey-patch the input function
        import catalogtool.dialog as dialog_module
        old_input = dialog_module.create_input_provider
        dialog_module.create_input_provider = lambda no_input, test_inputs=None: input_func
        
        try:
            code, output, error = self.capture_output(
                new_command, self.catalog_dir,
                no_input=False
            )
        finally:
            dialog_module.create_input_provider = old_input
        
        self.assertEqual(code, 0)
        self.assertIn("Record created:", output)
    
    def test_new_command_refusal_on_e_error(self):
        """Test that new command refuses on E errors in the new record."""
        # Create a record with invalid method (sso without via)
        code, output, error = self.capture_output(
            new_command, self.catalog_dir,
            service="test",
            title="Test",
            criticality="trivial",
            method=["sso"],  # Missing required via
            no_input=True
        )
        self.assertEqual(code, 1)
        self.assertIn("Refused", error)
        self.assertIn("via", error)
        # The file must not be created
        self.assertEqual(len(list(self.catalog_dir.glob("*.yaml"))), 0)
    
    def test_new_command_validation_report_printed(self):
        """Test that validation report is printed after new."""
        code, output, error = self.capture_output(
            new_command, self.catalog_dir,
            service="gmail",
            title="Gmail",
            criticality="trivial",
            no_input=True
        )
        self.assertEqual(code, 0)
        self.assertIn("records", output)
        self.assertIn("errors", output)
        self.assertIn("warnings", output)
    
    def test_new_command_id_generation(self):
        """Test that ID is generated correctly from service."""
        code, output, error = self.capture_output(
            new_command, self.catalog_dir,
            service="My Service",
            title="My Service",
            criticality="trivial",
            no_input=True
        )
        self.assertEqual(code, 0)
        self.assertIn("my-service-", output)
    
    def test_new_command_collision_retry(self):
        """Test ID collision retry."""
        # Create first record
        code, _, _ = self.capture_output(
            new_command, self.catalog_dir,
            service="test",
            title="Test",
            criticality="trivial",
            no_input=True
        )
        self.assertEqual(code, 0)
        
        # Create second record with same service
        code, output, error = self.capture_output(
            new_command, self.catalog_dir,
            service="test",
            title="Test",
            criticality="trivial",
            no_input=True
        )
        self.assertEqual(code, 0)
        
        # Should have two different IDs
        messages, records = validate_catalog(self.catalog_dir)
        self.assertEqual(len(records), 2)
        ids = list(records.keys())
        self.assertNotEqual(ids[0], ids[1])
        self.assertTrue(ids[0].startswith("test-"))
        self.assertTrue(ids[1].startswith("test-"))


if __name__ == "__main__":
    unittest.main()