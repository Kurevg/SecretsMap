"""
Tests for graph.py: via links, children, shared labels, find filters.
"""
import unittest
import tempfile
import shutil
from pathlib import Path

from catalogtool.graph import build_via_index, build_edges, find_children, find_shared_labels, filter_records
from catalogtool.model import generate_id
from catalogtool.store import write_file_atomic
from catalogtool.records import assemble_record_for_write, dump_yaml


def create_valid_record(record_id: str = None, **overrides) -> dict:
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
        "auth_methods": [{"type": "password", "storage": "vault3"}],
        "recovery": [],
        "notes": ""
    }
    record.update(overrides)
    return record


class TestBuildViaIndex(unittest.TestCase):
    def test_build_via_index_basic(self):
        records = {
            "a-a1b2": create_valid_record("a-a1b2", auth_methods=[{"type": "sso", "via": "b-c3d4"}]),
            "b-c3d4": create_valid_record("b-c3d4"),
        }
        index = build_via_index(records)
        self.assertIn("b-c3d4", index)
        self.assertEqual(len(index["b-c3d4"]), 1)
        self.assertEqual(index["b-c3d4"][0], ("a-a1b2", "auth_methods", "sso"))

    def test_build_via_index_recovery(self):
        records = {
            "a-a1b2": create_valid_record("a-a1b2", recovery=[{"type": "account_recovery", "via": "b-c3d4"}]),
            "b-c3d4": create_valid_record("b-c3d4"),
        }
        index = build_via_index(records)
        self.assertIn("b-c3d4", index)
        self.assertEqual(index["b-c3d4"][0], ("a-a1b2", "recovery", "account_recovery"))

    def test_build_via_index_multiple(self):
        records = {
            "a-a1b2": create_valid_record("a-a1b2", auth_methods=[{"type": "sso", "via": "b-c3d4"}]),
            "c-e5f6": create_valid_record("c-e5f6", auth_methods=[{"type": "code_delivery", "via": "b-c3d4"}]),
            "b-c3d4": create_valid_record("b-c3d4"),
        }
        index = build_via_index(records)
        self.assertEqual(len(index["b-c3d4"]), 2)

    def test_build_via_index_invalid_via(self):
        records = {
            "a-a1b2": create_valid_record("a-a1b2", auth_methods=[{"type": "sso", "via": "not-an-id"}]),
            "b-c3d4": create_valid_record("b-c3d4"),
        }
        index = build_via_index(records)
        self.assertNotIn("not-an-id", index)
        self.assertNotIn("b-c3d4", index)


class TestFindChildren(unittest.TestCase):
    def test_find_children_basic(self):
        records = {
            "a-a1b2": create_valid_record("a-a1b2", title="Record A", auth_methods=[{"type": "sso", "via": "b-c3d4"}]),
            "b-c3d4": create_valid_record("b-c3d4", title="Record B"),
        }
        children = find_children(records, "b-c3d4")
        self.assertEqual(len(children), 1)
        self.assertEqual(children[0]["id"], "a-a1b2")
        self.assertEqual(children[0]["title"], "Record A")
        self.assertEqual(children[0]["section"], "auth_methods")
        self.assertEqual(children[0]["method_type"], "sso")

    def test_find_children_none(self):
        records = {
            "a-a1b2": create_valid_record("a-a1b2"),
            "b-c3d4": create_valid_record("b-c3d4"),
        }
        children = find_children(records, "b-c3d4")
        self.assertEqual(len(children), 0)

    def test_find_children_sorted(self):
        records = {
            "z-a1b2": create_valid_record("z-a1b2", title="Z", auth_methods=[{"type": "sso", "via": "target-a1b2"}]),
            "a-a1b2": create_valid_record("a-a1b2", title="A", auth_methods=[{"type": "sso", "via": "target-a1b2"}]),
            "target-a1b2": create_valid_record("target-a1b2"),
        }
        children = find_children(records, "target-a1b2")
        self.assertEqual(children[0]["id"], "a-a1b2")
        self.assertEqual(children[1]["id"], "z-a1b2")


class TestBuildEdges(unittest.TestCase):
    """The edge list of the via graph (SPEC 4.5)."""

    def test_edges_from_auth_methods(self):
        records = {
            "a-a1b2": create_valid_record("a-a1b2", auth_methods=[
                {"type": "password", "storage": "vault3"},
                {"type": "sso", "via": "b-c3d4"},
            ]),
            "b-c3d4": create_valid_record("b-c3d4"),
        }
        edges = build_edges(records)
        self.assertEqual(edges, [("a-a1b2", "auth_methods", 1, "sso", "b-c3d4")])

    def test_edges_from_recovery(self):
        records = {
            "a-a1b2": create_valid_record("a-a1b2", recovery=[
                {"type": "account_recovery", "via": "b-c3d4"},
            ]),
            "b-c3d4": create_valid_record("b-c3d4"),
        }
        edges = build_edges(records)
        self.assertEqual(edges, [("a-a1b2", "recovery", 0, "account_recovery", "b-c3d4")])

    def test_edges_from_both_sections(self):
        records = {
            "a-a1b2": create_valid_record("a-a1b2",
                auth_methods=[{"type": "sso", "via": "b-c3d4"}],
                recovery=[{"type": "account_recovery", "via": "c-e5f6"}]),
            "b-c3d4": create_valid_record("b-c3d4"),
            "c-e5f6": create_valid_record("c-e5f6"),
        }
        edges = build_edges(records)
        self.assertEqual(edges, [
            ("a-a1b2", "auth_methods", 0, "sso", "b-c3d4"),
            ("a-a1b2", "recovery", 0, "account_recovery", "c-e5f6"),
        ])

    def test_indexes_are_zero_based_within_the_section(self):
        records = {
            "a-a1b2": create_valid_record("a-a1b2", auth_methods=[
                {"type": "password", "storage": "vault1"},
                {"type": "sso", "via": "b-c3d4"},
                {"type": "totp", "storage": "vault2"},
                {"type": "sms", "via": "c-e5f6", "label": "phone-a"},
            ]),
        }
        edges = build_edges(records)
        self.assertEqual([(e[0], e[1], e[2]) for e in edges],
                         [("a-a1b2", "auth_methods", 1), ("a-a1b2", "auth_methods", 3)])

    def test_several_via_in_one_record(self):
        records = {
            "a-a1b2": create_valid_record("a-a1b2", auth_methods=[
                {"type": "sso", "via": "b-c3d4"},
                {"type": "code_delivery", "via": "c-e5f6"},
            ]),
        }
        edges = build_edges(records)
        self.assertEqual(len(edges), 2)
        self.assertEqual({(e[0], e[4]) for e in edges},
                         {("a-a1b2", "b-c3d4"), ("a-a1b2", "c-e5f6")})

    def test_missing_parent_still_gives_an_edge(self):
        records = {
            "a-a1b2": create_valid_record("a-a1b2", auth_methods=[
                {"type": "sso", "via": "zz-not-here"},
            ]),
        }
        edges = build_edges(records)
        self.assertEqual(len(edges), 1)
        self.assertEqual(edges[0][4], "zz-not-here")

    def test_no_via_no_edge(self):
        records = {
            "a-a1b2": create_valid_record("a-a1b2", auth_methods=[
                {"type": "password", "storage": "vault1"},
            ], recovery=[{"type": "recovery_codes", "storage": "vault3"}]),
        }
        self.assertEqual(build_edges(records), [])

    def test_edges_are_deterministic(self):
        records = {
            "z-a1b2": create_valid_record("z-a1b2", auth_methods=[{"type": "sso", "via": "b-c3d4"}]),
            "a-a1b2": create_valid_record("a-a1b2", auth_methods=[{"type": "sso", "via": "b-c3d4"}]),
        }
        first = build_edges(records)
        second = build_edges(dict(reversed(list(records.items()))))
        self.assertEqual(first, second)
        self.assertEqual([e[0] for e in first], ["a-a1b2", "z-a1b2"])

    def test_children_behavior_is_unchanged(self):
        records = {
            "a-a1b2": create_valid_record("a-a1b2", title="Record A",
                auth_methods=[{"type": "sso", "via": "b-c3d4"}]),
            "b-c3d4": create_valid_record("b-c3d4", title="Record B"),
        }
        children = find_children(records, "b-c3d4")
        self.assertEqual(len(children), 1)
        self.assertEqual(children[0]["id"], "a-a1b2")
        self.assertEqual(children[0]["title"], "Record A")
        self.assertEqual(children[0]["section"], "auth_methods")
        self.assertEqual(children[0]["method_type"], "sso")


class TestFindSharedLabels(unittest.TestCase):
    def test_find_shared_labels_basic(self):
        records = {
            "a-a1b2": create_valid_record("a-a1b2", auth_methods=[{"type": "password", "storage": "vault3", "label": "pw-a"}]),
            "b-c3d4": create_valid_record("b-c3d4", auth_methods=[{"type": "password", "storage": "vault3", "label": "pw-a"}]),
        }
        shared = find_shared_labels(records, "a-a1b2")
        self.assertEqual(len(shared), 1)
        self.assertEqual(shared[0], ("pw-a", "b-c3d4", "auth_methods", "password",
                                      "auth_methods", "password"))

    def test_find_shared_labels_none(self):
        records = {
            "a-a1b2": create_valid_record("a-a1b2", auth_methods=[{"type": "password", "storage": "vault3", "label": "pw-a"}]),
            "b-c3d4": create_valid_record("b-c3d4", auth_methods=[{"type": "password", "storage": "vault3", "label": "pw-b"}]),
        }
        shared = find_shared_labels(records, "a-a1b2")
        self.assertEqual(len(shared), 0)

    def test_find_shared_labels_recovery(self):
        records = {
            "a-a1b2": create_valid_record("a-a1b2", recovery=[{"type": "recovery_codes", "storage": "vault3", "label": "rc-a"}]),
            "b-c3d4": create_valid_record("b-c3d4", recovery=[{"type": "recovery_codes", "storage": "vault3", "label": "rc-a"}]),
        }
        shared = find_shared_labels(records, "a-a1b2")
        self.assertEqual(len(shared), 1)
        self.assertEqual(shared[0], ("rc-a", "b-c3d4", "recovery", "recovery_codes",
                                      "recovery", "recovery_codes"))

    def test_find_shared_labels_cross_section(self):
        # Labels are compared by value only, so different types/sections DO match
        records = {
            "a-a1b2": create_valid_record("a-a1b2", auth_methods=[{"type": "password", "storage": "vault3", "label": "shared-label"}]),
            "b-c3d4": create_valid_record("b-c3d4", recovery=[{"type": "recovery_codes", "storage": "vault3", "label": "shared-label"}]),
        }
        shared = find_shared_labels(records, "a-a1b2")
        self.assertEqual(len(shared), 1)
        self.assertEqual(shared[0], ("shared-label", "b-c3d4", "recovery", "recovery_codes",
                                      "auth_methods", "password"))

    def test_find_shared_labels_cross_type(self):
        # Same label value, different method types -> shared
        records = {
            "a-a1b2": create_valid_record("a-a1b2", auth_methods=[{"type": "sms", "label": "phone-main"}]),
            "b-c3d4": create_valid_record("b-c3d4", auth_methods=[{"type": "passkey", "label": "phone-main"}]),
        }
        shared = find_shared_labels(records, "a-a1b2")
        self.assertEqual(len(shared), 1)
        self.assertEqual(shared[0], ("phone-main", "b-c3d4", "auth_methods", "passkey",
                                      "auth_methods", "sms"))

    def test_find_shared_labels_same_record_not_reported(self):
        # A record with the same label in two methods is not reported against itself
        records = {
            "a-a1b2": create_valid_record("a-a1b2", auth_methods=[
                {"type": "sms", "label": "phone-main"},
                {"type": "hardware_key", "label": "phone-main"},
            ]),
            "b-c3d4": create_valid_record("b-c3d4"),
        }
        shared = find_shared_labels(records, "a-a1b2")
        self.assertEqual(len(shared), 0)


class TestFilterRecords(unittest.TestCase):
    def setUp(self):
        self.records = {
            "a-a1b2": create_valid_record("a-a1b2", title="Alpha", service="alpha", kind="email", criticality="critical", status="active",
                auth_methods=[{"type": "password", "storage": "vault1", "label": "pw-a"}],
                notes="Alpha notes"),
            "b-c3d4": create_valid_record("b-c3d4", title="Beta", service="beta", kind="bank", criticality="useful", status="active",
                auth_methods=[{"type": "totp", "storage": "vault2"}],
                notes="Beta notes"),
            "c-e5f6": create_valid_record("c-e5f6", title="Gamma", service="gamma", kind="email", criticality="trivial", status="archived",
                auth_methods=[{"type": "password", "storage": "vault3", "label": "pw-c"}],
                notes="Gamma notes"),
        }

    def test_filter_by_status(self):
        results = filter_records(self.records, status="active")
        self.assertEqual(len(results), 2)
        self.assertEqual({r["id"] for r in results}, {"a-a1b2", "b-c3d4"})

    def test_filter_by_criticality(self):
        results = filter_records(self.records, criticality="critical")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["id"], "a-a1b2")

    def test_filter_by_kind(self):
        results = filter_records(self.records, kind="email")
        self.assertEqual(len(results), 2)
        self.assertEqual({r["id"] for r in results}, {"a-a1b2", "c-e5f6"})

    def test_filter_by_service(self):
        results = filter_records(self.records, service="beta")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["id"], "b-c3d4")

    def test_filter_by_text(self):
        results = filter_records(self.records, text="alpha")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["id"], "a-a1b2")
        
        # description is no longer a searched field
        results = filter_records(self.records, text="description")
        self.assertEqual(len(results), 0)
        
        # notes is a searched field
        results = filter_records(self.records, text="Beta notes")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["id"], "b-c3d4")

    def test_filter_by_method_type(self):
        results = filter_records(self.records, method_type="password")
        self.assertEqual(len(results), 2)
        self.assertEqual({r["id"] for r in results}, {"a-a1b2", "c-e5f6"})
        # per-method output carries section and type
        for r in results:
            self.assertEqual(r["section"], "auth_methods")
            self.assertEqual(r["method_type"], "password")

    def test_filter_method_filters_must_match_same_method(self):
        # label and storage are on different methods -> no match
        records = {
            "a-a1b2": create_valid_record("a-a1b2", auth_methods=[
                {"type": "password", "storage": "vault1"},
                {"type": "sms", "label": "pw-a"},
            ]),
        }
        results = filter_records(records, label="pw-a", storage="vault1")
        self.assertEqual(len(results), 0)
        
        # both on the same method -> match
        records["b-c3d4"] = create_valid_record("b-c3d4", auth_methods=[
            {"type": "password", "storage": "vault1", "label": "pw-a"},
        ])
        results = filter_records(records, label="pw-a", storage="vault1")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["id"], "b-c3d4")

    def test_filter_by_label(self):
        results = filter_records(self.records, label="pw-a")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["id"], "a-a1b2")
        self.assertEqual(results[0]["section"], "auth_methods")

    def test_filter_by_via(self):
        # Add a record with via
        self.records["d-g7h8"] = create_valid_record("d-g7h8", auth_methods=[{"type": "sso", "via": "a-a1b2"}])
        results = filter_records(self.records, via="a-a1b2")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["id"], "d-g7h8")

    def test_filter_by_storage(self):
        results = filter_records(self.records, storage="vault1")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["id"], "a-a1b2")

    def test_filter_label_shared_across_sections(self):
        records = {
            "a-a1b2": create_valid_record("a-a1b2", auth_methods=[
                {"type": "sms", "label": "phone-main"},
            ], recovery=[
                {"type": "sms", "label": "phone-main"},
            ]),
        }
        results = filter_records(records, label="phone-main")
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0]["section"], "auth_methods")
        self.assertEqual(results[1]["section"], "recovery")

    def test_filter_combined_and(self):
        results = filter_records(self.records, status="active", criticality="critical")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["id"], "a-a1b2")

    def test_filter_empty_result(self):
        results = filter_records(self.records, status="active", criticality="trivial")
        self.assertEqual(len(results), 0)

    def test_filter_sorted_by_id(self):
        results = filter_records(self.records)
        ids = [r["id"] for r in results]
        self.assertEqual(ids, sorted(ids))


if __name__ == "__main__":
    unittest.main()