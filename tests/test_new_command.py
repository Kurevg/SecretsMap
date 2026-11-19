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
        """Test --no-input with minimal required params."""
        code, output, error = self.capture_output(
            new_command, self.catalog_dir,
            service="gmail",
            no_input=True
        )
        self.assertEqual(code, 0)
        self.assertIn("Запись создана:", output)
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
        self.assertIn("Запись создана:", output)
        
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
        self.assertIn("Отказ", error)
    
    def test_new_command_dialog_minimal(self):
        """Test interactive dialog with minimal inputs."""
        inputs = [
            "gmail",      # service
            "",           # title
            "trivial",    # criticality
            "",           # kind
            "",           # description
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
        self.assertIn("Запись создана:", output)
    
    def test_new_command_refusal_on_e_error(self):
        """Test that new command refuses on E errors in the new record."""
        # Create a record with invalid method (sso without via)
        code, output, error = self.capture_output(
            new_command, self.catalog_dir,
            service="test",
            method=["sso"],  # Missing required via
            no_input=True
        )
        self.assertEqual(code, 1)
        self.assertIn("Запись не создана", error)
        self.assertIn("E10", error)
    
    def test_new_command_validation_report_printed(self):
        """Test that validation report is printed after new."""
        code, output, error = self.capture_output(
            new_command, self.catalog_dir,
            service="gmail",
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
            no_input=True
        )
        self.assertEqual(code, 0)
        
        # Create second record with same service
        code, output, error = self.capture_output(
            new_command, self.catalog_dir,
            service="test",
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