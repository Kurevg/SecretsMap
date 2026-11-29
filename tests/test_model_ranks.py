# SPDX-License-Identifier: GPL-3.0-only
"""
Tests for model.py: rank tables, effective values and display marks (SPEC 4.5).
"""
import unittest

from catalogtool.model import (
    CRITICALITY_RANK,
    VAULT_RANK,
    AUTH_METHOD_TYPES,
    required_vault_for_criticality,
    vault_below_required,
    vault_above_required,
    effective_factor,
    effective_role,
    format_effective_value,
)


class TestRankTables(unittest.TestCase):
    """The rank tables of 4.5."""

    def test_criticality_rank(self):
        self.assertEqual(CRITICALITY_RANK, {"trivial": 1, "useful": 2, "critical": 3})

    def test_vault_rank(self):
        self.assertEqual(VAULT_RANK, {"vault3": 1, "vault2": 2, "vault1": 3})

    def test_the_ranks_cover_every_criticality_and_vault(self):
        self.assertEqual(set(CRITICALITY_RANK),
                         {"critical", "useful", "trivial"})
        self.assertEqual(set(VAULT_RANK), {"vault1", "vault2", "vault3"})


class TestRequiredVault(unittest.TestCase):
    """A vault is required for a criticality when the ranks are equal."""

    def test_required_vault_for_each_criticality(self):
        self.assertEqual(required_vault_for_criticality("critical"), "vault1")
        self.assertEqual(required_vault_for_criticality("useful"), "vault2")
        self.assertEqual(required_vault_for_criticality("trivial"), "vault3")

    def test_required_vault_of_an_unknown_criticality(self):
        self.assertIsNone(required_vault_for_criticality("unknown"))

    def test_the_required_vault_agrees_with_the_default_storage(self):
        """The required vault is the default storage of the criticality (2.5)."""
        from catalogtool.model import default_storage_for_criticality
        for criticality in CRITICALITY_RANK:
            self.assertEqual(required_vault_for_criticality(criticality),
                             default_storage_for_criticality(criticality))


class TestVaultBelowAndAbove(unittest.TestCase):
    """All nine pairs of a criticality and a vault."""

    PAIRS = [
        ("critical", "vault1"),
        ("critical", "vault2"),
        ("critical", "vault3"),
        ("useful", "vault1"),
        ("useful", "vault2"),
        ("useful", "vault3"),
        ("trivial", "vault1"),
        ("trivial", "vault2"),
        ("trivial", "vault3"),
    ]

    def test_all_nine_pairs_are_covered(self):
        self.assertEqual(len(self.PAIRS), 9)

    def test_below_equal_and_above_for_every_pair(self):
        for criticality, vault in self.PAIRS:
            required = required_vault_for_criticality(criticality)
            below = vault_below_required(criticality, vault)
            above = vault_above_required(criticality, vault)
            with self.subTest(criticality=criticality, vault=vault):
                if vault == required:
                    self.assertFalse(below)
                    self.assertFalse(above)
                elif VAULT_RANK[vault] < CRITICALITY_RANK[criticality]:
                    self.assertTrue(below)
                    self.assertFalse(above)
                else:
                    self.assertFalse(below)
                    self.assertTrue(above)

    def test_the_vault_of_the_same_rank_is_neither_below_nor_above(self):
        self.assertFalse(vault_below_required("critical", "vault1"))
        self.assertFalse(vault_above_required("critical", "vault1"))
        self.assertFalse(vault_below_required("useful", "vault2"))
        self.assertFalse(vault_above_required("useful", "vault2"))
        self.assertFalse(vault_below_required("trivial", "vault3"))
        self.assertFalse(vault_above_required("trivial", "vault3"))

    def test_below_and_above_are_exclusive(self):
        for criticality, vault in self.PAIRS:
            with self.subTest(criticality=criticality, vault=vault):
                self.assertFalse(vault_below_required(criticality, vault)
                                 and vault_above_required(criticality, vault))

    def test_unknown_values_are_neither_below_nor_above(self):
        self.assertFalse(vault_below_required("unknown", "vault1"))
        self.assertFalse(vault_above_required("unknown", "vault1"))
        self.assertFalse(vault_below_required("critical", "unknown"))
        self.assertFalse(vault_above_required("critical", "unknown"))


class TestEffectiveFactor(unittest.TestCase):
    """effective_factor(method) returns (value, source) (SPEC 4.5)."""

    def test_a_factor_given_in_the_file(self):
        self.assertEqual(effective_factor({"type": "password", "factor": "second"}),
                         ("second", "file"))
        self.assertEqual(effective_factor({"type": "totp", "factor": "first"}),
                         ("first", "file"))

    def test_an_absent_factor_of_every_type_of_the_table(self):
        """Every type of the table of 2.5 has a default factor."""
        for method_type, info in AUTH_METHOD_TYPES.items():
            default = info["default_factor"]
            with self.subTest(method_type=method_type):
                value, source = effective_factor({"type": method_type})
                if default is None:
                    self.assertEqual((value, source), (None, "unknown"))
                else:
                    self.assertEqual((value, source), (default, "default"))

    def test_the_default_factor_of_every_type_with_a_default(self):
        expected = {
            "password": "first",
            "sso": "first",
            "passkey": "first",
            "totp": "second",
            "sms": "second",
            "code_delivery": "second",
            "hardware_key": "second",
        }
        for method_type, default in expected.items():
            with self.subTest(method_type=method_type):
                self.assertEqual(effective_factor({"type": method_type}),
                                 (default, "default"))

    def test_other_without_a_factor(self):
        self.assertEqual(effective_factor({"type": "other"}), (None, "unknown"))

    def test_other_with_a_factor(self):
        self.assertEqual(effective_factor({"type": "other", "factor": "first"}),
                         ("first", "file"))

    def test_an_unknown_type_without_a_factor(self):
        self.assertEqual(effective_factor({"type": "unknown"}), (None, "unknown"))

    def test_a_method_without_a_type(self):
        self.assertEqual(effective_factor({}), (None, "unknown"))


class TestEffectiveRole(unittest.TestCase):
    """effective_role(method) returns (value, source) (SPEC 4.5)."""

    def test_a_role_given_in_the_file(self):
        self.assertEqual(effective_role({"type": "password", "role": "alternative"}),
                         ("alternative", "file"))
        self.assertEqual(effective_role({"type": "password", "role": "main"}),
                         ("main", "file"))

    def test_an_absent_role(self):
        self.assertEqual(effective_role({"type": "password"}), ("main", "default"))

    def test_a_method_without_a_type(self):
        self.assertEqual(effective_role({}), ("main", "default"))


class TestFormatEffectiveValue(unittest.TestCase):
    """The display rule of 4.5: a default value gets a `*`, an unknown `?`."""

    def test_a_value_from_the_file_is_printed_as_it_is(self):
        self.assertEqual(format_effective_value("second", "file"), "second")
        self.assertEqual(format_effective_value("main", "file"), "main")

    def test_a_value_from_a_default_gets_a_star(self):
        self.assertEqual(format_effective_value("second", "default"), "second*")
        self.assertEqual(format_effective_value("first", "default"), "first*")

    def test_an_unknown_value_is_a_question_mark(self):
        self.assertEqual(format_effective_value(None, "unknown"), "?")
        self.assertEqual(format_effective_value(None, "file"), "?")

    def test_the_marks_of_the_effective_values(self):
        value, source = effective_factor({"type": "totp"})
        self.assertEqual(format_effective_value(value, source), "second*")
        value, source = effective_factor({"type": "other"})
        self.assertEqual(format_effective_value(value, source), "?")
        value, source = effective_factor({"type": "password", "factor": "first"})
        self.assertEqual(format_effective_value(value, source), "first")
        value, source = effective_role({"type": "password"})
        self.assertEqual(format_effective_value(value, source), "main*")


if __name__ == "__main__":
    unittest.main()
