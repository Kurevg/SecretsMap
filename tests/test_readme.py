# SPDX-License-Identifier: GPL-3.0-only
"""
The documentation checks of the README (SPEC 4.15).

The README is the only documentation of the tool, so the warnings that
protect the user must not disappear silently. The tests below check the
presence of the key warnings and of every command of stage 3.
"""

import os
import unittest


README = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "README.md")


def read_readme():
    with open(README, "r", encoding="utf-8") as handle:
        return handle.read()


class ReadmeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = read_readme()
        cls.lower = cls.text.lower()

    def assert_contains(self, needle):
        self.assertIn(needle, self.text, "the README does not mention %r" % (needle,))

    # --- the commands of stage 3 -------------------------------------

    def test_the_new_commands_are_documented(self):
        for name in ("report", "audit", "export-graph", "shell"):
            self.assert_contains(name)

    def test_the_new_options_are_documented(self):
        for name in ("--details", "--strict", "--clean", "--yes"):
            self.assert_contains(name)

    def test_every_report_name_is_documented(self):
        for name in ("count", "created", "auth-methods", "recovery", "vaults", "sms", "phones"):
            self.assert_contains(name)

    # --- the warnings ------------------------------------------------

    def test_the_plaintext_warning_of_the_export(self):
        self.assertIn("export-graph", self.text)
        self.assertIn("plaintext", self.lower)
        # the map of all the accounts
        self.assertIn("map of all", self.lower)
        # the synchronized folder
        self.assertIn("synchronized folder", self.lower)

    def test_the_android_caution_of_the_export(self):
        self.assertIn("Android", self.text)

    def test_the_best_effort_warning_of_clean(self):
        self.assertIn("--clean", self.text)
        self.assertIn("best-effort", self.lower)
        self.assertIn("SSD", self.text)
        self.assertIn("flash", self.lower)
        self.assertIn("journaling", self.lower)
        self.assertIn("copy-on-write", self.lower)
        # the cache of Obsidian and the synchronization tools are not touched
        self.assertIn("cache", self.lower)
        self.assertIn("synchronization tools", self.lower)

    def test_the_meaning_of_created(self):
        self.assertIn("created", self.text)
        self.assertIn("date of the record in the catalog", self.lower)

    def test_the_checks_a01_to_a08_are_documented(self):
        for code in ("A01", "A02", "A03", "A04", "A05", "A06", "A07", "A08"):
            self.assert_contains(code)

    def test_the_note_about_the_alternatives_of_a02(self):
        self.assertIn("A02", self.text)
        self.assertIn("alternative", self.lower)
        self.assertIn("by design", self.lower)

    def test_the_note_about_the_graph_colors(self):
        self.assertIn("Obsidian", self.text)
        self.assertIn("colors", self.lower)
        self.assertIn(".obsidian", self.text)

    def test_the_settings_are_documented(self):
        self.assertIn("settings.py", self.text)
        for name in (
            "SESSION_TIMEOUT_SECONDS",
            "PASSPHRASE_MIN_LENGTH",
            "PASSPHRASE_WARN_WORDS",
            "A08_MAX_DEPENDENTS",
            "EXPORT_DIR_NAME",
            "EXPORT_MARKER_NAME",
            "DECRYPT_DIR_NAME",
        ):
            self.assert_contains(name)

    def test_the_shell_amendment_is_documented(self):
        self.assertIn("shell", self.text)
        self.assertIn("compare_digest", self.text)
        self.assertIn("Catalog_decrypted", self.text)


if __name__ == "__main__":
    unittest.main()
