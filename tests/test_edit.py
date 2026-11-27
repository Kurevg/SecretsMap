"""
Tests for the edit command (SPEC 2.7, test set 12, the parts without the dialog).
"""
import unittest
import tempfile
import shutil
import sys
from pathlib import Path
from io import StringIO

from catalogtool.commands import edit_command
from catalogtool.store import write_file_atomic
from catalogtool.records import assemble_record_for_write, dump_yaml, load_record
from catalogtool.validate import validate_catalog

from tests.store_modes import StoreModeTestCase


def create_valid_record(record_id: str = None, **overrides) -> dict:
    """Create a valid record for testing."""
    record = {
        "schema_version": 1,
        "id": record_id or "test-a1b2",
        "title": "Test Record",
        "service": "testservice",
        "status": "active",
        "criticality": "trivial",
        "created": "2024-03-01",
        "auth_methods": [
            {"type": "password", "factor": "first", "role": "main", "storage": "vault3"},
        ],
        "recovery": [],
        "notes": ""
    }
    record.update(overrides)
    return record


class TestEditCommandBase(StoreModeTestCase):
    """The tests of the edit command (they run in both modes, 3.13 set 7)."""

    def write_record(self, record: dict, is_archived: bool = False, raw: bool = False):
        filename = f"{record['id']}.archived.yaml" if is_archived else f"{record['id']}.yaml"
        if raw:
            content = dump_yaml(record)
        else:
            content = dump_yaml(assemble_record_for_write(record))
        self.write_text(filename, content)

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

    def read_record(self, record_id: str = "test-a1b2", archived: bool = False):
        filename = f"{record_id}.archived.yaml" if archived else f"{record_id}.yaml"
        return load_record(self.store, filename)


class TestEditScalarOptions(TestEditCommandBase):
    """Each scalar option of 2.7."""

    def test_edit_title(self):
        self.write_record(create_valid_record())
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2", title="New Title", no_input=True)
        self.assertEqual(code, 0)
        self.assertEqual(self.read_record()["title"], "New Title")

    def test_edit_service(self):
        self.write_record(create_valid_record())
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2", service="newservice", no_input=True)
        self.assertEqual(code, 0)
        self.assertEqual(self.read_record()["service"], "newservice")

    def test_edit_kind(self):
        self.write_record(create_valid_record(kind="bank"))
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2", kind="email", no_input=True)
        self.assertEqual(code, 0)
        self.assertEqual(self.read_record()["kind"], "email")

    def test_edit_criticality(self):
        self.write_record(create_valid_record())
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2", criticality="critical", no_input=True)
        self.assertEqual(code, 0)
        self.assertEqual(self.read_record()["criticality"], "critical")

    def test_edit_notes(self):
        self.write_record(create_valid_record(notes="old notes"))
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2", notes="new notes", no_input=True)
        self.assertEqual(code, 0)
        self.assertEqual(self.read_record()["notes"], "new notes")

    def test_edit_clears_kind_with_an_empty_string(self):
        self.write_record(create_valid_record(kind="bank"))
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2", kind="", no_input=True)
        self.assertEqual(code, 0)
        self.assertNotIn("kind", self.read_record())

    def test_edit_clears_notes_with_an_empty_string(self):
        self.write_record(create_valid_record(notes="old notes"))
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2", notes="", no_input=True)
        self.assertEqual(code, 0)
        self.assertNotIn("notes", self.read_record())

    def test_empty_title_gives_exit_code_2(self):
        self.write_record(create_valid_record())
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2", title="", no_input=True)
        self.assertEqual(code, 2)
        self.assertEqual(self.read_record()["title"], "Test Record")

    def test_empty_service_gives_exit_code_2(self):
        self.write_record(create_valid_record())
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2", service="", no_input=True)
        self.assertEqual(code, 2)
        self.assertEqual(self.read_record()["service"], "testservice")

    def test_invalid_criticality_gives_exit_code_2(self):
        self.write_record(create_valid_record())
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2", criticality="very", no_input=True)
        self.assertEqual(code, 2)
        self.assertEqual(self.read_record()["criticality"], "trivial")


class TestEditMethods(TestEditCommandBase):
    """--add-*, --replace-*, --remove-* of 2.7."""

    def test_add_method(self):
        self.write_record(create_valid_record())
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2",
            add_method=["totp:storage=vault1"], no_input=True)
        self.assertEqual(code, 0)
        methods = self.read_record()["auth_methods"]
        self.assertEqual(len(methods), 2)
        self.assertEqual(methods[1]["type"], "totp")
        self.assertEqual(methods[1]["storage"], "vault1")

    def test_add_method_factor_and_role_defaults(self):
        """Omitted factor/role get the defaults of new, relative to the existing methods."""
        self.write_record(create_valid_record(auth_methods=[
            {"type": "password", "factor": "first", "role": "main", "storage": "vault1"},
        ]))
        self.write_record(create_valid_record("other-c3d4", title="Other"))
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2",
            add_method=["sso:via=other-c3d4"], no_input=True)
        self.assertEqual(code, 0)
        method = self.read_record()["auth_methods"][1]
        # sso -> first factor; a password with the first factor already exists -> alternative
        self.assertEqual(method["factor"], "first")
        self.assertEqual(method["role"], "alternative")

    def test_other_with_note_on_the_command_line_is_refused(self):
        """The key note cannot be given on the command line (2.7): use the dialog."""
        self.write_record(create_valid_record(auth_methods=[
            {"type": "password", "factor": "first", "role": "main", "storage": "vault1"},
        ]))
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2",
            add_method=["other:note=custom"], no_input=True)
        self.assertEqual(code, 2)
        self.assertEqual(len(self.read_record()["auth_methods"]), 1)

    def test_add_recovery(self):
        self.write_record(create_valid_record())
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2",
            add_recovery=["recovery_codes:storage=vault1"], no_input=True)
        self.assertEqual(code, 0)
        recovery = self.read_record()["recovery"]
        self.assertEqual(len(recovery), 1)
        self.assertEqual(recovery[0]["type"], "recovery_codes")

    def test_other_without_note_via_the_command_line_is_refused(self):
        self.write_record(create_valid_record())
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2",
            add_method=["other"], no_input=True)
        self.assertEqual(code, 2)
        self.assertEqual(len(self.read_record()["auth_methods"]), 1)

    def test_replace_method(self):
        self.write_record(create_valid_record(auth_methods=[
            {"type": "password", "factor": "first", "role": "main", "storage": "vault3"},
            {"type": "sms", "factor": "second", "role": "main", "label": "phone-main"},
        ]))
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2",
            replace_method=[("1", "totp:storage=vault1")], no_input=True)
        self.assertEqual(code, 0)
        methods = self.read_record()["auth_methods"]
        self.assertEqual(len(methods), 2)
        self.assertEqual(methods[1]["type"], "totp")
        self.assertNotIn("label", methods[1])

    def test_replace_method_drops_the_old_note(self):
        """A replaced method is replaced as a whole: the old note is not carried over."""
        self.write_record(create_valid_record(auth_methods=[
            {"type": "other", "factor": "first", "role": "main", "note": "old note"},
        ]))
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2",
            replace_method=[("0", "password:storage=vault1")], no_input=True)
        self.assertEqual(code, 0)
        method = self.read_record()["auth_methods"][0]
        self.assertEqual(method["type"], "password")
        self.assertNotIn("note", method)

    def test_replace_recovery(self):
        self.write_record(create_valid_record(recovery=[
            {"type": "sms", "label": "phone-main"},
        ]))
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2",
            replace_recovery=[("0", "recovery_codes:storage=vault1")], no_input=True)
        self.assertEqual(code, 0)
        recovery = self.read_record()["recovery"]
        self.assertEqual(recovery[0]["type"], "recovery_codes")

    def test_remove_method(self):
        self.write_record(create_valid_record(auth_methods=[
            {"type": "password", "factor": "first", "role": "main", "storage": "vault3"},
            {"type": "sms", "factor": "second", "role": "main", "label": "phone-main"},
        ]))
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2",
            remove_method=["0"], no_input=True)
        self.assertEqual(code, 0)
        methods = self.read_record()["auth_methods"]
        self.assertEqual(len(methods), 1)
        self.assertEqual(methods[0]["type"], "sms")

    def test_remove_recovery(self):
        self.write_record(create_valid_record(recovery=[
            {"type": "sms", "label": "phone-main"},
            {"type": "recovery_codes", "storage": "vault1"},
        ]))
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2",
            remove_recovery=["0"], no_input=True)
        self.assertEqual(code, 0)
        recovery = self.read_record()["recovery"]
        self.assertEqual(len(recovery), 1)
        self.assertEqual(recovery[0]["type"], "recovery_codes")

    def test_several_removals_do_not_shift_each_other(self):
        """Every N is the index in the record BEFORE the edit."""
        self.write_record(create_valid_record(auth_methods=[
            {"type": "password", "factor": "first", "role": "main", "storage": "vault3"},
            {"type": "totp", "factor": "second", "role": "main", "storage": "vault3"},
            {"type": "sms", "factor": "second", "role": "main", "label": "phone-main"},
        ]))
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2",
            remove_method=["0", "2"], no_input=True)
        self.assertEqual(code, 0)
        methods = self.read_record()["auth_methods"]
        self.assertEqual(len(methods), 1)
        self.assertEqual(methods[0]["type"], "totp")

    def test_several_replacements_do_not_shift_each_other(self):
        self.write_record(create_valid_record(auth_methods=[
            {"type": "password", "factor": "first", "role": "main", "storage": "vault3"},
            {"type": "totp", "factor": "second", "role": "main", "storage": "vault3"},
        ]))
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2",
            replace_method=[("0", "passkey:label=key-a"), ("1", "sms:label=phone-main")],
            no_input=True)
        self.assertEqual(code, 0)
        methods = self.read_record()["auth_methods"]
        self.assertEqual(methods[0]["type"], "passkey")
        self.assertEqual(methods[1]["type"], "sms")

    def test_index_out_of_range_gives_exit_code_2(self):
        self.write_record(create_valid_record())
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2",
            remove_method=["5"], no_input=True)
        self.assertEqual(code, 2)
        self.assertEqual(len(self.read_record()["auth_methods"]), 1)

    def test_the_same_index_twice_gives_exit_code_2(self):
        self.write_record(create_valid_record(auth_methods=[
            {"type": "password", "factor": "first", "role": "main", "storage": "vault3"},
            {"type": "totp", "factor": "second", "role": "main", "storage": "vault3"},
        ]))
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2",
            remove_method=["0", "0"], no_input=True)
        self.assertEqual(code, 2)
        self.assertEqual(len(self.read_record()["auth_methods"]), 2)

    def test_remove_and_replace_of_the_same_index_gives_exit_code_2(self):
        self.write_record(create_valid_record(auth_methods=[
            {"type": "password", "factor": "first", "role": "main", "storage": "vault3"},
            {"type": "totp", "factor": "second", "role": "main", "storage": "vault3"},
        ]))
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2",
            remove_method=["0"], replace_method=[("0", "sms:label=phone-main")],
            no_input=True)
        self.assertEqual(code, 2)
        self.assertEqual(len(self.read_record()["auth_methods"]), 2)

    def test_additions_are_appended_in_command_line_order(self):
        self.write_record(create_valid_record())
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2",
            add_method=["totp:storage=vault1", "sms:label=phone-main"], no_input=True)
        self.assertEqual(code, 0)
        methods = self.read_record()["auth_methods"]
        self.assertEqual([m["type"] for m in methods],
                         ["password", "totp", "sms"])

    def test_replacements_and_removals_are_applied_before_the_additions(self):
        self.write_record(create_valid_record(auth_methods=[
            {"type": "password", "factor": "first", "role": "main", "storage": "vault3"},
            {"type": "totp", "factor": "second", "role": "main", "storage": "vault3"},
        ]))
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2",
            remove_method=["0"], add_method=["sms:label=phone-main"], no_input=True)
        self.assertEqual(code, 0)
        methods = self.read_record()["auth_methods"]
        self.assertEqual([m["type"] for m in methods], ["totp", "sms"])


class TestEditImmutabilityAndPreservation(TestEditCommandBase):
    """The immutable fields and the preservation of the unknown fields."""

    def test_no_option_can_change_the_immutable_fields(self):
        self.write_record(create_valid_record())
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2",
            title="New Title", service="new", kind="bank",
            criticality="critical", notes="n", no_input=True)
        self.assertEqual(code, 0)
        record = self.read_record()
        self.assertEqual(record["id"], "test-a1b2")
        self.assertEqual(record["status"], "active")
        self.assertEqual(record["created"], "2024-03-01")
        self.assertEqual(record["schema_version"], 1)
        self.assertNotIn("archive", record)

    def test_unknown_top_level_fields_are_preserved(self):
        record = create_valid_record()
        record["custom_top"] = "keep me"
        self.write_record(record, raw=True)
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2", title="New Title", no_input=True)
        self.assertEqual(code, 0)
        self.assertEqual(self.read_record()["custom_top"], "keep me")

    def test_unknown_method_fields_are_preserved(self):
        record = create_valid_record(auth_methods=[
            {"type": "password", "factor": "first", "role": "main",
             "storage": "vault3", "custom_field": "keep me"},
        ])
        self.write_record(record, raw=True)
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2",
            add_method=["totp:storage=vault1"], no_input=True)
        self.assertEqual(code, 0)
        methods = self.read_record()["auth_methods"]
        self.assertEqual(methods[0]["custom_field"], "keep me")
        self.assertEqual(len(methods), 2)

    def test_a_replaced_method_does_not_keep_the_unknown_fields(self):
        record = create_valid_record(auth_methods=[
            {"type": "password", "factor": "first", "role": "main",
             "storage": "vault3", "custom_field": "dropped"},
        ])
        self.write_record(record, raw=True)
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2",
            replace_method=[("0", "totp:storage=vault1")], no_input=True)
        self.assertEqual(code, 0)
        self.assertNotIn("custom_field", self.read_record()["auth_methods"][0])

    def test_the_file_name_does_not_change(self):
        self.write_record(create_valid_record())
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2", title="New Title", no_input=True)
        self.assertEqual(code, 0)
        self.assertEqual(self.record_names(), ["test-a1b2.yaml"])

    def test_the_key_order_and_the_quoted_dates_are_kept(self):
        self.write_record(create_valid_record())
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2", title="New Title", no_input=True)
        self.assertEqual(code, 0)
        content = self.read_text("test-a1b2.yaml")
        self.assertIn("created: '2024-03-01'", content)
        keys = [line.split(":")[0] for line in content.split("\n") if line and not line.startswith((" ", "-"))]
        self.assertEqual(keys[:7], ["schema_version", "id", "title", "service",
                                    "status", "criticality", "created"])

    def test_an_archived_record_keeps_its_archive_block(self):
        record = create_valid_record(status="archived", criticality="trivial",
                                     archive={"date": "2025-01-15", "reason": "no longer used"})
        self.write_record(record, is_archived=True)
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2", title="New Title", no_input=True)
        self.assertEqual(code, 0)
        edited = self.read_record(archived=True)
        self.assertEqual(edited["archive"]["date"], "2025-01-15")
        self.assertEqual(edited["archive"]["reason"], "no longer used")
        self.assertEqual(edited["status"], "archived")
        # The file name stays the same
        self.assertEqual(self.record_names(), ["test-a1b2.archived.yaml"])

    def test_editing_an_archived_record_prints_the_expected_w_codes(self):
        record = create_valid_record(status="archived", criticality="critical",
                                     archive={"date": "2025-01-15", "reason": "no longer used"})
        self.write_record(record, is_archived=True)
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2", title="New Title", no_input=True)
        self.assertEqual(code, 0)
        self.assertIn("W04", output)


class TestEditRefusalsAndReports(TestEditCommandBase):
    """The refusals, the confirmation and the validate report."""

    def test_a_missing_record_gives_exit_code_1(self):
        code, output, error = self.capture_output(
            edit_command, self.store, "nope-a1b2", title="x", no_input=True)
        self.assertEqual(code, 1)
        self.assertIn("not found", error)

    def test_an_unreadable_record_gives_exit_code_1(self):
        self.write_text("test-a1b2.yaml", "invalid: yaml: [")
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2", title="x", no_input=True)
        self.assertEqual(code, 1)
        self.assertIn("unreadable", error)

    def test_an_e_error_writes_nothing(self):
        """A via to a missing ID is refused (E12) and nothing is written."""
        self.write_record(create_valid_record())
        before = self.read_text("test-a1b2.yaml")
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2",
            add_method=["sso:via=missing-a1b2"], no_input=True)
        self.assertEqual(code, 1)
        self.assertEqual(self.read_text("test-a1b2.yaml"), before)

    def test_the_change_summary_is_printed(self):
        self.write_record(create_valid_record())
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2", title="New Title", no_input=True)
        self.assertEqual(code, 0)
        self.assertIn("Changes", output)
        self.assertIn("title", output)
        self.assertIn("New Title", output)

    def test_the_summary_lists_the_added_methods(self):
        self.write_record(create_valid_record())
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2",
            add_method=["totp:storage=vault1"], no_input=True)
        self.assertEqual(code, 0)
        self.assertIn("added", output)
        self.assertIn("totp", output)

    def test_the_summary_lists_the_removed_methods(self):
        self.write_record(create_valid_record(auth_methods=[
            {"type": "password", "factor": "first", "role": "main", "storage": "vault3"},
        ]))
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2", remove_method=["0"], no_input=True)
        self.assertEqual(code, 0)
        self.assertIn("removed", output)

    def test_the_validate_report_is_printed_after_success(self):
        self.write_record(create_valid_record())
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2", title="New Title", no_input=True)
        self.assertEqual(code, 0)
        self.assertIn("records 1", output)
        self.assertIn("errors 0", output)

    def test_no_change_parameter_under_no_input_gives_exit_code_2(self):
        self.write_record(create_valid_record())
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2", no_input=True)
        self.assertEqual(code, 2)

    def test_atomicity_a_failed_write_leaves_the_original_file(self):
        """
        The write goes through the store: a failing write leaves the
        original file untouched (Stage 2: the store object).
        """
        self.write_record(create_valid_record())
        before = self.read_text("test-a1b2.yaml")
        import catalogtool.commands as commands_module
        store_class = type(self.store)
        old_write = store_class.write
        def failing_write(self, name, text):
            raise commands_module.StoreError("simulated failure")
        store_class.write = failing_write
        try:
            code, output, error = self.capture_output(
                edit_command, self.store, "test-a1b2", title="New Title", no_input=True)
        finally:
            store_class.write = old_write
        self.assertEqual(code, 1)
        self.assertEqual(self.read_text("test-a1b2.yaml"), before)
        # No temporary file is left behind
        self.assertEqual(self.temp_files(), [])
        self.assertEqual(self.record_names(), ["test-a1b2.yaml"])


class TestEditConfirmation(TestEditCommandBase):
    """The confirmation 'Apply? [Y/n]' (2.7, step 4)."""

    def _patch_input(self, inputs):
        """Patch the input provider and record the prompts it receives."""
        import catalogtool.commands as commands_module
        old = commands_module.create_input_provider
        values = list(inputs)
        prompts = []

        def provider(no_input, test_inputs=None):
            def input_func(prompt):
                prompts.append(prompt)
                return values.pop(0)
            return input_func

        commands_module.create_input_provider = provider
        return old, prompts

    def test_the_confirmation_accepts_the_default_yes(self):
        self.write_record(create_valid_record())
        old, prompts = self._patch_input([""])
        try:
            code, output, error = self.capture_output(
                edit_command, self.store, "test-a1b2", title="New Title")
        finally:
            import catalogtool.commands as commands_module
            commands_module.create_input_provider = old
        self.assertEqual(code, 0)
        self.assertEqual(self.read_record()["title"], "New Title")
        self.assertTrue(any("Apply?" in prompt for prompt in prompts))

    def test_the_confirmation_can_be_refused(self):
        self.write_record(create_valid_record())
        before = self.read_text("test-a1b2.yaml")
        old, prompts = self._patch_input(["n"])
        try:
            code, output, error = self.capture_output(
                edit_command, self.store, "test-a1b2", title="New Title")
        finally:
            import catalogtool.commands as commands_module
            commands_module.create_input_provider = old
        self.assertEqual(code, 1)
        self.assertEqual(self.read_text("test-a1b2.yaml"), before)
        self.assertTrue(any("Apply?" in prompt for prompt in prompts))

    def test_under_no_input_there_is_no_question(self):
        self.write_record(create_valid_record())
        code, output, error = self.capture_output(
            edit_command, self.store, "test-a1b2", title="New Title", no_input=True)
        self.assertEqual(code, 0)
        self.assertNotIn("Apply?", output)
        # The summary is printed even under --no-input
        self.assertIn("Changes", output)


class TestEditParameterParsing(unittest.TestCase):
    """The parameters of the edit subcommand (2.7)."""

    def setUp(self):
        import catalog
        self.catalog = catalog
        self.parser = catalog.create_parser()

    def test_show_takes_one_id(self):
        args = self.parser.parse_args(["show", "test-a1b2"])
        self.assertEqual(args.command, "show")
        self.assertEqual(args.id, "test-a1b2")

    def test_edit_takes_an_id(self):
        args = self.parser.parse_args(["edit", "test-a1b2"])
        self.assertEqual(args.command, "edit")
        self.assertEqual(args.id, "test-a1b2")

    def test_edit_takes_the_scalar_options(self):
        args = self.parser.parse_args([
            "edit", "test-a1b2",
            "--title", "T", "--service", "S", "--kind", "K",
            "--criticality", "useful", "--notes", "N",
        ])
        self.assertEqual(args.title, "T")
        self.assertEqual(args.service, "S")
        self.assertEqual(args.kind, "K")
        self.assertEqual(args.criticality, "useful")
        self.assertEqual(args.notes, "N")

    def test_edit_add_options_are_repeatable(self):
        args = self.parser.parse_args([
            "edit", "test-a1b2",
            "--add-method", "totp:storage=vault1",
            "--add-method", "sms:label=phone-main",
            "--add-recovery", "recovery_codes:storage=vault1",
        ])
        self.assertEqual(len(args.add_method), 2)
        self.assertEqual(len(args.add_recovery), 1)

    def test_edit_replace_options_take_two_values(self):
        args = self.parser.parse_args([
            "edit", "test-a1b2",
            "--replace-method", "0", "totp:storage=vault1",
            "--replace-recovery", "1", "sms:label=phone-main",
        ])
        self.assertEqual(args.replace_method, [["0", "totp:storage=vault1"]])
        self.assertEqual(args.replace_recovery, [["1", "sms:label=phone-main"]])

    def test_edit_remove_options_are_repeatable(self):
        args = self.parser.parse_args([
            "edit", "test-a1b2",
            "--remove-method", "0",
            "--remove-method", "2",
            "--remove-recovery", "1",
        ])
        self.assertEqual(args.remove_method, [0, 2])
        self.assertEqual(args.remove_recovery, [1])

    def test_an_invalid_criticality_gives_exit_code_2(self):
        with self.assertRaises(SystemExit) as cm:
            self.parser.parse_args(["edit", "test-a1b2", "--criticality", "very"])
        self.assertEqual(cm.exception.code, 2)

    def test_a_replace_option_with_one_value_gives_exit_code_2(self):
        with self.assertRaises(SystemExit) as cm:
            self.parser.parse_args(["edit", "test-a1b2", "--replace-method", "0"])
        self.assertEqual(cm.exception.code, 2)

    def test_a_remove_option_with_a_non_numeric_value_gives_exit_code_2(self):
        with self.assertRaises(SystemExit) as cm:
            self.parser.parse_args(["edit", "test-a1b2", "--remove-method", "abc"])
        self.assertEqual(cm.exception.code, 2)

    def test_the_common_parameters_work_for_show_and_edit(self):
        args = self.parser.parse_args(["--catalog", "/tmp/cat", "--no-input", "show", "x-a1b2"])
        self.assertEqual(args.catalog, "/tmp/cat")
        self.assertTrue(args.no_input)
        args = self.parser.parse_args(["--catalog", "/tmp/cat", "--no-input", "edit", "x-a1b2"])
        self.assertEqual(args.catalog, "/tmp/cat")
        self.assertTrue(args.no_input)


# The same tests in the encrypted mode (SPEC 3.13, test set 7)
class TestEditScalarOptionsEncrypted(TestEditScalarOptions):
    MODE = "encrypted"


class TestEditMethodsEncrypted(TestEditMethods):
    MODE = "encrypted"


class TestEditImmutabilityAndPreservationEncrypted(TestEditImmutabilityAndPreservation):
    MODE = "encrypted"


class TestEditRefusalsAndReportsEncrypted(TestEditRefusalsAndReports):
    MODE = "encrypted"


class TestEditConfirmationEncrypted(TestEditConfirmation):
    MODE = "encrypted"


if __name__ == "__main__":
    unittest.main()
