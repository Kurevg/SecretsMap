# SPDX-License-Identifier: GPL-3.0-only
"""
Test set 1 of 4.14: the constants of settings.py (SPEC 4.4).
"""
import ast
import io
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

from catalogtool import settings
from catalogtool.protect import session as session_module
from catalogtool.protect.passphrase import get_passphrase
from catalogtool.protect.session import ShellSession


SCRIPTS_DIR = Path(__file__).resolve().parent.parent
SETTINGS_FILE = SCRIPTS_DIR / "catalogtool" / "settings.py"


class TestSettingsConstants(unittest.TestCase):
    """The constants exist with the values of 4.4."""

    def test_the_session_timeout(self):
        self.assertEqual(settings.SESSION_TIMEOUT_SECONDS, 420)

    def test_the_passphrase_minimum_length(self):
        self.assertEqual(settings.PASSPHRASE_MIN_LENGTH, 20)

    def test_the_passphrase_word_warning(self):
        self.assertEqual(settings.PASSPHRASE_WARN_WORDS, 6)

    def test_the_limits_of_a08(self):
        self.assertEqual(settings.A08_MAX_DEPENDENTS,
                         {"critical": 10, "useful": 20, "trivial": None})

    def test_the_name_of_the_export_folder(self):
        self.assertEqual(settings.EXPORT_DIR_NAME, "Obsidian_chart")

    def test_the_name_of_the_export_marker(self):
        self.assertEqual(settings.EXPORT_MARKER_NAME, ".catalog-graph")

    def test_the_name_of_the_decrypt_folder(self):
        self.assertEqual(settings.DECRYPT_DIR_NAME, "Catalog_decrypted")


class TestTheConstantsAreUsed(unittest.TestCase):
    """
    The timer and the passphrase rules take their values from settings.py:
    the constant is substituted to prove that it is used (4.4).
    """

    def test_the_timer_takes_its_timeout_from_settings(self):
        """The timer of the session uses settings.SESSION_TIMEOUT_SECONDS."""
        timeouts = []

        class FakeTimer:
            def __init__(self, timeout, callback):
                timeouts.append(timeout)

            def start(self):
                pass

            def cancel(self):
                pass

            def reset(self):
                pass

        original = settings.SESSION_TIMEOUT_SECONDS
        settings.SESSION_TIMEOUT_SECONDS = 123
        try:
            with tempfile.TemporaryDirectory() as folder:
                session = ShellSession(
                    Path(folder),
                    passphrase_source=lambda: "x" * 30,
                    timer_factory=FakeTimer,
                    input_func=lambda prompt: "exit",
                )
                session.run()
        finally:
            settings.SESSION_TIMEOUT_SECONDS = original
        self.assertEqual(timeouts, [123])

    def test_the_session_timeout_is_importable_from_the_session_module(self):
        """SESSION_TIMEOUT_SECONDS stays importable from protect/session.py."""
        self.assertEqual(session_module.SESSION_TIMEOUT_SECONDS, 420)
        self.assertEqual(session_module.SESSION_TIMEOUT_SECONDS,
                         settings.SESSION_TIMEOUT_SECONDS)

    def test_the_passphrase_minimum_comes_from_settings(self):
        """The minimum length of the passphrase comes from settings.py."""
        original = settings.PASSPHRASE_MIN_LENGTH
        settings.PASSPHRASE_MIN_LENGTH = 30
        try:
            values = ["a" * 20, "b" * 30]
            error = io.StringIO()
            with redirect_stderr(error):
                result = get_passphrase("Passphrase: ",
                                        lambda prompt: values.pop(0))
        finally:
            settings.PASSPHRASE_MIN_LENGTH = original
        self.assertEqual(result, "b" * 30)
        self.assertIn("at least 30 characters", error.getvalue())

    def test_the_word_warning_comes_from_settings(self):
        """The threshold of the word warning comes from settings.py."""
        from catalogtool.protect.passphrase import check_passphrase_strength

        original = settings.PASSPHRASE_WARN_WORDS
        settings.PASSPHRASE_WARN_WORDS = 3
        try:
            warnings = check_passphrase_strength("one two")
        finally:
            settings.PASSPHRASE_WARN_WORDS = original
        self.assertEqual(len(warnings), 1)
        self.assertIn("3 words", warnings[0])


class TestSettingsModule(unittest.TestCase):
    """settings.py imports nothing (4.4)."""

    def test_the_settings_module_exists(self):
        self.assertTrue(SETTINGS_FILE.exists())

    def test_the_settings_module_imports_nothing(self):
        tree = ast.parse(SETTINGS_FILE.read_text(encoding="utf-8"),
                         filename=str(SETTINGS_FILE))
        for node in ast.walk(tree):
            with self.subTest(node=type(node).__name__):
                self.assertNotIsInstance(node, ast.Import)
                self.assertNotIsInstance(node, ast.ImportFrom)

    def test_the_settings_module_has_no_calls(self):
        """Only plain constants: no call, no comprehension."""
        tree = ast.parse(SETTINGS_FILE.read_text(encoding="utf-8"),
                         filename=str(SETTINGS_FILE))
        for node in ast.walk(tree):
            with self.subTest(node=type(node).__name__):
                self.assertNotIsInstance(node, ast.Call)


if __name__ == "__main__":
    unittest.main()
