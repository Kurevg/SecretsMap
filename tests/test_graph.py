"""
Tests for graph.py: via links, children, shared labels, find filters.
"""
import unittest
import tempfile
import shutil
from pathlib import Path

from catalogtool.graph import build_via_index, find_children, find_shared_labels, filter_records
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
        "notes": "",
        "ext": {}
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


class TestFindSharedLabels(unittest.TestCase):
    def test_find_shared_labels_basic(self):
        records = {
            "a-a1b2": create_valid_record("a-a1b2", auth_methods=[{"type": "password", "storage": "vault3", "label": "pw-a"}]),
            "b-c3d4": create_valid_record("b-c3d4", auth_methods=[{"type": "password", "storage": "vault3", "label": "pw-a"}]),
        }
        shared = find_shared_labels(records, "a-a1b2")
        self.assertEqual(len(shared), 1)
        self.assertEqual(shared[0], ("password", "pw-a", "b-c3d4"))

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
        self.assertEqual(shared[0], ("recovery_codes", "rc-a", "b-c3d4"))

    def test_find_shared_labels_cross_section(self):
        # Labels are compared by (type, label) pair, so different types don't match
        # This test verifies that cross-section labels with same name but different type are NOT shared
        records = {
            "a-a1b2": create_valid_record("a-a1b2", auth_methods=[{"type": "password", "storage": "vault3", "label": "shared-label"}]),
            "b-c3d4": create_valid_record("b-c3d4", recovery=[{"type": "recovery_codes", "storage": "vault3", "label": "shared-label"}]),
        }
        shared = find_shared_labels(records, "a-a1b2")
        self.assertEqual(len(shared), 0)  # Different types, so not shared


class TestFilterRecords(unittest.TestCase):
    def setUp(self):
        self.records = {
            "a-a1b2": create_valid_record("a-a1b2", title="Alpha", service="alpha", kind="email", criticality="critical", status="active",
                auth_methods=[{"type": "password", "storage": "vault1", "label": "pw-a"}],
                description="Alpha description", notes="Alpha notes"),
            "b-c3d4": create_valid_record("b-c3d4", title="Beta", service="beta", kind="bank", criticality="useful", status="active",
                auth_methods=[{"type": "totp", "storage": "vault2"}],
                description="Beta description", notes="Beta notes"),
            "c-e5f6": create_valid_record("c-e5f6", title="Gamma", service="gamma", kind="email", criticality="trivial", status="archived",
                auth_methods=[{"type": "password", "storage": "vault3", "label": "pw-c"}],
                description="Gamma description", notes="Gamma notes"),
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
        
        results = filter_records(self.records, text="description")
        self.assertEqual(len(results), 3)

    def test_filter_by_method_type(self):
        results = filter_records(self.records, method_type="password")
        self.assertEqual(len(results), 2)
        self.assertEqual({r["id"] for r in results}, {"a-a1b2", "c-e5f6"})

    def test_filter_by_label(self):
        results = filter_records(self.records, label="pw-a")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["id"], "a-a1b2")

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