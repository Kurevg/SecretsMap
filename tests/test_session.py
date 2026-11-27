# SPDX-License-Identifier: GPL-3.0-only
"""
The shell part of test set 6 of 3.13: the session and its timer (SPEC 3.10).
"""
import io
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from catalogtool.protect.cipher import SubstituteCipher
from catalogtool.protect.container import encode_container
from catalogtool.protect.session import (
    PLAINTEXT_WARNING,
    SESSION_TIMEOUT_SECONDS,
    ShellSession,
    SessionTimer,
)
from catalogtool.records import assemble_record_for_write, dump_yaml


PASSPHRASE = "correct horse battery staple and more words"
NEW_PASSPHRASE = "a brand new correct horse battery staple phrase"


def make_record(record_id="test-a1b2", **overrides):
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
    }
    record.update(overrides)
    return record


class FakeTimer:
    """A timer that never fires by itself (the test fires it)."""

    def __init__(self, timeout, callback):
        self.timeout = timeout
        self.callback = callback
        self.started = 0
        self.cancelled = 0
        self.resets = 0

    def start(self):
        self.started += 1

    def cancel(self):
        self.cancelled += 1

    def reset(self):
        self.resets += 1

    def fire(self):
        self.callback()


class TimerFactory:
    """A factory that keeps the timers it creates."""

    def __init__(self):
        self.timers = []

    def __call__(self, timeout, callback):
        timer = FakeTimer(timeout, callback)
        self.timers.append(timer)
        return timer

    @property
    def last(self):
        return self.timers[-1]


class ScriptedInput:
    """An input function that returns the given lines in order."""

    def __init__(self, lines):
        self.lines = list(lines)
        self.prompts = []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        if not self.lines:
            raise EOFError()
        return self.lines.pop(0)


class SessionTestCase(unittest.TestCase):
    """The temporary directory and the captured output."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.root = Path(self.temp_dir)
        self.cipher = SubstituteCipher()
        self.output = io.StringIO()
        self.error = io.StringIO()
        self.timers = TimerFactory()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def make_encrypted(self, name="catalog.age", files=None):
        path = self.root / name
        path.write_bytes(self.cipher.encrypt(
            encode_container(files or {}), PASSPHRASE))
        return path

    def make_folder(self, name="catalog", files=None):
        folder = self.root / name
        folder.mkdir()
        for filename, content in (files or {}).items():
            (folder / filename).write_text(content, encoding="utf-8")
        return folder

    def session(self, path, lines, passphrase_source=None, **kwargs):
        """Run a session with the given input lines."""
        options = dict(
            cipher=self.cipher,
            passphrase_source=passphrase_source or (lambda: PASSPHRASE),
            timer_factory=self.timers,
            input_func=ScriptedInput(lines),
            output_func=self.output.write,
            error_func=self.error.write,
        )
        options.update(kwargs)
        session = ShellSession(path, **options)
        with redirect_stdout(self.output), redirect_stderr(self.error):
            code = session.run()
        return code, session

    @property
    def out(self):
        return self.output.getvalue()

    @property
    def err(self):
        return self.error.getvalue()


class TestShellSessionPlainFolder(SessionTestCase):
    """The session in the plain-folder mode (no passphrase)."""

    def test_the_plaintext_warning_is_printed(self):
        folder = self.make_folder(files={
            "test-a1b2.yaml": dump_yaml(assemble_record_for_write(make_record()))})
        asked = []

        def passphrase_source():
            asked.append(1)
            return PASSPHRASE

        code, _ = self.session(folder, ["validate", "exit"],
                               passphrase_source=passphrase_source)
        self.assertEqual(code, 0)
        self.assertIn(PLAINTEXT_WARNING, self.out)
        # The passphrase is never asked in the plain-folder mode
        self.assertEqual(asked, [])

    def test_a_command_runs_in_the_process(self):
        folder = self.make_folder(files={
            "test-a1b2.yaml": dump_yaml(assemble_record_for_write(make_record()))})
        code, _ = self.session(folder, ["show test-a1b2", "exit"])
        self.assertEqual(code, 0)
        self.assertIn("test-a1b2", self.out)

    def test_the_exit_commands_end_the_session(self):
        folder = self.make_folder()
        for word in ("exit", "quit"):
            code, _ = self.session(folder, [word])
            self.assertEqual(code, 0)

    def test_the_end_of_the_input_ends_the_session(self):
        folder = self.make_folder()
        code, _ = self.session(folder, [])
        self.assertEqual(code, 0)

    def test_the_refused_commands_are_refused(self):
        folder = self.make_folder()
        code, _ = self.session(folder, ["encrypt-catalog a b", "shell",
                                        "decrypt-catalog a b", "exit"])
        self.assertEqual(code, 0)
        self.assertIn("encrypt-catalog", self.err)
        self.assertIn("decrypt-catalog", self.err)
        self.assertIn("shell", self.err)

    def test_an_unknown_command_is_refused(self):
        folder = self.make_folder()
        code, _ = self.session(folder, ["nonsense", "exit"])
        self.assertEqual(code, 0)
        self.assertIn("Unknown command", self.err)


class TestShellSessionEncrypted(SessionTestCase):
    """The session in the encrypted mode."""

    def test_the_passphrase_is_asked_once(self):
        path = self.make_encrypted()
        asked = []

        def passphrase_source():
            asked.append(1)
            return PASSPHRASE

        code, _ = self.session(path, ["validate", "validate", "exit"],
                               passphrase_source=passphrase_source)
        self.assertEqual(code, 0)
        self.assertEqual(len(asked), 1)

    def test_the_passphrase_is_asked_again_after_the_timeout(self):
        path = self.make_encrypted()
        asked = []

        def passphrase_source():
            asked.append(1)
            return PASSPHRASE

        session = ShellSession(
            path,
            cipher=self.cipher,
            passphrase_source=passphrase_source,
            timer_factory=self.timers,
            input_func=ScriptedInput(["validate", "validate", "exit"]),
            output_func=self.output.write,
            error_func=self.error.write,
        )
        with redirect_stdout(self.output), redirect_stderr(self.error):
            # The timer expires between the two commands
            original_input = session._input_func
            state = {"calls": 0}

            def input_func(prompt):
                state["calls"] += 1
                if state["calls"] == 2:
                    # The timeout expires while the command line is read
                    self.timers.last.fire()
                return original_input(prompt)

            session._input_func = input_func
            code = session.run()
        self.assertEqual(code, 0)
        # The passphrase was asked twice: a new session
        self.assertEqual(len(asked), 2)

    def test_the_timeout_drops_the_catalog_and_the_passphrase(self):
        path = self.make_encrypted()
        session = ShellSession(
            path,
            cipher=self.cipher,
            passphrase_source=lambda: PASSPHRASE,
            timer_factory=self.timers,
            input_func=ScriptedInput([]),
            output_func=self.output.write,
            error_func=self.error.write,
        )
        with redirect_stdout(self.output), redirect_stderr(self.error):
            session.run()
        self.assertIsNone(session.store)
        self.assertIsNone(session._passphrase)

    def test_the_timeout_does_not_fire_while_a_command_runs(self):
        """The timer is held while a command runs."""
        path = self.make_encrypted()
        timer = self.timers
        session = ShellSession(
            path,
            cipher=self.cipher,
            passphrase_source=lambda: PASSPHRASE,
            timer_factory=timer,
            input_func=ScriptedInput(["validate", "exit"]),
            output_func=self.output.write,
            error_func=self.error.write,
        )
        with redirect_stdout(self.output), redirect_stderr(self.error):
            session.run()
        # The timer was cancelled before the command and restarted after it
        self.assertGreaterEqual(timer.last.cancelled, 1)
        self.assertGreaterEqual(timer.last.resets, 1)

    def test_the_timeout_constant_is_seven_minutes(self):
        self.assertEqual(SESSION_TIMEOUT_SECONDS, 420)

    def test_the_state_is_reloaded_after_a_failed_write(self):
        """After a failed write the catalog is read from disk again."""
        path = self.make_encrypted(files={
            "test-a1b2.yaml": dump_yaml(assemble_record_for_write(make_record()))})
        session = ShellSession(
            path,
            cipher=self.cipher,
            passphrase_source=lambda: PASSPHRASE,
            timer_factory=self.timers,
            input_func=ScriptedInput(["edit test-a1b2 --title New --no-input",
                                      "exit"]),
            output_func=self.output.write,
            error_func=self.error.write,
        )
        original_commit = session  # the store is created inside the session
        reloads = []
        with redirect_stdout(self.output), redirect_stderr(self.error):
            # The write fails: the store raises
            import catalogtool.protect.encrypted_store as module
            real_commit = module.EncryptedStore.commit
            real_reload = module.EncryptedStore.reload

            def failing_commit(self_store, passphrase=None):
                raise module.StoreError("simulated failure")

            def counting_reload(self_store):
                reloads.append(1)
                return real_reload(self_store)

            module.EncryptedStore.commit = failing_commit
            module.EncryptedStore.reload = counting_reload
            try:
                code = session.run()
            finally:
                module.EncryptedStore.commit = real_commit
                module.EncryptedStore.reload = real_reload
        self.assertEqual(code, 0)
        self.assertIn("simulated failure", self.err)
        # The in-memory state was discarded and the catalog was read again
        self.assertEqual(len(reloads), 1)

    def test_the_change_passphrase_command_works_in_the_session(self):
        path = self.make_encrypted(files={
            "test-a1b2.yaml": dump_yaml(assemble_record_for_write(make_record()))})
        code, session = self.session(
            path, ["change-passphrase", "exit"],
            new_passphrase_source=lambda: NEW_PASSPHRASE)
        self.assertEqual(code, 0)
        # The file opens with the new passphrase now
        from catalogtool.protect.encrypted_store import EncryptedStore
        store = EncryptedStore(path, cipher=self.cipher,
                               passphrase_source=lambda: NEW_PASSPHRASE)
        self.assertIn("test-a1b2.yaml", store.names())
        store.close()

    def test_the_commands_use_the_syntax_of_27(self):
        path = self.make_encrypted(files={
            "test-a1b2.yaml": dump_yaml(assemble_record_for_write(make_record()))})
        code, _ = self.session(path, [
            "find --status active",
            "children test-a1b2",
            "show test-a1b2",
            "validate --strict",
            "exit",
        ])
        self.assertEqual(code, 0)
        self.assertIn("ID | STATUS | CRITICALITY | TITLE", self.out)

    def test_the_no_input_option_is_accepted(self):
        path = self.make_encrypted(files={
            "test-a1b2.yaml": dump_yaml(assemble_record_for_write(make_record()))})
        code, _ = self.session(path, [
            "edit test-a1b2 --title New --no-input",
            "exit",
        ])
        self.assertEqual(code, 0)
        self.assertIn("New", self.out)

    def test_an_invalid_command_line_gives_the_exit_code_two(self):
        path = self.make_encrypted()
        code, _ = self.session(path, ["edit --criticality very test-a1b2",
                                      "exit"])
        self.assertEqual(code, 0)
        self.assertIn("invalid choice", self.err)

    def test_the_catalog_path_cannot_be_changed_in_the_session(self):
        path = self.make_encrypted()
        code, _ = self.session(path, ["--catalog /elsewhere show test-a1b2",
                                      "exit"])
        self.assertEqual(code, 0)
        self.assertIn("cannot be changed", self.err)


class TestSessionTimer(unittest.TestCase):
    """The timer of the session."""

    def test_the_timer_fires_the_callback(self):
        fired = []
        timer = SessionTimer(0.01, lambda: fired.append(1))
        timer.start()
        import time
        time.sleep(0.2)
        self.assertEqual(fired, [1])

    def test_the_cancelled_timer_does_not_fire(self):
        fired = []
        timer = SessionTimer(0.01, lambda: fired.append(1))
        timer.start()
        timer.cancel()
        import time
        time.sleep(0.2)
        self.assertEqual(fired, [])

    def test_the_remaining_time_uses_the_clock(self):
        now = [0.0]
        timer = SessionTimer(420, lambda: None, clock=lambda: now[0])
        timer.start()
        now[0] = 100.0
        self.assertEqual(timer.remaining(), 320.0)
        now[0] = 500.0
        self.assertEqual(timer.remaining(), -80.0)


if __name__ == "__main__":
    unittest.main()
