"""
Tests for dialog.py: input substitution, method loop, re-prompt on invalid input,
defaults, refusal at confirmation, --no-input mode.
"""
import unittest
import tempfile
import shutil
from pathlib import Path

from catalogtool.dialog import (
    parse_method_spec, validate_method_input, prompt_with_validation,
    prompt_choice, confirm, run_signin_method_loop, run_recovery_method_loop,
    build_record_from_dialog, DialogError
)
from catalogtool.model import generate_id
from catalogtool.store import write_file_atomic
from catalogtool.records import assemble_record_for_write, dump_yaml


class TestParseMethodSpec(unittest.TestCase):
    def test_parse_basic(self):
        result = parse_method_spec("password:storage=vault1")
        self.assertEqual(result, {"type": "password", "storage": "vault1"})
    
    def test_parse_multiple_params(self):
        result = parse_method_spec("password:storage=vault1,label=pw-a,rotation_days=365,rotated=2025-06-01")
        self.assertEqual(result["type"], "password")
        self.assertEqual(result["storage"], "vault1")
        self.assertEqual(result["label"], "pw-a")
        self.assertEqual(result["rotation_days"], 365)
        self.assertEqual(result["rotated"], "2025-06-01")
    
    def test_parse_recovery(self):
        result = parse_method_spec("account_recovery:via=gmail-m3q9")
        self.assertEqual(result, {"type": "account_recovery", "via": "gmail-m3q9"})
    
    def test_parse_required_true(self):
        result = parse_method_spec("password:storage=vault1,required=true")
        self.assertEqual(result["required"], True)
    
    def test_parse_required_false(self):
        result = parse_method_spec("password:storage=vault1,required=false")
        self.assertEqual(result["required"], False)
    
    def test_parse_type_only(self):
        # Just type without parameters is now valid
        result = parse_method_spec("password")
        self.assertEqual(result, {"type": "password"})
    
    def test_parse_invalid_param(self):
        with self.assertRaises(ValueError):
            parse_method_spec("password:invalid_param")


class TestValidateMethodInput(unittest.TestCase):
    def setUp(self):
        self.existing_ids = {"gmail-m3q9", "bank-x7k2"}
    
    def test_valid_password(self):
        method = {"type": "password", "storage": "vault1"}
        errors = validate_method_input(method, "auth_methods", self.existing_ids)
        self.assertEqual(errors, [])
    
    def test_password_missing_storage(self):
        method = {"type": "password"}
        errors = validate_method_input(method, "auth_methods", self.existing_ids)
        self.assertIn("обязательно поле storage", errors[0])
    
    def test_sso_missing_via(self):
        method = {"type": "sso"}
        errors = validate_method_input(method, "auth_methods", self.existing_ids)
        self.assertIn("обязательное поле via", errors[0])
    
    def test_sso_invalid_via_format(self):
        method = {"type": "sso", "via": "not-an-id"}
        errors = validate_method_input(method, "auth_methods", self.existing_ids)
        self.assertIn("формате ID", errors[0])
    
    def test_sso_nonexistent_via(self):
        method = {"type": "sso", "via": "nonexistent-a1b2"}
        errors = validate_method_input(method, "auth_methods", self.existing_ids)
        self.assertIn("несуществующую запись", errors[0])
    
    def test_sms_missing_label(self):
        method = {"type": "sms"}
        errors = validate_method_input(method, "auth_methods", self.existing_ids)
        self.assertIn("обязательное поле label", errors[0])
    
    def test_passkey_storage_or_label(self):
        method = {"type": "passkey"}
        errors = validate_method_input(method, "auth_methods", self.existing_ids)
        self.assertIn("storage или label", errors[0])
        
        method = {"type": "passkey", "storage": "vault1"}
        errors = validate_method_input(method, "auth_methods", self.existing_ids)
        self.assertEqual(errors, [])
        
        method = {"type": "passkey", "label": "key-a"}
        errors = validate_method_input(method, "auth_methods", self.existing_ids)
        self.assertEqual(errors, [])
    
    def test_other_missing_note(self):
        method = {"type": "other"}
        errors = validate_method_input(method, "auth_methods", self.existing_ids)
        self.assertIn("обязательное поле note", errors[0])
    
    def test_recovery_account_recovery_via(self):
        method = {"type": "account_recovery", "via": "gmail-m3q9"}
        errors = validate_method_input(method, "recovery", self.existing_ids)
        self.assertEqual(errors, [])
    
    def test_recovery_recovery_codes_storage(self):
        method = {"type": "recovery_codes", "storage": "vault1"}
        errors = validate_method_input(method, "recovery", self.existing_ids)
        self.assertEqual(errors, [])
    
    def test_recovery_other_note(self):
        method = {"type": "other", "note": "backup codes in safe"}
        errors = validate_method_input(method, "recovery", self.existing_ids)
        self.assertEqual(errors, [])
    
    def test_rotation_days_without_storage(self):
        method = {"type": "sso", "via": "gmail-m3q9", "rotation_days": 365}
        errors = validate_method_input(method, "auth_methods", self.existing_ids)
        self.assertIn("только для методов с storage", errors[0])
    
    def test_rotated_without_storage(self):
        method = {"type": "sso", "via": "gmail-m3q9", "rotated": "2024-03-01"}
        errors = validate_method_input(method, "auth_methods", self.existing_ids)
        self.assertIn("только для методов с storage", errors[0])
    
    def test_role_in_recovery(self):
        method = {"type": "recovery_codes", "storage": "vault1", "role": "first"}
        errors = validate_method_input(method, "recovery", self.existing_ids)
        self.assertIn("только в auth_methods", errors[0])
    
    def test_required_in_recovery(self):
        method = {"type": "recovery_codes", "storage": "vault1", "required": True}
        errors = validate_method_input(method, "recovery", self.existing_ids)
        self.assertIn("только в auth_methods", errors[0])


class TestPromptHelpers(unittest.TestCase):
    def test_prompt_with_validation(self):
        inputs = ["", "valid"]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        def validator(v):
            return [] if v else ["не может быть пустым"]
        
        result = prompt_with_validation(input_func, "Test", validator, default="default")
        self.assertEqual(result, "default")
        
        result = prompt_with_validation(input_func, "Test", validator)
        self.assertEqual(result, "valid")
    
    def test_prompt_choice(self):
        inputs = ["5", "2"]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        result = prompt_choice(input_func, "Choose:", ["a", "b", "c"], default="b")
        self.assertEqual(result, "b")
    
    def test_confirm(self):
        inputs = ["", "n", "y"]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        self.assertTrue(confirm(input_func, "Test?", default=True))
        self.assertFalse(confirm(input_func, "Test?", default=False))
        self.assertTrue(confirm(input_func, "Test?", default=False))


class TestSigninMethodLoop(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.catalog_dir = Path(self.temp_dir) / "catalog"
        self.catalog_dir.mkdir()
        self.existing_ids = set()
    
    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)
    
    def test_empty_loop(self):
        inputs = [""]  # Empty input to end loop
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        methods = run_signin_method_loop(input_func, "trivial", self.existing_ids)
        self.assertEqual(methods, [])
    
    def test_add_password_method(self):
        inputs = [
            "password",  # method type
            "vault1",    # storage
            "",          # rotation_days (empty)
            "",          # rotated (empty)
            "",          # role (default first)
            "n",         # required (no)
            "",          # end loop
        ]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        methods = run_signin_method_loop(input_func, "critical", self.existing_ids)
        self.assertEqual(len(methods), 1)
        self.assertEqual(methods[0]["type"], "password")
        self.assertEqual(methods[0]["storage"], "vault1")
        self.assertEqual(methods[0].get("role"), "first")
    
    def test_add_totp_method(self):
        inputs = [
            "totp",
            "vault2",
            "",
            "",
            "",
            "n",
            "",
        ]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        methods = run_signin_method_loop(input_func, "useful", self.existing_ids)
        self.assertEqual(len(methods), 1)
        self.assertEqual(methods[0]["type"], "totp")
        self.assertEqual(methods[0]["storage"], "vault2")
        self.assertEqual(methods[0].get("role"), "second")
    
    def test_add_sso_method(self):
        # First create a record to reference
        existing_ids = {"gmail-m3q9"}
        inputs = [
            "sso",
            "gmail-m3q9",
            "",
            "n",
            "",
        ]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        methods = run_signin_method_loop(input_func, "trivial", existing_ids)
        self.assertEqual(len(methods), 1)
        self.assertEqual(methods[0]["type"], "sso")
        self.assertEqual(methods[0]["via"], "gmail-m3q9")
    
    def test_invalid_then_valid(self):
        inputs = [
            "unknown_type",  # invalid type
            "password",      # valid type
            "vault1",
            "",
            "",
            "",
            "n",
            "",
        ]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        methods = run_signin_method_loop(input_func, "trivial", self.existing_ids)
        self.assertEqual(len(methods), 1)
        self.assertEqual(methods[0]["type"], "password")
    
    def test_predefined_methods(self):
        predefined = [{"type": "password", "storage": "vault1"}]
        inputs = [""]  # End loop immediately
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        methods = run_signin_method_loop(input_func, "trivial", self.existing_ids, predefined)
        self.assertEqual(len(methods), 1)
        self.assertEqual(methods[0]["type"], "password")


class TestRecoveryMethodLoop(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.catalog_dir = Path(self.temp_dir) / "catalog"
        self.catalog_dir.mkdir()
        self.existing_ids = {"gmail-m3q9"}
    
    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)
    
    def test_empty_loop(self):
        inputs = [""]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        methods = run_recovery_method_loop(input_func, "trivial", self.existing_ids)
        self.assertEqual(methods, [])
    
    def test_add_account_recovery(self):
        inputs = [
            "account_recovery",
            "gmail-m3q9",
            "",
        ]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        methods = run_recovery_method_loop(input_func, "trivial", self.existing_ids)
        self.assertEqual(len(methods), 1)
        self.assertEqual(methods[0]["type"], "account_recovery")
        self.assertEqual(methods[0]["via"], "gmail-m3q9")
    
    def test_add_recovery_codes(self):
        inputs = [
            "recovery_codes",
            "vault1",
            "",         # rotation_days
            "",         # rotated
            "",         # end loop
        ]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        methods = run_recovery_method_loop(input_func, "critical", self.existing_ids)
        self.assertEqual(len(methods), 1)
        self.assertEqual(methods[0]["type"], "recovery_codes")
        self.assertEqual(methods[0]["storage"], "vault1")


class TestBuildRecordFromDialog(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.catalog_dir = Path(self.temp_dir) / "catalog"
        self.catalog_dir.mkdir()
    
    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)
    
    def test_minimal_dialog(self):
        # Minimal inputs: service, then empty for all optional, empty for methods, no recovery, confirm
        inputs = [
            "gmail",      # service
            "",           # title (default to service)
            "trivial",    # criticality
            "",           # kind
            "",           # description
            "",           # end auth_methods loop
            "n",          # no recovery
            "y",          # confirm
        ]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        record = build_record_from_dialog(self.catalog_dir, no_input=False, test_inputs=inputs)
        self.assertTrue(record["id"].startswith("gmail-"))
        self.assertEqual(record["service"], "gmail")
        self.assertEqual(record["title"], "gmail")
        self.assertEqual(record["criticality"], "trivial")
        self.assertEqual(record["status"], "active")
        self.assertEqual(record["auth_methods"], [])
        self.assertEqual(record["recovery"], [])
    
    def test_with_method_and_recovery(self):
        inputs = [
            "bank",       # service
            "Main Bank",  # title
            "critical",   # criticality
            "bank",       # kind
            "Salary account",  # description
            "password",   # auth method type
            "vault1",     # storage
            "",           # rotation_days
            "",           # rotated
            "",           # role
            "n",          # required
            "",           # end auth loop
            "y",          # add recovery
            "recovery_codes",  # recovery type
            "vault1",     # storage
            "",           # rotation_days
            "",           # rotated
            "",           # end recovery loop
            "y",          # confirm
        ]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        record = build_record_from_dialog(self.catalog_dir, no_input=False, test_inputs=inputs)
        self.assertEqual(record["service"], "bank")
        self.assertEqual(record["title"], "Main Bank")
        self.assertEqual(record["criticality"], "critical")
        self.assertEqual(record["kind"], "bank")
        self.assertEqual(record["description"], "Salary account")
        self.assertEqual(len(record["auth_methods"]), 1)
        self.assertEqual(record["auth_methods"][0]["type"], "password")
        self.assertEqual(record["auth_methods"][0]["storage"], "vault1")
        self.assertEqual(len(record["recovery"]), 1)
        self.assertEqual(record["recovery"][0]["type"], "recovery_codes")
        self.assertEqual(record["recovery"][0]["storage"], "vault1")
    
    def test_no_input_mode_with_params(self):
        record = build_record_from_dialog(
            self.catalog_dir,
            service="gmail",
            title="Gmail",
            criticality="useful",
            method_specs=["password:storage=vault2"],
            recovery_specs=["recovery_codes:storage=vault2"],
            no_input=True,
        )
        self.assertEqual(record["service"], "gmail")
        self.assertEqual(record["title"], "Gmail")
        self.assertEqual(record["criticality"], "useful")
        self.assertEqual(len(record["auth_methods"]), 1)
        self.assertEqual(record["auth_methods"][0]["type"], "password")
        self.assertEqual(record["auth_methods"][0]["storage"], "vault2")
        self.assertEqual(len(record["recovery"]), 1)
        self.assertEqual(record["recovery"][0]["type"], "recovery_codes")
    
    def test_no_input_mode_missing_required(self):
        with self.assertRaises(DialogError):
            build_record_from_dialog(self.catalog_dir, no_input=True)
    
    def test_refusal_at_confirmation(self):
        inputs = [
            "gmail",
            "", "", "", "",
            "",  # no auth methods
            "n", # no recovery
            "n", # refuse confirmation
        ]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        with self.assertRaises(DialogError) as cm:
            build_record_from_dialog(self.catalog_dir, no_input=False, test_inputs=inputs)
        self.assertIn("отменено", str(cm.exception))
    
    def test_default_storage_from_criticality(self):
        inputs = [
            "test",     # service
            "",         # title
            "critical", # criticality
            "",         # kind
            "",         # description
            "password", # auth method
            "",         # storage (should default to vault1 for critical)
            "",         # rotation_days
            "",         # rotated
            "",         # role
            "n",        # required
            "",         # end loop
            "n",        # no recovery
            "y",        # confirm
        ]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        record = build_record_from_dialog(self.catalog_dir, no_input=False, test_inputs=inputs)
        self.assertEqual(record["auth_methods"][0]["storage"], "vault1")
    
    def test_validation_refusal_on_error(self):
        # Try to create record with invalid method (sso without via)
        inputs = [
            "test",
            "", "", "trivial", "", "",
            "sso",      # auth method type
            "",         # via (empty - invalid)
            "",         # end loop
            "n",        # no recovery
            "y",        # confirm
        ]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        # The loop should re-prompt for via, not fail
        # But if we force invalid input, it should eventually fail or re-prompt
        # This test verifies the validation works
        record = build_record_from_dialog(self.catalog_dir, no_input=False, test_inputs=inputs)
        # The method should not be added because validation fails
        self.assertEqual(len(record["auth_methods"]), 0)


if __name__ == "__main__":
    unittest.main()