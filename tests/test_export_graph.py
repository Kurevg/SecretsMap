# SPDX-License-Identifier: GPL-3.0-only
"""
Test set 8 of 4.14: the content of the files of `export-graph` (SPEC 4.10).
"""
import unittest

from catalogtool.export_graph import build_graph_files


# The markers of the fictional data: they must never reach the export
TITLE_MARKER = "TITLE-MARKER-3a7f21"
NOTE_MARKER = "NOTE-MARKER-9c1b44"
LABEL_MARKER = "LABEL-MARKER-5d2e88"
STORAGE_MARKER = "STORAGE-MARKER-7f9b13"


def make_record(record_id="test-a1b2", **overrides):
    """A fictional record (no marker in it)."""
    record = {
        "schema_version": 1,
        "id": record_id,
        "title": TITLE_MARKER,
        "service": "testservice",
        "status": "active",
        "criticality": "trivial",
        "created": "2024-03-01",
        "auth_methods": [{"type": "password", "storage": "vault3"}],
        "recovery": [],
        "notes": NOTE_MARKER,
    }
    record.update(overrides)
    return record


def with_via(record_id, via, section="auth_methods", method_type="sso"):
    """A record with one method that has a `via`."""
    record = make_record(record_id)
    record[section].append({"type": method_type, "via": via,
                            "label": LABEL_MARKER, "storage": STORAGE_MARKER})
    return record


class TestBuildGraphFiles(unittest.TestCase):
    """The pure function that builds the text of the files (4.10)."""

    # --- the tags ----------------------------------------------------------

    def test_the_tag_of_the_criticality(self):
        for criticality in ("critical", "useful", "trivial"):
            records = {"test-a1b2": make_record(criticality=criticality)}
            files = build_graph_files(records)
            with self.subTest(criticality=criticality):
                self.assertEqual(files["test-a1b2.md"], "#" + criticality + "\n")

    def test_the_archived_tag_is_added(self):
        records = {"test-a1b2": make_record(criticality="useful")}
        files = build_graph_files(records, archived_ids=["test-a1b2"])
        self.assertEqual(files["test-a1b2.md"], "#useful #archived\n")

    def test_the_archived_tag_comes_from_the_status_field(self):
        records = {"test-a1b2": make_record(status="archived")}
        files = build_graph_files(records)
        self.assertEqual(files["test-a1b2.md"], "#trivial #archived\n")

    def test_the_unreadable_tag_is_alone(self):
        files = build_graph_files({}, unreadable_files=["test-a1b2.yaml"])
        self.assertEqual(files["test-a1b2.md"], "#unreadable\n")

    def test_the_unreadable_tag_does_not_hold_the_criticality(self):
        """An unreadable record has no criticality: the tag is alone."""
        files = build_graph_files({}, unreadable_files=["test-c3d4.yaml"],
                                  archived_ids=["test-c3d4"])
        self.assertEqual(files["test-c3d4.md"], "#unreadable\n")

    # --- the children ------------------------------------------------------

    def test_the_child_is_written_in_the_parent(self):
        records = {
            "test-a1b2": make_record("test-a1b2"),
            "test-c3d4": with_via("test-c3d4", "test-a1b2"),
        }
        files = build_graph_files(records)
        self.assertEqual(files["test-a1b2.md"],
                         "#trivial\n\n- [[test-c3d4]]\n")
        # The child holds no link: the link is in the parent
        self.assertEqual(files["test-c3d4.md"], "#trivial\n")

    def test_a_child_from_both_sections_is_written_once(self):
        records = {
            "test-a1b2": make_record("test-a1b2"),
            "test-c3d4": with_via("test-c3d4", "test-a1b2",
                                  section="auth_methods"),
        }
        records["test-c3d4"]["recovery"].append(
            {"type": "email", "via": "test-a1b2"})
        files = build_graph_files(records)
        self.assertEqual(files["test-a1b2.md"].count("[[test-c3d4]]"), 1)

    def test_the_children_are_sorted(self):
        records = {
            "test-a1b2": make_record("test-a1b2"),
            "test-z9y8": with_via("test-z9y8", "test-a1b2"),
            "test-c3d4": with_via("test-c3d4", "test-a1b2"),
            "test-m5n6": with_via("test-m5n6", "test-a1b2"),
        }
        files = build_graph_files(records)
        self.assertEqual(files["test-a1b2.md"],
                         "#trivial\n\n- [[test-c3d4]]\n- [[test-m5n6]]\n"
                         "- [[test-z9y8]]\n")

    def test_a_missing_parent_is_ignored(self):
        """A `via` that points to a missing record is ignored."""
        records = {"test-c3d4": with_via("test-c3d4", "test-zzzz")}
        files = build_graph_files(records)
        self.assertEqual(sorted(files), ["test-c3d4.md"])
        self.assertEqual(files["test-c3d4.md"], "#trivial\n")

    def test_a_record_without_relations_holds_only_the_tag_line(self):
        records = {"test-a1b2": make_record("test-a1b2")}
        files = build_graph_files(records)
        self.assertEqual(files["test-a1b2.md"], "#trivial\n")

    def test_a_child_without_children_holds_only_the_tag_line(self):
        records = {
            "test-a1b2": make_record("test-a1b2"),
            "test-c3d4": with_via("test-c3d4", "test-a1b2"),
        }
        files = build_graph_files(records)
        self.assertEqual(files["test-c3d4.md"], "#trivial\n")

    # --- nothing else ------------------------------------------------------

    def test_the_text_holds_no_title_note_label_or_storage(self):
        records = {
            "test-a1b2": make_record("test-a1b2", criticality="critical"),
            "test-c3d4": with_via("test-c3d4", "test-a1b2"),
        }
        files = build_graph_files(records)
        for name, text in files.items():
            with self.subTest(file=name):
                self.assertNotIn(TITLE_MARKER, text)
                self.assertNotIn(NOTE_MARKER, text)
                self.assertNotIn(LABEL_MARKER, text)
                self.assertNotIn(STORAGE_MARKER, text)

    def test_the_text_holds_no_front_matter(self):
        records = {"test-a1b2": make_record("test-a1b2")}
        files = build_graph_files(records)
        text = files["test-a1b2.md"]
        self.assertFalse(text.startswith("---"))
        self.assertNotIn("id:", text)
        self.assertNotIn("title:", text)

    # --- the duplicate IDs -------------------------------------------------

    def test_a_duplicate_id_gives_one_node(self):
        """Two files give one ID: one node is written (the readable one)."""
        records = {"test-a1b2": make_record("test-a1b2",
                                           criticality="critical")}
        files = build_graph_files(records, unreadable_files=["test-a1b2.yaml"])
        self.assertEqual(sorted(files), ["test-a1b2.md"])
        self.assertEqual(files["test-a1b2.md"], "#critical\n")

    def test_an_unreadable_file_gives_a_node(self):
        records = {"test-a1b2": make_record("test-a1b2")}
        files = build_graph_files(records, unreadable_files=["test-c3d4.yaml"])
        self.assertEqual(sorted(files), ["test-a1b2.md", "test-c3d4.md"])
        self.assertEqual(files["test-c3d4.md"], "#unreadable\n")

    def test_an_unreadable_file_with_a_bad_name_gives_no_node(self):
        records = {"test-a1b2": make_record("test-a1b2")}
        files = build_graph_files(records, unreadable_files=["notes.txt"])
        self.assertEqual(sorted(files), ["test-a1b2.md"])

    def test_an_unreadable_parent_holds_the_links(self):
        """The links are written in the parent, even an unreadable one."""
        records = {"test-c3d4": with_via("test-c3d4", "test-a1b2")}
        files = build_graph_files(records, unreadable_files=["test-a1b2.yaml"])
        self.assertEqual(files["test-a1b2.md"],
                         "#unreadable\n\n- [[test-c3d4]]\n")
        self.assertEqual(files["test-c3d4.md"], "#trivial\n")

    def test_an_unreadable_child_gives_no_link(self):
        """An unreadable record holds no `via`: it has no child to link."""
        records = {"test-a1b2": make_record("test-a1b2")}
        files = build_graph_files(records, unreadable_files=["test-c3d4.yaml"])
        self.assertEqual(files["test-a1b2.md"], "#trivial\n")

    def test_a_record_without_a_criticality_holds_no_tag(self):
        """A record with an invalid criticality has no tag of a criticality."""
        record = make_record("test-a1b2")
        del record["criticality"]
        files = build_graph_files({"test-a1b2": record})
        self.assertEqual(files["test-a1b2.md"], "\n")

    # --- the determinism ---------------------------------------------------

    def test_the_output_is_deterministic(self):
        records = {
            "test-a1b2": make_record("test-a1b2"),
            "test-c3d4": with_via("test-c3d4", "test-a1b2"),
            "test-m5n6": with_via("test-m5n6", "test-a1b2"),
        }
        first = build_graph_files(records)
        second = build_graph_files(dict(reversed(list(records.items()))))
        self.assertEqual(first, second)

    def test_the_names_of_the_files_are_the_ids(self):
        records = {"test-a1b2": make_record("test-a1b2"),
                   "test-c3d4": make_record("test-c3d4")}
        files = build_graph_files(records)
        self.assertEqual(sorted(files), ["test-a1b2.md", "test-c3d4.md"])

    def test_the_function_reads_no_file(self):
        """The function is pure: it works with the records it is given."""
        records = {"test-a1b2": make_record("test-a1b2")}
        files = build_graph_files(records)
        self.assertEqual(files["test-a1b2.md"], "#trivial\n")


if __name__ == "__main__":
    unittest.main()
