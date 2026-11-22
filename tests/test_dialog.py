"""
Tests for dialog.py: input substitution, numbered menus, method loop, re-prompt
on invalid input, defaults, refusal at confirmation, --no-input mode.
"""
import unittest
import tempfile
import shutil
from pathlib import Path

from catalogtool.dialog import (
    parse_method_spec, validate_method_input, prompt_with_validation,
    prompt_choice, prompt_numbered_menu, confirm, run_signin_method_loop,
    run_recovery_method_loop, apply_factor_role_defaults,
    build_record_from_dialog, DialogError
)
from catalogtool.model import (
    generate_id, AUTH_TYPE_NUMBERS, RECOVERY_TYPE_NUMBERS, VAULT_NUMBERS,
    CRITICALITY_NUMBERS, FACTOR_NUMBERS, ROLE_NUMBERS,
)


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
    
    def test_parse_factor_and_role(self):
        result = parse_method_spec("sso:via=gmail-m3q9,factor=first,role=alternative")
        self.assertEqual(result["factor"], "first")
        self.assertEqual(result["role"], "alternative")
    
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
        self.assertIn("requires the storage field", errors[0])
    
    def test_sso_missing_via(self):
        method = {"type": "sso"}
        errors = validate_method_input(method, "auth_methods", self.existing_ids)
        self.assertIn("requires the via field", errors[0])
    
    def test_sso_invalid_via_format(self):
        method = {"type": "sso", "via": "not-an-id"}
        errors = validate_method_input(method, "auth_methods", self.existing_ids)
        self.assertIn("ID format", errors[0])
    
    def test_sso_nonexistent_via(self):
        method = {"type": "sso", "via": "nonexistent-a1b2"}
        errors = validate_method_input(method, "auth_methods", self.existing_ids)
        self.assertIn("nonexistent record", errors[0])
    
    def test_sms_missing_label(self):
        method = {"type": "sms"}
        errors = validate_method_input(method, "auth_methods", self.existing_ids)
        self.assertIn("requires the label field", errors[0])
    
    def test_hardware_key_missing_label(self):
        method = {"type": "hardware_key"}
        errors = validate_method_input(method, "auth_methods", self.existing_ids)
        self.assertIn("requires the label field", errors[0])
    
    def test_hardware_key_with_storage(self):
        method = {"type": "hardware_key", "label": "yubikey-main", "storage": "vault1"}
        errors = validate_method_input(method, "auth_methods", self.existing_ids)
        self.assertIn("not allowed for hardware_key", errors[0])
    
    def test_passkey_storage_or_label(self):
        method = {"type": "passkey"}
        errors = validate_method_input(method, "auth_methods", self.existing_ids)
        self.assertIn("storage or label", errors[0])
        
        method = {"type": "passkey", "storage": "vault1"}
        errors = validate_method_input(method, "auth_methods", self.existing_ids)
        self.assertEqual(errors, [])
        
        method = {"type": "passkey", "label": "key-a"}
        errors = validate_method_input(method, "auth_methods", self.existing_ids)
        self.assertEqual(errors, [])
    
    def test_other_missing_note(self):
        method = {"type": "other"}
        errors = validate_method_input(method, "auth_methods", self.existing_ids)
        self.assertIn("requires the note field", errors[0])
    
    def test_recovery_account_recovery_via(self):
        method = {"type": "account_recovery", "via": "gmail-m3q9"}
        errors = validate_method_input(method, "recovery", self.existing_ids)
        self.assertEqual(errors, [])
    
    def test_recovery_sms_label(self):
        method = {"type": "sms", "label": "phone-main"}
        errors = validate_method_input(method, "recovery", self.existing_ids)
        self.assertEqual(errors, [])
        
        method = {"type": "sms"}
        errors = validate_method_input(method, "recovery", self.existing_ids)
        self.assertIn("requires the label field", errors[0])
    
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
        self.assertIn("only allowed for methods with storage", errors[0])
    
    def test_rotated_without_storage(self):
        method = {"type": "sso", "via": "gmail-m3q9", "rotated": "2024-03-01"}
        errors = validate_method_input(method, "auth_methods", self.existing_ids)
        self.assertIn("only allowed for methods with storage", errors[0])
    
    def test_role_in_recovery(self):
        method = {"type": "recovery_codes", "storage": "vault1", "role": "main"}
        errors = validate_method_input(method, "recovery", self.existing_ids)
        self.assertIn("only allowed in auth_methods", errors[0])
    
    def test_factor_in_recovery(self):
        method = {"type": "recovery_codes", "storage": "vault1", "factor": "first"}
        errors = validate_method_input(method, "recovery", self.existing_ids)
        self.assertIn("only allowed in auth_methods", errors[0])
    
    def test_invalid_factor(self):
        method = {"type": "password", "storage": "vault1", "factor": "third"}
        errors = validate_method_input(method, "auth_methods", self.existing_ids)
        self.assertIn("Invalid factor value", errors[0])
    
    def test_invalid_role(self):
        method = {"type": "password", "storage": "vault1", "role": "third"}
        errors = validate_method_input(method, "auth_methods", self.existing_ids)
        self.assertIn("Invalid role value", errors[0])


class TestNumberedMenus(unittest.TestCase):
    """C12: numbered menus with fixed numbering tables."""
    
    def make_provider(self, inputs):
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        return input_func
    
    def test_numbering_tables_are_fixed(self):
        self.assertEqual(AUTH_TYPE_NUMBERS,
                         ["password", "sso", "passkey", "totp", "sms",
                          "code_delivery", "hardware_key", "other"])
        self.assertEqual(RECOVERY_TYPE_NUMBERS,
                         ["account_recovery", "sms", "recovery_codes", "other"])
        self.assertEqual(VAULT_NUMBERS, ["vault1", "vault2", "vault3"])
        self.assertEqual(CRITICALITY_NUMBERS, ["critical", "useful", "trivial"])
        self.assertEqual(FACTOR_NUMBERS, ["first", "second"])
        self.assertEqual(ROLE_NUMBERS, ["main", "alternative"])
    
    def test_menu_accepts_valid_digit(self):
        input_func = self.make_provider(["3"])
        result = prompt_numbered_menu(input_func, "Choice:", AUTH_TYPE_NUMBERS)
        self.assertEqual(result, "passkey")
    
    def test_menu_rejects_out_of_range_digit(self):
        input_func = self.make_provider(["9", "1"])
        result = prompt_numbered_menu(input_func, "Choice:", AUTH_TYPE_NUMBERS)
        self.assertEqual(result, "password")
    
    def test_menu_rejects_non_digit_text(self):
        input_func = self.make_provider(["password", "2"])
        result = prompt_numbered_menu(input_func, "Choice:", AUTH_TYPE_NUMBERS)
        self.assertEqual(result, "sso")
    
    def test_menu_default_accepted_by_empty_enter(self):
        input_func = self.make_provider([""])
        result = prompt_numbered_menu(input_func, "Choice:", VAULT_NUMBERS, default="vault2")
        self.assertEqual(result, "vault2")
    
    def test_menu_without_default_rejects_empty_enter(self):
        input_func = self.make_provider(["", "2"])
        result = prompt_numbered_menu(input_func, "Choice:", CRITICALITY_NUMBERS, default=None)
        self.assertEqual(result, "useful")
    
    def test_criticality_menu_numbers(self):
        input_func = self.make_provider(["1"])
        result = prompt_numbered_menu(input_func, "Criticality:", CRITICALITY_NUMBERS)
        self.assertEqual(result, "critical")
    
    def test_factor_menu_numbers(self):
        input_func = self.make_provider(["2"])
        result = prompt_numbered_menu(input_func, "Factor:", FACTOR_NUMBERS)
        self.assertEqual(result, "second")
    
    def test_role_menu_numbers(self):
        input_func = self.make_provider(["2"])
        result = prompt_numbered_menu(input_func, "Role:", ROLE_NUMBERS)
        self.assertEqual(result, "alternative")
    
    def test_vault_menu_numbers(self):
        input_func = self.make_provider(["3"])
        result = prompt_numbered_menu(input_func, "Storage:", VAULT_NUMBERS)
        self.assertEqual(result, "vault3")
    
    def test_recovery_type_menu_numbers(self):
        input_func = self.make_provider(["2"])
        result = prompt_numbered_menu(input_func, "Type:", RECOVERY_TYPE_NUMBERS)
        self.assertEqual(result, "sms")


class TestPromptHelpers(unittest.TestCase):
    def test_prompt_with_validation(self):
        inputs = ["", "valid"]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        def validator(v):
            return [] if v else ["must not be empty"]
        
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


class TestFactorRoleDefaults(unittest.TestCase):
    """C15: defaults for omitted factor/role in command-line order."""
    
    def test_factor_from_type_table(self):
        methods = apply_factor_role_defaults([
            {"type": "password", "storage": "vault1"},
            {"type": "totp", "storage": "vault1"},
        ])
        self.assertEqual(methods[0]["factor"], "first")
        self.assertEqual(methods[1]["factor"], "second")
    
    def test_other_first_is_first(self):
        methods = apply_factor_role_defaults([
            {"type": "other", "note": "x"},
        ])
        self.assertEqual(methods[0]["factor"], "first")
    
    def test_other_later_is_second(self):
        methods = apply_factor_role_defaults([
            {"type": "password", "storage": "vault1"},
            {"type": "other", "note": "x"},
        ])
        self.assertEqual(methods[1]["factor"], "second")
    
    def test_role_alternative_when_same_factor(self):
        methods = apply_factor_role_defaults([
            {"type": "password", "storage": "vault1"},
            {"type": "sso", "via": "gmail-m3q9"},
        ])
        self.assertEqual(methods[0]["role"], "main")
        self.assertEqual(methods[1]["role"], "alternative")
    
    def test_role_main_when_different_factor(self):
        methods = apply_factor_role_defaults([
            {"type": "password", "storage": "vault1"},
            {"type": "totp", "storage": "vault1"},
        ])
        self.assertEqual(methods[0]["role"], "main")
        self.assertEqual(methods[1]["role"], "main")
    
    def test_explicit_values_are_kept(self):
        methods = apply_factor_role_defaults([
            {"type": "password", "storage": "vault1", "factor": "second", "role": "alternative"},
        ])
        self.assertEqual(methods[0]["factor"], "second")
        self.assertEqual(methods[0]["role"], "alternative")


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
            "1",         # type: password
            "",          # factor (default first)
            "",          # role (default main)
            "",          # storage (default vault1 for critical)
            "",          # rotation_days (empty)
            "",          # rotated (empty)
            "",          # end loop
        ]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        methods = run_signin_method_loop(input_func, "critical", self.existing_ids)
        self.assertEqual(len(methods), 1)
        self.assertEqual(methods[0]["type"], "password")
        self.assertEqual(methods[0]["storage"], "vault1")
        self.assertEqual(methods[0]["factor"], "first")
        self.assertEqual(methods[0]["role"], "main")
    
    def test_add_totp_method(self):
        inputs = [
            "4",         # type: totp
            "",          # factor (default second)
            "",          # role (default main)
            "",          # storage (default vault2 for useful)
            "",          # rotation_days
            "",          # rotated
            "",          # end loop
        ]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        methods = run_signin_method_loop(input_func, "useful", self.existing_ids)
        self.assertEqual(len(methods), 1)
        self.assertEqual(methods[0]["type"], "totp")
        self.assertEqual(methods[0]["storage"], "vault2")
        self.assertEqual(methods[0]["factor"], "second")
        self.assertEqual(methods[0]["role"], "main")
    
    def test_add_sso_method(self):
        existing_ids = {"gmail-m3q9"}
        inputs = [
            "2",         # type: sso
            "",          # factor (default first)
            "",          # role (default main - first method)
            "gmail-m3q9",  # via
            "",          # end loop
        ]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        methods = run_signin_method_loop(input_func, "trivial", existing_ids)
        self.assertEqual(len(methods), 1)
        self.assertEqual(methods[0]["type"], "sso")
        self.assertEqual(methods[0]["via"], "gmail-m3q9")
        self.assertEqual(methods[0]["factor"], "first")
        self.assertEqual(methods[0]["role"], "main")
    
    def test_sso_after_password_gets_alternative(self):
        existing_ids = {"gmail-m3q9"}
        inputs = [
            "1",         # type: password
            "",          # factor
            "",          # role
            "",          # storage
            "",          # rotation_days
            "",          # rotated
            "2",         # type: sso
            "",          # factor (default first)
            "",          # role (default alternative - same factor)
            "gmail-m3q9",  # via
            "",          # end loop
        ]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        methods = run_signin_method_loop(input_func, "trivial", existing_ids)
        self.assertEqual(len(methods), 2)
        self.assertEqual(methods[0]["role"], "main")
        self.assertEqual(methods[1]["role"], "alternative")
        self.assertEqual(methods[1]["factor"], "first")
    
    def test_totp_then_sms_sms_gets_alternative(self):
        inputs = [
            "4",         # type: totp
            "",          # factor (second)
            "",          # role (main)
            "",          # storage
            "",          # rotation_days
            "",          # rotated
            "5",         # type: sms
            "",          # factor (second)
            "",          # role (alternative - same factor)
            "phone-main",  # label
            "",          # end loop
        ]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        methods = run_signin_method_loop(input_func, "trivial", self.existing_ids)
        self.assertEqual(len(methods), 2)
        self.assertEqual(methods[0]["factor"], "second")
        self.assertEqual(methods[0]["role"], "main")
        self.assertEqual(methods[1]["factor"], "second")
        self.assertEqual(methods[1]["role"], "alternative")
        self.assertEqual(methods[1]["label"], "phone-main")
    
    def test_invalid_then_valid(self):
        inputs = [
            "unknown_type",  # invalid: not a digit
            "9",             # out of range
            "1",             # valid: password
            "",              # factor
            "",              # role
            "",              # storage
            "",              # rotation_days
            "",              # rotated
            "",              # end loop
        ]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        methods = run_signin_method_loop(input_func, "trivial", self.existing_ids)
        self.assertEqual(len(methods), 1)
        self.assertEqual(methods[0]["type"], "password")
    
    def test_hardware_key_only_label_no_storage_question(self):
        inputs = [
            "7",         # type: hardware_key
            "",          # factor (default second)
            "",          # role (default main)
            "yubikey-main",  # label
            "",          # end loop
        ]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        methods = run_signin_method_loop(input_func, "trivial", self.existing_ids)
        self.assertEqual(len(methods), 1)
        self.assertEqual(methods[0]["type"], "hardware_key")
        self.assertEqual(methods[0]["label"], "yubikey-main")
        self.assertNotIn("storage", methods[0])
        self.assertNotIn("rotated", methods[0])
        self.assertNotIn("rotation_days", methods[0])
    
    def test_passkey_storage_only(self):
        inputs = [
            "3",         # type: passkey
            "",          # factor
            "",          # role
            "1",         # storage: vault1
            "",          # label (skipped)
            "",          # rotation_days
            "",          # rotated
            "",          # end loop
        ]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        methods = run_signin_method_loop(input_func, "trivial", self.existing_ids)
        self.assertEqual(len(methods), 1)
        self.assertEqual(methods[0]["storage"], "vault1")
        self.assertNotIn("label", methods[0])
    
    def test_passkey_label_only(self):
        inputs = [
            "3",         # type: passkey
            "",          # factor
            "",          # role
            "",          # storage (skipped)
            "key-a",     # label
            "",          # end loop
        ]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        methods = run_signin_method_loop(input_func, "trivial", self.existing_ids)
        self.assertEqual(len(methods), 1)
        self.assertEqual(methods[0]["label"], "key-a")
        self.assertNotIn("storage", methods[0])
    
    def test_passkey_both(self):
        inputs = [
            "3",         # type: passkey
            "",          # factor
            "",          # role
            "2",         # storage: vault2
            "key-a",     # label
            "",          # rotation_days
            "",          # rotated
            "",          # end loop
        ]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        methods = run_signin_method_loop(input_func, "trivial", self.existing_ids)
        self.assertEqual(len(methods), 1)
        self.assertEqual(methods[0]["storage"], "vault2")
        self.assertEqual(methods[0]["label"], "key-a")
    
    def test_passkey_neither_reasks(self):
        inputs = [
            "3",         # type: passkey
            "",          # factor
            "",          # role
            "",          # storage (skipped)
            "",          # label (skipped) -> re-ask
            "1",         # storage: vault1
            "key-a",     # label
            "",          # rotation_days
            "",          # rotated
            "",          # end loop
        ]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        methods = run_signin_method_loop(input_func, "trivial", self.existing_ids)
        self.assertEqual(len(methods), 1)
        self.assertEqual(methods[0]["storage"], "vault1")
        self.assertEqual(methods[0]["label"], "key-a")
    
    def test_other_first_gets_first(self):
        inputs = [
            "8",         # type: other
            "",          # factor (default first - no earlier methods)
            "",          # role (default main)
            "some note",  # note
            "",          # end loop
        ]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        methods = run_signin_method_loop(input_func, "trivial", self.existing_ids)
        self.assertEqual(len(methods), 1)
        self.assertEqual(methods[0]["factor"], "first")
        self.assertEqual(methods[0]["role"], "main")
    
    def test_other_later_gets_second(self):
        inputs = [
            "1",         # type: password
            "",          # factor
            "",          # role
            "",          # storage
            "",          # rotation_days
            "",          # rotated
            "8",         # type: other
            "",          # factor (default second - earlier methods exist)
            "",          # role (default main)
            "some note",  # note
            "",          # end loop
        ]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        methods = run_signin_method_loop(input_func, "trivial", self.existing_ids)
        self.assertEqual(len(methods), 2)
        self.assertEqual(methods[1]["factor"], "second")
    
    def test_predefined_methods(self):
        predefined = [{"type": "password", "storage": "vault1"}]
        inputs = [""]  # End loop immediately
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        methods = run_signin_method_loop(input_func, "trivial", self.existing_ids, predefined)
        self.assertEqual(len(methods), 1)
        self.assertEqual(methods[0]["type"], "password")
        self.assertEqual(methods[0]["factor"], "first")
        self.assertEqual(methods[0]["role"], "main")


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
            "1",         # type: account_recovery
            "gmail-m3q9",  # via
            "",          # end loop
        ]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        methods = run_recovery_method_loop(input_func, "trivial", self.existing_ids)
        self.assertEqual(len(methods), 1)
        self.assertEqual(methods[0]["type"], "account_recovery")
        self.assertEqual(methods[0]["via"], "gmail-m3q9")
        # No factor/role questions in recovery
        self.assertNotIn("factor", methods[0])
        self.assertNotIn("role", methods[0])
    
    def test_add_recovery_codes(self):
        inputs = [
            "3",         # type: recovery_codes
            "",          # storage (default vault1 for critical)
            "",          # rotation_days
            "",          # rotated
            "",          # end loop
        ]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        methods = run_recovery_method_loop(input_func, "critical", self.existing_ids)
        self.assertEqual(len(methods), 1)
        self.assertEqual(methods[0]["type"], "recovery_codes")
        self.assertEqual(methods[0]["storage"], "vault1")
    
    def test_add_recovery_sms(self):
        inputs = [
            "2",         # type: sms
            "phone-main",  # label
            "",          # end loop
        ]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        methods = run_recovery_method_loop(input_func, "trivial", self.existing_ids)
        self.assertEqual(len(methods), 1)
        self.assertEqual(methods[0]["type"], "sms")
        self.assertEqual(methods[0]["label"], "phone-main")
        self.assertNotIn("factor", methods[0])
        self.assertNotIn("role", methods[0])


class TestBuildRecordFromDialog(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.catalog_dir = Path(self.temp_dir) / "catalog"
        self.catalog_dir.mkdir()
    
    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)
    
    def test_minimal_dialog(self):
        # Minimal inputs: service, title, criticality, kind, then empty for methods,
        # no recovery, confirm
        inputs = [
            "gmail",      # service
            "",           # title (default to service)
            "3",          # criticality: trivial
            "",           # kind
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
        # No removed fields
        self.assertNotIn("description", record)
        self.assertNotIn("ext", record)
    
    def test_with_method_and_recovery(self):
        inputs = [
            "bank",       # service
            "Main Bank",  # title
            "1",          # criticality: critical
            "bank",       # kind
            "1",          # auth type: password
            "",           # factor (default first)
            "",           # role (default main)
            "",           # storage (default vault1)
            "",           # rotation_days
            "",           # rotated
            "",           # end auth loop
            "y",          # add recovery
            "3",          # recovery type: recovery_codes
            "",           # storage (default vault1)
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
        self.assertEqual(len(record["auth_methods"]), 1)
        self.assertEqual(record["auth_methods"][0]["type"], "password")
        self.assertEqual(record["auth_methods"][0]["storage"], "vault1")
        self.assertEqual(record["auth_methods"][0]["factor"], "first")
        self.assertEqual(record["auth_methods"][0]["role"], "main")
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
        self.assertEqual(record["auth_methods"][0]["factor"], "first")
        self.assertEqual(record["auth_methods"][0]["role"], "main")
        self.assertEqual(len(record["recovery"]), 1)
        self.assertEqual(record["recovery"][0]["type"], "recovery_codes")
    
    def test_no_input_mode_missing_required(self):
        with self.assertRaises(DialogError):
            build_record_from_dialog(self.catalog_dir, no_input=True)
    
    def test_refusal_at_confirmation(self):
        inputs = [
            "gmail",
            "", "3", "",
            "",  # no auth methods
            "n", # no recovery
            "n", # refuse confirmation
        ]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        with self.assertRaises(DialogError) as cm:
            build_record_from_dialog(self.catalog_dir, no_input=False, test_inputs=inputs)
        self.assertIn("cancelled", str(cm.exception))
    
    def test_default_storage_from_criticality(self):
        inputs = [
            "test",     # service
            "",         # title
            "1",        # criticality: critical
            "",         # kind
            "1",        # auth type: password
            "",         # factor
            "",         # role
            "",         # storage (should default to vault1 for critical)
            "",         # rotation_days
            "",         # rotated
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
        """An invalid via is re-asked; the method is added only with a valid existing ID."""
        # Create an existing record so that a valid via is available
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
        
        inputs = [
            "test",
            "", "3", "",
            "2",                  # auth method type: sso
            "",                   # factor (default first)
            "",                   # role (default main)
            "not-an-id",          # via: invalid format -> re-asked
            "nonexistent-a1b2",   # via: valid format but missing -> re-asked
            "gmail-m3q9",         # via: valid -> accepted
            "",                   # end loop
            "n",                  # no recovery
            "y",                  # confirm
        ]
        provider = iter(inputs)
        def input_func(prompt):
            return next(provider)
        
        record = build_record_from_dialog(self.catalog_dir, no_input=False, test_inputs=inputs)
        self.assertEqual(len(record["auth_methods"]), 1)
        self.assertEqual(record["auth_methods"][0]["via"], "gmail-m3q9")
        self.assertEqual(record["auth_methods"][0]["factor"], "first")
        self.assertEqual(record["auth_methods"][0]["role"], "main")


if __name__ == "__main__":
    unittest.main()
