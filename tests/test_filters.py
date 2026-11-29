# SPDX-License-Identifier: GPL-3.0-only
"""
Tests for filters.py: the shared filter layer (SPEC 4.6).
"""
import argparse
import unittest

from catalogtool.filters import (
    add_filter_arguments,
    record_matches,
    method_matches,
    select_records,
    select_methods,
    select_records_with_methods,
    match_value,
)


def create_record(record_id: str, **overrides) -> dict:
    record = {
        "id": record_id,
        "title": "Test Record",
        "service": "testservice",
        "status": "active",
        "criticality": "trivial",
        "kind": "",
        "notes": "",
        "auth_methods": [],
        "recovery": [],
    }
    record.update(overrides)
    return record


class TestAddFilterArguments(unittest.TestCase):
    """The function that adds the filter arguments to an argparse parser."""

    def make_parser(self):
        return add_filter_arguments(argparse.ArgumentParser())

    def test_the_filter_options_are_added(self):
        parser = self.make_parser()
        options = {action.dest for action in parser._actions}
        for dest in ("status", "criticality", "method", "label", "via",
                     "storage", "kind", "service", "text"):
            with self.subTest(dest=dest):
                self.assertIn(dest, options)

    def test_the_parser_accepts_the_filter_options(self):
        parser = self.make_parser()
        args = parser.parse_args(["--status", "active", "--criticality", "critical",
                                  "--method", "password", "--label", "pw-a",
                                  "--via", "a-a1b2", "--storage", "vault1",
                                  "--kind", "bank", "--service", "gmail",
                                  "--text", "alpha"])
        self.assertEqual(args.status, "active")
        self.assertEqual(args.criticality, "critical")
        self.assertEqual(args.method, "password")
        self.assertEqual(args.label, "pw-a")
        self.assertEqual(args.via, "a-a1b2")
        self.assertEqual(args.storage, "vault1")
        self.assertEqual(args.kind, "bank")
        self.assertEqual(args.service, "gmail")
        self.assertEqual(args.text, "alpha")

    def test_the_parser_returns_the_parser(self):
        parser = argparse.ArgumentParser()
        self.assertIs(add_filter_arguments(parser), parser)

    def test_the_choices_of_the_options(self):
        parser = self.make_parser()
        args = parser.parse_args(["--status", "archived", "--criticality", "trivial",
                                  "--storage", "vault3"])
        self.assertEqual(args.status, "archived")
        self.assertEqual(args.criticality, "trivial")
        self.assertEqual(args.storage, "vault3")
        with self.assertRaises(SystemExit):
            parser.parse_args(["--status", "wrong"])

    def test_the_options_are_the_options_of_the_command_find(self):
        """The shared options are exactly the options of the command `find`."""
        from catalogtool.cli import create_parser
        root = create_parser()
        find_parser = None
        for action in root._actions:
            choices = getattr(action, "choices", None)
            if isinstance(choices, dict) and "find" in choices:
                find_parser = choices["find"]
        self.assertIsNotNone(find_parser, "the command find was not found")
        find_options = {action.dest: action for action in find_parser._actions}
        shared_options = {action.dest: action for action in self.make_parser()._actions}
        self.assertEqual(set(shared_options), set(find_options))
        for dest, action in shared_options.items():
            with self.subTest(dest=dest):
                self.assertEqual(action.option_strings,
                                 find_options[dest].option_strings)
                self.assertEqual(action.choices, find_options[dest].choices)


class TestRecordLevelFilters(unittest.TestCase):
    """Each record-level filter: --status, --criticality, --kind, --service, --text."""

    def setUp(self):
        self.records = {
            "a-a1b2": create_record("a-a1b2", title="Alpha", service="alpha",
                                    kind="email", criticality="critical",
                                    status="active", notes="Alpha notes"),
            "b-c3d4": create_record("b-c3d4", title="Beta", service="beta",
                                    kind="bank", criticality="useful",
                                    status="active", notes="Beta notes"),
            "c-e5f6": create_record("c-e5f6", title="Gamma", service="gamma",
                                    kind="email", criticality="trivial",
                                    status="archived", notes="Gamma notes"),
        }

    def ids(self, records):
        return [r["id"] for r in records]

    def test_filter_by_status(self):
        selected = select_records(self.records, status="active")
        self.assertEqual(self.ids(selected), ["a-a1b2", "b-c3d4"])
        selected = select_records(self.records, status="archived")
        self.assertEqual(self.ids(selected), ["c-e5f6"])

    def test_filter_by_criticality(self):
        selected = select_records(self.records, criticality="critical")
        self.assertEqual(self.ids(selected), ["a-a1b2"])
        selected = select_records(self.records, criticality="trivial")
        self.assertEqual(self.ids(selected), ["c-e5f6"])

    def test_filter_by_kind(self):
        selected = select_records(self.records, kind="email")
        self.assertEqual(self.ids(selected), ["a-a1b2", "c-e5f6"])
        selected = select_records(self.records, kind="bank")
        self.assertEqual(self.ids(selected), ["b-c3d4"])

    def test_filter_by_service(self):
        selected = select_records(self.records, service="beta")
        self.assertEqual(self.ids(selected), ["b-c3d4"])

    def test_filter_by_text(self):
        selected = select_records(self.records, text="alpha")
        self.assertEqual(self.ids(selected), ["a-a1b2"])

    def test_the_text_filter_is_case_insensitive(self):
        selected = select_records(self.records, text="ALPHA")
        self.assertEqual(self.ids(selected), ["a-a1b2"])

    def test_the_text_filter_searches_the_id(self):
        selected = select_records(self.records, text="b-c3d4")
        self.assertEqual(self.ids(selected), ["b-c3d4"])

    def test_the_text_filter_searches_the_title_the_service_the_kind_and_the_notes(self):
        for text, expected in (("Alpha", "a-a1b2"),
                               ("beta", "b-c3d4"),
                               ("email", "a-a1b2"),
                               ("Gamma notes", "c-e5f6")):
            with self.subTest(text=text):
                selected = select_records(self.records, text=text)
                self.assertIn(expected, self.ids(selected))

    def test_the_record_level_filters_combine_with_and(self):
        selected = select_records(self.records, status="active",
                                  criticality="critical")
        self.assertEqual(self.ids(selected), ["a-a1b2"])
        selected = select_records(self.records, status="active",
                                  criticality="trivial")
        self.assertEqual(self.ids(selected), [])
        selected = select_records(self.records, kind="email", status="active")
        self.assertEqual(self.ids(selected), ["a-a1b2"])

    def test_without_filters_every_record_is_selected(self):
        selected = select_records(self.records)
        self.assertEqual(self.ids(selected), ["a-a1b2", "b-c3d4", "c-e5f6"])

    def test_the_selected_records_carry_the_columns_of_the_output(self):
        selected = select_records(self.records, status="active")
        self.assertEqual(set(selected[0].keys()),
                         {"id", "status", "criticality", "title"})

    def test_record_matches(self):
        record = self.records["a-a1b2"]
        self.assertTrue(record_matches(record, "a-a1b2"))
        self.assertTrue(record_matches(record, "a-a1b2", status="active"))
        self.assertFalse(record_matches(record, "a-a1b2", status="archived"))
        self.assertFalse(record_matches(record, "a-a1b2", criticality="trivial"))
        self.assertFalse(record_matches(record, "a-a1b2", kind="bank"))
        self.assertFalse(record_matches(record, "a-a1b2", service="beta"))
        self.assertFalse(record_matches(record, "a-a1b2", text="nothing here"))


class TestMethodLevelFilters(unittest.TestCase):
    """Each method-level filter: --method, --label, --via, --storage."""

    def setUp(self):
        self.records = {
            "a-a1b2": create_record("a-a1b2", auth_methods=[
                {"type": "password", "storage": "vault1", "label": "pw-a"},
            ]),
            "b-c3d4": create_record("b-c3d4", auth_methods=[
                {"type": "totp", "storage": "vault2"},
            ], recovery=[
                {"type": "sms", "label": "phone-main"},
                {"type": "account_recovery", "via": "a-a1b2"},
            ]),
        }

    def methods(self, **kwargs):
        return list(select_methods(self.records, **kwargs))

    def test_filter_by_method_type(self):
        selected = self.methods(method_type="password")
        self.assertEqual(len(selected), 1)
        record, section, index, method = selected[0]
        self.assertEqual(record["id"], "a-a1b2")
        self.assertEqual(section, "auth_methods")
        self.assertEqual(index, 0)
        self.assertEqual(method["type"], "password")

    def test_filter_by_label(self):
        selected = self.methods(label="phone-main")
        self.assertEqual(len(selected), 1)
        record, section, index, method = selected[0]
        self.assertEqual(record["id"], "b-c3d4")
        self.assertEqual(section, "recovery")

    def test_filter_by_via(self):
        selected = self.methods(via="a-a1b2")
        self.assertEqual(len(selected), 1)
        record, section, index, method = selected[0]
        self.assertEqual(record["id"], "b-c3d4")
        self.assertEqual(section, "recovery")

    def test_filter_by_storage(self):
        selected = self.methods(storage="vault2")
        self.assertEqual(len(selected), 1)
        record, section, index, method = selected[0]
        self.assertEqual(record["id"], "b-c3d4")
        self.assertEqual(section, "auth_methods")

    def test_the_method_filters_search_both_sections(self):
        records = {
            "a-a1b2": create_record("a-a1b2", auth_methods=[
                {"type": "sms", "label": "phone-main"},
            ], recovery=[
                {"type": "sms", "label": "phone-main"},
            ]),
        }
        selected = list(select_methods(records, label="phone-main"))
        self.assertEqual(len(selected), 2)
        self.assertEqual([entry[1] for entry in selected],
                         ["auth_methods", "recovery"])

    def test_method_matches(self):
        method = {"type": "password", "storage": "vault1", "label": "pw-a"}
        self.assertTrue(method_matches(method))
        self.assertTrue(method_matches(method, method_type="password"))
        self.assertFalse(method_matches(method, method_type="totp"))
        self.assertFalse(method_matches(method, label="pw-b"))
        self.assertFalse(method_matches(method, storage="vault2"))
        self.assertFalse(method_matches(method, via="a-a1b2"))


class TestFiltersCombinedWithAnd(unittest.TestCase):
    """The record-level and the method-level filters combine with AND."""

    def setUp(self):
        self.records = {
            "a-a1b2": create_record("a-a1b2", title="Alpha", status="active",
                                    criticality="critical", kind="email",
                                    service="alpha",
                                    auth_methods=[
                                        {"type": "password", "storage": "vault1",
                                         "label": "pw-a"},
                                    ]),
            "b-c3d4": create_record("b-c3d4", title="Beta", status="active",
                                    criticality="trivial", kind="bank",
                                    service="beta",
                                    auth_methods=[
                                        {"type": "totp", "storage": "vault2"},
                                    ]),
            "c-e5f6": create_record("c-e5f6", title="Gamma", status="archived",
                                    criticality="critical", kind="email",
                                    service="gamma",
                                    auth_methods=[
                                        {"type": "password", "storage": "vault1",
                                         "label": "pw-c"},
                                    ]),
        }

    def test_a_record_level_filter_and_a_method_level_filter(self):
        selected = list(select_methods(self.records, method_type="password",
                                       status="active"))
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0][0]["id"], "a-a1b2")

    def test_the_record_level_filters_narrow_the_methods(self):
        selected = list(select_methods(self.records, method_type="password",
                                       criticality="critical", status="archived"))
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0][0]["id"], "c-e5f6")

    def test_no_method_matches_the_filters(self):
        selected = list(select_methods(self.records, method_type="password",
                                       status="archived", criticality="trivial"))
        self.assertEqual(selected, [])

    def test_several_method_level_filters_must_match_one_method(self):
        """All the method-level filters must be satisfied by the SAME method."""
        records = {
            "a-a1b2": create_record("a-a1b2", auth_methods=[
                {"type": "password", "storage": "vault1"},
                {"type": "sms", "label": "pw-a"},
            ]),
        }
        # The label and the storage are on different methods -> no match
        selected = list(select_methods(records, label="pw-a", storage="vault1"))
        self.assertEqual(selected, [])
        # Both on the same method -> a match
        records["b-c3d4"] = create_record("b-c3d4", auth_methods=[
            {"type": "password", "storage": "vault1", "label": "pw-a"},
        ])
        selected = list(select_methods(records, label="pw-a", storage="vault1"))
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0][0]["id"], "b-c3d4")


class TestSelectionHelpers(unittest.TestCase):
    """The two selection helpers: the methods and the records."""

    def setUp(self):
        self.records = {
            "a-a1b2": create_record("a-a1b2", title="Alpha", status="active",
                                    auth_methods=[
                                        {"type": "password", "storage": "vault1",
                                         "label": "pw-a"},
                                        {"type": "totp", "storage": "vault2"},
                                    ]),
            "b-c3d4": create_record("b-c3d4", title="Beta", status="archived",
                                    auth_methods=[
                                        {"type": "sms", "label": "phone-main"},
                                    ], recovery=[
                                        {"type": "password", "storage": "vault1"},
                                    ]),
        }

    def test_select_methods_yields_the_record_the_section_the_index_and_the_method(self):
        selected = list(select_methods(self.records, method_type="password"))
        self.assertEqual(len(selected), 2)
        for record, section, index, method in selected:
            self.assertIsInstance(record, dict)
            self.assertIn(section, ("auth_methods", "recovery"))
            self.assertIsInstance(index, int)
            self.assertIsInstance(method, dict)

    def test_select_methods_is_a_generator(self):
        """The helper yields the methods, so it returns an iterator."""
        selected = select_methods(self.records, storage="vault1")
        self.assertTrue(hasattr(selected, "__next__"))

    def test_select_methods_is_sorted_by_id_then_section_then_position(self):
        selected = list(select_methods(self.records, storage="vault1"))
        self.assertEqual([(entry[0]["id"], entry[1], entry[2]) for entry in selected],
                         [("a-a1b2", "auth_methods", 0),
                          ("b-c3d4", "recovery", 0)])

    def test_select_methods_applies_the_record_level_filters(self):
        selected = list(select_methods(self.records, storage="vault1",
                                       status="active"))
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0][0]["id"], "a-a1b2")

    def test_select_records_with_methods_selects_the_records(self):
        selected = select_records_with_methods(self.records, storage="vault1")
        self.assertEqual([r["id"] for r in selected], ["a-a1b2", "b-c3d4"])

    def test_select_records_with_methods_needs_one_method_matching_all(self):
        records = {
            "a-a1b2": create_record("a-a1b2", auth_methods=[
                {"type": "password", "storage": "vault1"},
                {"type": "sms", "label": "pw-a"},
            ]),
        }
        selected = select_records_with_methods(records, label="pw-a",
                                               storage="vault1")
        self.assertEqual(selected, [])

    def test_select_records_with_methods_applies_the_record_level_filters(self):
        selected = select_records_with_methods(self.records, storage="vault1",
                                               status="active")
        self.assertEqual([r["id"] for r in selected], ["a-a1b2"])

    def test_select_records_with_methods_without_method_filters(self):
        """Without method-level filters every record has a matching method."""
        selected = select_records_with_methods(self.records)
        self.assertEqual([r["id"] for r in selected], ["a-a1b2", "b-c3d4"])


class TestMatchValue(unittest.TestCase):
    """The value appended to the output of `find`."""

    def test_the_matched_value(self):
        method = {"type": "password", "storage": "vault1", "label": "pw-a",
                  "via": "b-c3d4"}
        self.assertEqual(match_value(method, label="pw-a"), "pw-a")
        self.assertEqual(match_value(method, via="b-c3d4"), "b-c3d4")
        self.assertEqual(match_value(method, storage="vault1"), "vault1")
        self.assertEqual(match_value(method, method_type="password"), "password")
        self.assertEqual(match_value(method), "")


if __name__ == "__main__":
    unittest.main()
