"""
Tests for model.py: ID generation, date normalization, type tables.
"""
import unittest
import tempfile
import os
from datetime import date, datetime

from catalogtool.model import (
    SCHEMA_VERSION,
    VALID_STATUSES,
    VALID_CRITICALITIES,
    VALID_STORAGE,
    VALID_FACTORS,
    VALID_ROLES,
    ID_ALPHABET,
    ID_SUFFIX_LENGTH,
    ID_PATTERN,
    CRITICALITY_TO_STORAGE,
    AUTH_METHOD_TYPES,
    RECOVERY_METHOD_TYPES,
    ALL_METHOD_TYPES,
    METHOD_FIELDS,
    AUTH_ONLY_FIELDS,
    TOP_LEVEL_FIELDS,
    REQUIRED_TOP_LEVEL,
    TOP_LEVEL_KEY_ORDER,
    METHOD_KEY_ORDER,
    AUTH_TYPE_NUMBERS,
    RECOVERY_TYPE_NUMBERS,
    VAULT_NUMBERS,
    CRITICALITY_NUMBERS,
    FACTOR_NUMBERS,
    ROLE_NUMBERS,
    EDIT_ACTION_NUMBERS,
    normalize_date,
    parse_date_input,
    slugify,
    generate_id_suffix,
    generate_id,
    validate_id_format,
    default_storage_for_criticality,
    default_factor_for_auth_type,
    required_binding_for_type,
    is_valid_method_type,
    method_has_storage,
    validate_storage,
    validate_via_format,
    validate_label,
    validate_rotation_days,
    validate_factor,
    validate_role,
)


class TestConstants(unittest.TestCase):
    def test_schema_version(self):
        self.assertEqual(SCHEMA_VERSION, 1)

    def test_valid_statuses(self):
        self.assertEqual(VALID_STATUSES, {"active", "archived"})

    def test_valid_criticalities(self):
        self.assertEqual(VALID_CRITICALITIES, {"critical", "useful", "trivial"})

    def test_valid_storage(self):
        self.assertEqual(VALID_STORAGE, {"vault1", "vault2", "vault3"})

    def test_valid_factors(self):
        self.assertEqual(VALID_FACTORS, {"first", "second"})
    
    def test_valid_roles(self):
        self.assertEqual(VALID_ROLES, {"main", "alternative"})

    def test_id_alphabet(self):
        # No i, l, o, 0, 1
        forbidden = set("ilo01")
        self.assertEqual(forbidden.intersection(set(ID_ALPHABET)), set())
        self.assertEqual(len(ID_ALPHABET), 31)

    def test_id_suffix_length(self):
        self.assertEqual(ID_SUFFIX_LENGTH, 4)

    def test_id_pattern(self):
        # Valid IDs
        self.assertTrue(ID_PATTERN.match("gmail-k7x2"))
        self.assertTrue(ID_PATTERN.match("my-service-a1b2"))
        self.assertTrue(ID_PATTERN.match("acc-x7k2"))
        # Invalid IDs
        self.assertFalse(ID_PATTERN.match("GMAIL-k7x2"))  # uppercase
        self.assertFalse(ID_PATTERN.match("gmail-k7x"))   # too short suffix
        self.assertFalse(ID_PATTERN.match("gmail-k7x22")) # too long suffix
        self.assertFalse(ID_PATTERN.match("gmail_k7x2"))  # underscore
        self.assertFalse(ID_PATTERN.match("-k7x2"))       # empty slug
        self.assertFalse(ID_PATTERN.match("gmail-"))      # no suffix

    def test_criticality_to_storage(self):
        self.assertEqual(CRITICALITY_TO_STORAGE["critical"], "vault1")
        self.assertEqual(CRITICALITY_TO_STORAGE["useful"], "vault2")
        self.assertEqual(CRITICALITY_TO_STORAGE["trivial"], "vault3")


class TestTypeTables(unittest.TestCase):
    def test_auth_method_types(self):
        self.assertIn("password", AUTH_METHOD_TYPES)
        self.assertIn("sso", AUTH_METHOD_TYPES)
        self.assertIn("passkey", AUTH_METHOD_TYPES)
        self.assertIn("totp", AUTH_METHOD_TYPES)
        self.assertIn("sms", AUTH_METHOD_TYPES)
        self.assertIn("code_delivery", AUTH_METHOD_TYPES)
        self.assertIn("hardware_key", AUTH_METHOD_TYPES)
        self.assertIn("other", AUTH_METHOD_TYPES)

    def test_recovery_method_types(self):
        self.assertIn("account_recovery", RECOVERY_METHOD_TYPES)
        self.assertIn("recovery_codes", RECOVERY_METHOD_TYPES)
        self.assertIn("other", RECOVERY_METHOD_TYPES)

    def test_all_method_types(self):
        self.assertEqual(set(ALL_METHOD_TYPES.keys()),
                         set(AUTH_METHOD_TYPES.keys()) | set(RECOVERY_METHOD_TYPES.keys()))

    def test_method_fields(self):
        expected = {"type", "factor", "role", "storage", "via", "label", "note",
                    "rotation_days", "rotated"}
        self.assertEqual(METHOD_FIELDS, expected)

    def test_auth_only_fields(self):
        self.assertEqual(AUTH_ONLY_FIELDS, {"factor", "role"})

    def test_top_level_fields(self):
        expected = {"schema_version", "id", "title", "service", "kind", "status",
                    "criticality", "created", "auth_methods", "recovery",
                    "archive", "notes"}
        self.assertEqual(TOP_LEVEL_FIELDS, expected)

    def test_required_top_level(self):
        expected = {"schema_version", "id", "title", "service", "status",
                    "criticality", "created", "auth_methods"}
        self.assertEqual(REQUIRED_TOP_LEVEL, expected)


class TestDateNormalization(unittest.TestCase):
    def test_normalize_date_string(self):
        self.assertEqual(normalize_date("2024-03-01"), "2024-03-01")
        self.assertEqual(normalize_date("2025-12-31"), "2025-12-31")

    def test_normalize_date_date_object(self):
        self.assertEqual(normalize_date(date(2024, 3, 1)), "2024-03-01")

    def test_normalize_date_datetime_object(self):
        self.assertEqual(normalize_date(datetime(2024, 3, 1, 0, 0, 0)), "2024-03-01")

    def test_normalize_date_invalid_format(self):
        with self.assertRaises(ValueError):
            normalize_date("01-03-2024")
        with self.assertRaises(ValueError):
            normalize_date("2024/03/01")
        with self.assertRaises(ValueError):
            normalize_date("2024-3-1")
        with self.assertRaises(ValueError):
            normalize_date("not-a-date")

    def test_normalize_date_invalid_date(self):
        with self.assertRaises(ValueError):
            normalize_date("2024-02-30")
        with self.assertRaises(ValueError):
            normalize_date("2024-13-01")

    def test_normalize_date_with_time_component(self):
        with self.assertRaises(ValueError):
            normalize_date(datetime(2024, 3, 1, 12, 30, 0))

    def test_parse_date_input_today(self):
        today = date.today().isoformat()
        self.assertEqual(parse_date_input("today"), today)
        self.assertEqual(parse_date_input("TODAY"), today)
        self.assertEqual(parse_date_input("Today"), today)

    def test_parse_date_input_iso(self):
        self.assertEqual(parse_date_input("2024-03-01"), "2024-03-01")


class TestSlugify(unittest.TestCase):
    def test_slugify_basic(self):
        self.assertEqual(slugify("ExampleBank"), "examplebank")
        self.assertEqual(slugify("My Service"), "my-service")
        self.assertEqual(slugify("Gmail"), "gmail")

    def test_slugify_special_chars(self):
        self.assertEqual(slugify("Service@Name!"), "service-name")
        self.assertEqual(slugify("Service---Name"), "service-name")
        self.assertEqual(slugify("  Service  "), "service")

    def test_slugify_cyrillic(self):
        # Non-ASCII characters are replaced by '-' per SPEC, so becomes empty -> 'acc'
        self.assertEqual(slugify("Сбербанк"), "acc")
        self.assertEqual(slugify("Сбер"), "acc")

    def test_slugify_empty(self):
        self.assertEqual(slugify(""), "acc")
        self.assertEqual(slugify("!!!"), "acc")


class TestIDGeneration(unittest.TestCase):
    def test_generate_id_suffix(self):
        suffix = generate_id_suffix()
        self.assertEqual(len(suffix), 4)
        for ch in suffix:
            self.assertIn(ch, ID_ALPHABET)

    def test_generate_id_basic(self):
        existing = set()
        id1 = generate_id("gmail", existing)
        self.assertTrue(id1.startswith("gmail-"))
        self.assertEqual(len(id1), len("gmail-") + 4)
        self.assertTrue(validate_id_format(id1))

    def test_generate_id_collision_retry(self):
        existing = {"gmail-a1b2", "gmail-c3d4", "gmail-e5f6"}
        # Should generate a different one
        new_id = generate_id("gmail", existing)
        self.assertNotIn(new_id, existing)
        self.assertTrue(validate_id_format(new_id))

    def test_generate_id_empty_slug(self):
        existing = set()
        id1 = generate_id("!!!", existing)
        self.assertTrue(id1.startswith("acc-"))
        self.assertTrue(validate_id_format(id1))

    def test_validate_id_format(self):
        self.assertTrue(validate_id_format("gmail-k7x2"))
        self.assertTrue(validate_id_format("my-service-a1b2"))
        self.assertFalse(validate_id_format("GMAIL-k7x2"))
        self.assertFalse(validate_id_format("gmail-k7x"))


class TestDefaultStorage(unittest.TestCase):
    def test_default_storage_for_criticality(self):
        self.assertEqual(default_storage_for_criticality("critical"), "vault1")
        self.assertEqual(default_storage_for_criticality("useful"), "vault2")
        self.assertEqual(default_storage_for_criticality("trivial"), "vault3")
        self.assertEqual(default_storage_for_criticality("unknown"), "vault3")  # fallback


class TestDefaultFactor(unittest.TestCase):
    def test_default_factor_for_auth_type(self):
        self.assertEqual(default_factor_for_auth_type("password"), "first")
        self.assertEqual(default_factor_for_auth_type("sso"), "first")
        self.assertEqual(default_factor_for_auth_type("passkey"), "first")
        self.assertEqual(default_factor_for_auth_type("totp"), "second")
        self.assertEqual(default_factor_for_auth_type("sms"), "second")
        self.assertEqual(default_factor_for_auth_type("code_delivery"), "second")
        self.assertEqual(default_factor_for_auth_type("hardware_key"), "second")
        self.assertIsNone(default_factor_for_auth_type("other"))
        self.assertIsNone(default_factor_for_auth_type("unknown"))


class TestRequiredBinding(unittest.TestCase):
    def test_required_binding_for_auth_type(self):
        self.assertEqual(required_binding_for_type("password", "auth_methods"), "storage")
        self.assertEqual(required_binding_for_type("sso", "auth_methods"), "via")
        self.assertEqual(required_binding_for_type("passkey", "auth_methods"), "storage_or_label")
        self.assertEqual(required_binding_for_type("totp", "auth_methods"), "storage")
        self.assertEqual(required_binding_for_type("sms", "auth_methods"), "label")
        self.assertEqual(required_binding_for_type("code_delivery", "auth_methods"), "via")
        self.assertEqual(required_binding_for_type("hardware_key", "auth_methods"), "label")
        self.assertEqual(required_binding_for_type("other", "auth_methods"), "note")

    def test_required_binding_for_recovery_type(self):
        self.assertEqual(required_binding_for_type("account_recovery", "recovery"), "via")
        self.assertEqual(required_binding_for_type("sms", "recovery"), "label")
        self.assertEqual(required_binding_for_type("recovery_codes", "recovery"), "storage")
        self.assertEqual(required_binding_for_type("other", "recovery"), "note")

    def test_required_binding_unknown(self):
        self.assertIsNone(required_binding_for_type("unknown", "auth_methods"))
        self.assertIsNone(required_binding_for_type("unknown", "recovery"))


class TestMethodValidation(unittest.TestCase):
    def test_is_valid_method_type(self):
        self.assertTrue(is_valid_method_type("password", "auth_methods"))
        self.assertTrue(is_valid_method_type("account_recovery", "recovery"))
        self.assertFalse(is_valid_method_type("password", "recovery"))
        self.assertFalse(is_valid_method_type("account_recovery", "auth_methods"))
        self.assertFalse(is_valid_method_type("unknown", "auth_methods"))

    def test_method_has_storage(self):
        self.assertTrue(method_has_storage("password", "auth_methods"))
        self.assertTrue(method_has_storage("totp", "auth_methods"))
        self.assertTrue(method_has_storage("recovery_codes", "recovery"))
        self.assertFalse(method_has_storage("sso", "auth_methods"))
        self.assertFalse(method_has_storage("sms", "auth_methods"))
        self.assertFalse(method_has_storage("code_delivery", "auth_methods"))
        self.assertFalse(method_has_storage("other", "auth_methods"))
        self.assertFalse(method_has_storage("other", "recovery"))
        self.assertTrue(method_has_storage("passkey", "auth_methods"))
        self.assertFalse(method_has_storage("hardware_key", "auth_methods"))

    def test_validate_storage(self):
        self.assertTrue(validate_storage("vault1"))
        self.assertTrue(validate_storage("vault2"))
        self.assertTrue(validate_storage("vault3"))
        self.assertFalse(validate_storage("vault4"))
        self.assertFalse(validate_storage("other"))

    def test_validate_via_format(self):
        self.assertTrue(validate_via_format("gmail-k7x2"))
        self.assertTrue(validate_via_format("my-service-a1b2"))
        self.assertFalse(validate_via_format("GMAIL-k7x2"))
        self.assertFalse(validate_via_format("not-an-id"))

    def test_validate_label(self):
        self.assertTrue(validate_label("pw-a"))
        self.assertTrue(validate_label("phone-main"))
        self.assertFalse(validate_label(""))
        self.assertFalse(validate_label("  "))

    def test_validate_rotation_days(self):
        self.assertTrue(validate_rotation_days(365))
        self.assertTrue(validate_rotation_days(1))
        self.assertFalse(validate_rotation_days(0))
        self.assertFalse(validate_rotation_days(-1))
        self.assertFalse(validate_rotation_days("365"))
        self.assertFalse(validate_rotation_days(365.0))

    def test_validate_role(self):
        self.assertTrue(validate_role("main"))
        self.assertTrue(validate_role("alternative"))
        self.assertFalse(validate_role("first"))
        self.assertFalse(validate_role("second"))
        self.assertFalse(validate_role("third"))
        self.assertFalse(validate_role(""))

    def test_validate_factor(self):
        self.assertTrue(validate_factor("first"))
        self.assertTrue(validate_factor("second"))
        self.assertFalse(validate_factor("third"))
        self.assertFalse(validate_factor(""))


class TestEditActionNumbers(unittest.TestCase):
    """The 'Edit actions' numbering table of 2.7 (fixed, never renumbered)."""

    def test_edit_action_numbers(self):
        self.assertEqual(EDIT_ACTION_NUMBERS, [
            "title", "service", "kind", "criticality", "notes",
            "add sign-in method", "replace sign-in method", "remove sign-in method",
            "add recovery method", "replace recovery method", "remove recovery method",
        ])

    def test_edit_action_numbers_has_exactly_eleven_entries(self):
        self.assertEqual(len(EDIT_ACTION_NUMBERS), 11)

    def test_the_edit_action_numbers_are_unique(self):
        self.assertEqual(len(set(EDIT_ACTION_NUMBERS)), 11)

    def test_the_numbering_of_the_method_actions(self):
        self.assertEqual(EDIT_ACTION_NUMBERS[5], "add sign-in method")
        self.assertEqual(EDIT_ACTION_NUMBERS[6], "replace sign-in method")
        self.assertEqual(EDIT_ACTION_NUMBERS[7], "remove sign-in method")
        self.assertEqual(EDIT_ACTION_NUMBERS[8], "add recovery method")
        self.assertEqual(EDIT_ACTION_NUMBERS[9], "replace recovery method")
        self.assertEqual(EDIT_ACTION_NUMBERS[10], "remove recovery method")


if __name__ == "__main__":
    unittest.main()