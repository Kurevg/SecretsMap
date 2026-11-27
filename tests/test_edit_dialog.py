"""
Tests for the edit dialog (SPEC 2.7, test set 12, the dialog part).
The input is substituted; every menu action 1 to 11 is exercised.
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
from catalogtool.model import EDIT_ACTION_NUMBERS
from catalogtool.dialog import run_edit_dialog

from tests.store_modes import StoreModeTestCase


def create_valid_record(record_id: str = None, **overrides) -> dict:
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
        "recovery": [
            {"type": "sms", "label": "phone-main"},
        ],
        "notes": "old notes",
    }
    record.update(overrides)
    return record


class TestEditDialogBase(StoreModeTestCase):
    """The tests of the edit dialog (they run in both modes, 3.13 set 7)."""

    def write_record(self, record: dict, is_archived: bool = False):
        filename = f"{record['id']}.archived.yaml" if is_archived else f"{record['id']}.yaml"
        content = dump_yaml(assemble_record_for_write(record))
        self.write_text(filename, content)

    def read_record(self, record_id: str = "test-a1b2", archived: bool = False):
        filename = f"{record_id}.archived.yaml" if archived else f"{record_id}.yaml"
        return load_record(self.store, filename)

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


class TestEditDialogActions(TestEditDialogBase):
    """Every menu action 1 to 11."""

    def run_dialog(self, inputs, record=None, existing_ids=None):
        """Run the edit dialog with substituted inputs."""
        if record is None:
            record = create_valid_record()
        values = list(inputs)
        prompts = []

        def input_func(prompt):
            prompts.append(prompt)
            return values.pop(0)

        old_stdout = sys.stdout
        sys.stdout = StringIO()
        try:
            new_record, changes = run_edit_dialog(
                self.store, record, existing_ids or set(),
                no_input=False, input_func=input_func)
            output = sys.stdout.getvalue()
        finally:
            sys.stdout = old_stdout
        return new_record, changes, output, prompts

    def test_the_edit_actions_table_has_eleven_entries_in_order(self):
        self.assertEqual(len(EDIT_ACTION_NUMBERS), 11)
        self.assertEqual(EDIT_ACTION_NUMBERS, [
            "title", "service", "kind", "criticality", "notes",
            "add sign-in method", "replace sign-in method", "remove sign-in method",
            "add recovery method", "replace recovery method", "remove recovery method",
        ])

    def test_action_1_edits_the_title(self):
        new_record, changes, output, prompts = self.run_dialog([
            "1",       # action: title
            "New Title",
            "",        # finish the menu
        ])
        self.assertEqual(new_record["title"], "New Title")
        self.assertTrue(any("title" in c for c in changes))
        # The current value is shown as the default
        self.assertTrue(any("Test Record" in p for p in prompts))

    def test_action_2_edits_the_service(self):
        new_record, changes, output, prompts = self.run_dialog([
            "2",       # action: service
            "newservice",
            "",
        ])
        self.assertEqual(new_record["service"], "newservice")

    def test_action_3_edits_the_kind(self):
        record = create_valid_record(kind="bank")
        new_record, changes, output, prompts = self.run_dialog([
            "3",       # action: kind
            "email",
            "",
        ], record=record)
        self.assertEqual(new_record["kind"], "email")

    def test_action_3_clears_the_kind_with_a_dash(self):
        record = create_valid_record(kind="bank")
        new_record, changes, output, prompts = self.run_dialog([
            "3",       # action: kind
            "-",       # clear the field
            "",
        ], record=record)
        self.assertNotIn("kind", new_record)

    def test_action_4_edits_the_criticality_with_a_numbered_menu(self):
        new_record, changes, output, prompts = self.run_dialog([
            "4",       # action: criticality
            "1",       # critical
            "",
        ])
        self.assertEqual(new_record["criticality"], "critical")
        # The menu is printed with the numbers
        self.assertIn("1. critical", output)
        self.assertIn("3. trivial", output)

    def test_action_4_the_criticality_menu_default_is_the_current_value(self):
        new_record, changes, output, prompts = self.run_dialog([
            "4",       # action: criticality
            "",        # empty Enter keeps the current value
            "",
        ])
        self.assertEqual(new_record["criticality"], "trivial")
        self.assertEqual(changes, [])

    def test_action_5_edits_the_notes(self):
        new_record, changes, output, prompts = self.run_dialog([
            "5",       # action: notes
            "new notes",
            "",
        ])
        self.assertEqual(new_record["notes"], "new notes")

    def test_action_5_clears_the_notes_with_a_dash(self):
        new_record, changes, output, prompts = self.run_dialog([
            "5",       # action: notes
            "-",       # clear the field
            "",
        ])
        self.assertNotIn("notes", new_record)

    def test_action_6_adds_a_sign_in_method(self):
        new_record, changes, output, prompts = self.run_dialog([
            "6",       # action: add sign-in method
            "4",       # type: totp
            "",        # factor (default second)
            "",        # role (default main)
            "",        # storage (default by criticality)
            "",        # rotation days
            "",        # rotated
            "",        # finish the menu
        ])
        self.assertEqual(len(new_record["auth_methods"]), 2)
        self.assertEqual(new_record["auth_methods"][1]["type"], "totp")
        self.assertEqual(new_record["auth_methods"][1]["factor"], "second")
        self.assertEqual(new_record["auth_methods"][1]["role"], "main")

    def test_action_6_asks_the_note_only_for_other(self):
        new_record, changes, output, prompts = self.run_dialog([
            "6",       # action: add sign-in method
            "8",       # type: other
            "",        # factor
            "",        # role
            "a custom note",   # note
            "",        # finish the menu
        ])
        self.assertEqual(new_record["auth_methods"][1]["type"], "other")
        self.assertEqual(new_record["auth_methods"][1]["note"], "a custom note")

    def test_action_7_replaces_a_sign_in_method(self):
        record = create_valid_record(auth_methods=[
            {"type": "password", "factor": "first", "role": "main", "storage": "vault3"},
            {"type": "sms", "factor": "second", "role": "main", "label": "phone-main"},
        ])
        new_record, changes, output, prompts = self.run_dialog([
            "7",       # action: replace sign-in method
            "1",       # index 1
            "4",       # type: totp
            "",        # factor
            "",        # role
            "",        # storage
            "",        # rotation days
            "",        # rotated
            "",        # finish the menu
        ], record=record)
        self.assertEqual(len(new_record["auth_methods"]), 2)
        self.assertEqual(new_record["auth_methods"][1]["type"], "totp")
        self.assertNotIn("label", new_record["auth_methods"][1])

    def test_action_8_removes_a_sign_in_method(self):
        record = create_valid_record(auth_methods=[
            {"type": "password", "factor": "first", "role": "main", "storage": "vault3"},
            {"type": "sms", "factor": "second", "role": "main", "label": "phone-main"},
        ])
        new_record, changes, output, prompts = self.run_dialog([
            "8",       # action: remove sign-in method
            "0",       # index 0
            "y",       # confirm "Delete the method?"
            "",        # finish the menu
        ], record=record)
        self.assertEqual(len(new_record["auth_methods"]), 1)
        self.assertEqual(new_record["auth_methods"][0]["type"], "sms")
        # The confirmation question is asked
        self.assertTrue(any("Delete the method?" in p for p in prompts))

    def test_action_8_the_removal_can_be_refused(self):
        record = create_valid_record(auth_methods=[
            {"type": "password", "factor": "first", "role": "main", "storage": "vault3"},
        ])
        new_record, changes, output, prompts = self.run_dialog([
            "8",       # action: remove sign-in method
            "0",       # index 0
            "n",       # the confirmation is refused
            "",        # finish the menu
        ], record=record)
        self.assertEqual(len(new_record["auth_methods"]), 1)

    def test_action_9_adds_a_recovery_method(self):
        new_record, changes, output, prompts = self.run_dialog([
            "9",       # action: add recovery method
            "3",       # type: recovery_codes
            "",        # storage (default)
            "",        # rotation days
            "",        # rotated
            "",        # finish the menu
        ])
        self.assertEqual(len(new_record["recovery"]), 2)
        self.assertEqual(new_record["recovery"][1]["type"], "recovery_codes")

    def test_action_9_asks_no_factor_and_no_role(self):
        new_record, changes, output, prompts = self.run_dialog([
            "9",       # action: add recovery method
            "3",       # type: recovery_codes
            "",        # storage
            "",        # rotation days
            "",        # rotated
            "",        # finish the menu
        ])
        self.assertNotIn("factor", new_record["recovery"][1])
        self.assertNotIn("role", new_record["recovery"][1])
        self.assertFalse(any("Authentication factor" in p for p in prompts))

    def test_action_10_replaces_a_recovery_method(self):
        new_record, changes, output, prompts = self.run_dialog([
            "10",      # action: replace recovery method
            "0",       # index 0
            "3",       # type: recovery_codes
            "",        # storage
            "",        # rotation days
            "",        # rotated
            "",        # finish the menu
        ])
        self.assertEqual(len(new_record["recovery"]), 1)
        self.assertEqual(new_record["recovery"][0]["type"], "recovery_codes")

    def test_action_11_removes_a_recovery_method(self):
        new_record, changes, output, prompts = self.run_dialog([
            "11",      # action: remove recovery method
            "0",       # index 0
            "y",       # confirm
            "",        # finish the menu
        ])
        self.assertEqual(len(new_record["recovery"]), 0)

    def test_an_empty_enter_keeps_the_default(self):
        new_record, changes, output, prompts = self.run_dialog([
            "1",       # action: title
            "",        # empty Enter keeps the current value
            "",        # finish the menu
        ])
        self.assertEqual(new_record["title"], "Test Record")
        self.assertEqual(changes, [])

    def test_the_title_cannot_be_emptied(self):
        """An empty Enter keeps the current value: the title stays non-empty."""
        record = create_valid_record()
        new_record, changes, output, prompts = self.run_dialog([
            "1",       # action: title
            "",        # empty Enter keeps the current value
            "",        # finish the menu
        ], record=record)
        self.assertEqual(new_record["title"], "Test Record")
        self.assertTrue(new_record["title"])

    def test_the_service_cannot_be_emptied(self):
        """An empty Enter keeps the current value: the service stays non-empty."""
        record = create_valid_record()
        new_record, changes, output, prompts = self.run_dialog([
            "2",       # action: service
            "",        # empty Enter keeps the current value
            "",        # finish the menu
        ], record=record)
        self.assertEqual(new_record["service"], "testservice")
        self.assertTrue(new_record["service"])

    def test_the_title_cannot_be_cleared_with_a_dash(self):
        """The dash clears only kind and notes; the title stays non-empty."""
        record = create_valid_record()
        new_record, changes, output, prompts = self.run_dialog([
            "1",       # action: title
            "-",       # not a clearing input for the title: it is the value
            "",        # finish the menu
        ], record=record)
        self.assertEqual(new_record["title"], "-")

    def test_the_title_is_asked_again_when_it_is_empty(self):
        """Without a current value an empty Enter is refused (the title is required)."""
        record = create_valid_record()
        del record["title"]
        values = ["1", "", "New Title", ""]
        prompts = []

        def input_func(prompt):
            prompts.append(prompt)
            return values.pop(0)

        old_stdout = sys.stdout
        sys.stdout = StringIO()
        try:
            new_record, changes = run_edit_dialog(
                self.store, record, set(), no_input=False,
                input_func=input_func)
        finally:
            sys.stdout = old_stdout
        self.assertEqual(new_record["title"], "New Title")

    def test_an_invalid_method_index_is_asked_again(self):
        record = create_valid_record(auth_methods=[
            {"type": "password", "factor": "first", "role": "main", "storage": "vault3"},
            {"type": "sms", "factor": "second", "role": "main", "label": "phone-main"},
        ])
        new_record, changes, output, prompts = self.run_dialog([
            "8",       # action: remove sign-in method
            "5",       # out of range -> asked again
            "abc",     # not a number -> asked again
            "0",       # valid
            "y",       # confirm
            "",        # finish the menu
        ], record=record)
        self.assertEqual(len(new_record["auth_methods"]), 1)
        self.assertIn("Error", output)

    def test_only_the_displayed_indexes_are_accepted(self):
        record = create_valid_record(auth_methods=[
            {"type": "password", "factor": "first", "role": "main", "storage": "vault3"},
        ])
        new_record, changes, output, prompts = self.run_dialog([
            "8",       # action: remove sign-in method
            "1",       # out of range (there is only the index 0) -> asked again
            "0",       # valid
            "y",       # confirm
            "",        # finish the menu
        ], record=record)
        self.assertEqual(len(new_record["auth_methods"]), 0)
        # The list is shown with the zero-based indexes
        self.assertIn("[0] password", output)

    def test_the_list_is_shown_again_after_each_action(self):
        new_record, changes, output, prompts = self.run_dialog([
            "5",       # action: notes
            "new notes",
            "",        # finish the menu
        ])
        # The record is shown before every action
        self.assertGreaterEqual(output.count("--- Record ---"), 1)
        self.assertGreaterEqual(output.count("Edit actions:"), 1)

    def test_finishing_without_changes_returns_no_changes(self):
        new_record, changes, output, prompts = self.run_dialog([
            "",        # empty Enter finishes the menu immediately
        ])
        self.assertEqual(changes, [])
        self.assertEqual(new_record["title"], "Test Record")


class TestEditDialogCommand(TestEditDialogBase):
    """The edit command with the dialog."""

    def _patch_input(self, inputs):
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

    def test_the_dialog_edits_the_record_and_writes_it(self):
        self.write_record(create_valid_record())
        old, prompts = self._patch_input([
            "1",           # action: title
            "New Title",
            "",            # finish the menu
            "y",           # Apply? [Y/n]
        ])
        try:
            code, output, error = self.capture_output(
                edit_command, self.store, "test-a1b2")
        finally:
            import catalogtool.commands as commands_module
            commands_module.create_input_provider = old
        self.assertEqual(code, 0)
        self.assertEqual(self.read_record()["title"], "New Title")
        # The summary and the confirmation are printed
        self.assertIn("Changes", output)
        self.assertTrue(any("Apply?" in p for p in prompts))

    def test_finishing_without_changes_writes_nothing(self):
        self.write_record(create_valid_record())
        before = self.read_text("test-a1b2.yaml")
        old, prompts = self._patch_input([
            "",            # empty Enter finishes the menu immediately
        ])
        try:
            code, output, error = self.capture_output(
                edit_command, self.store, "test-a1b2")
        finally:
            import catalogtool.commands as commands_module
            commands_module.create_input_provider = old
        self.assertEqual(code, 0)
        self.assertEqual(self.read_text("test-a1b2.yaml"), before)
        self.assertIn("No changes", output)

    def test_the_confirmation_can_be_refused_in_the_dialog(self):
        self.write_record(create_valid_record())
        before = self.read_text("test-a1b2.yaml")
        old, prompts = self._patch_input([
            "1",           # action: title
            "New Title",
            "",            # finish the menu
            "n",           # Apply? -> no
        ])
        try:
            code, output, error = self.capture_output(
                edit_command, self.store, "test-a1b2")
        finally:
            import catalogtool.commands as commands_module
            commands_module.create_input_provider = old
        self.assertEqual(code, 1)
        self.assertEqual(self.read_text("test-a1b2.yaml"), before)


# The same tests in the encrypted mode (SPEC 3.13, test set 7)
class TestEditDialogActionsEncrypted(TestEditDialogActions):
    MODE = "encrypted"


class TestEditDialogCommandEncrypted(TestEditDialogCommand):
    MODE = "encrypted"


if __name__ == "__main__":
    unittest.main()
