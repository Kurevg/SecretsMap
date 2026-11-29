# SPDX-License-Identifier: GPL-3.0-only
"""
Test set 2 of 3.13: the passphrase rules of 3.5.
"""
import io
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout

from catalogtool.protect import passphrase as passphrase_module
from catalogtool.protect.passphrase import (
    MINIMUM_LENGTH,
    PassphraseError,
    check_passphrase_strength,
    confirm_passphrase,
    count_words,
    default_prompt,
    get_existing_passphrase,
    get_new_passphrase,
    get_passphrase,
)


LONG_PASSPHRASE = "correct horse battery staple and more words"


class ScriptedPrompt:
    """A prompt function that returns the given values in order."""

    def __init__(self, values):
        self.values = list(values)
        self.prompts = []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        if not self.values:
            raise EOFError("no more values")
        return self.values.pop(0)


class TestPassphraseRules(unittest.TestCase):
    """The rules of 3.5."""

    def test_the_minimum_is_twenty_characters(self):
        self.assertEqual(MINIMUM_LENGTH, 20)

    def test_a_short_passphrase_is_asked_again(self):
        prompt = ScriptedPrompt(["short", LONG_PASSPHRASE])
        result = get_passphrase("Passphrase: ", prompt)
        self.assertEqual(result, LONG_PASSPHRASE)
        self.assertEqual(len(prompt.prompts), 2)

    def test_a_passphrase_of_exactly_twenty_characters_is_accepted(self):
        value = "a" * 20
        prompt = ScriptedPrompt([value])
        self.assertEqual(get_passphrase("Passphrase: ", prompt), value)

    def test_the_two_entries_must_match(self):
        prompt = ScriptedPrompt([LONG_PASSPHRASE, "another long passphrase here",
                                 LONG_PASSPHRASE, LONG_PASSPHRASE])
        result = get_new_passphrase(prompt)
        self.assertEqual(result, LONG_PASSPHRASE)

    def test_the_passphrase_is_not_trimmed(self):
        value = "  " + LONG_PASSPHRASE + "  "
        prompt = ScriptedPrompt([value])
        self.assertEqual(get_passphrase("Passphrase: ", prompt), value)

    def test_the_passphrase_is_not_normalized(self):
        value = "ПРАВИЛЬНАЯ ЛОШАДЬ БАТАРЕЯ СКОРЕЕ И ЕЩЁ СЛОВА"
        prompt = ScriptedPrompt([value])
        self.assertEqual(get_passphrase("Passphrase: ", prompt), value)

    def test_the_number_of_attempts_is_not_limited(self):
        prompt = ScriptedPrompt(["x"] * 5 + [LONG_PASSPHRASE])
        self.assertEqual(get_passphrase("Passphrase: ", prompt), LONG_PASSPHRASE)

    def test_no_input_gives_an_error(self):
        def failing(prompt):
            raise EOFError()
        with self.assertRaises(PassphraseError):
            get_passphrase("Passphrase: ", failing)

    def test_an_interrupt_gives_an_error(self):
        def failing(prompt):
            raise KeyboardInterrupt()
        with self.assertRaises(PassphraseError):
            get_passphrase("Passphrase: ", failing)


class TestPassphraseWarnings(unittest.TestCase):
    """The three warnings of 3.5 (they never refuse the passphrase)."""

    def test_fewer_than_six_words_warns(self):
        value = "one two three four five six seven"  # 7 words
        self.assertEqual(check_passphrase_strength(value), [])
        value = "one two three four five"  # 5 words
        warnings = check_passphrase_strength(value)
        self.assertEqual(len(warnings), 1)
        self.assertIn("6 words", warnings[0])

    def test_the_word_count_uses_the_space_and_the_hyphen(self):
        self.assertEqual(count_words("one two three four five six"), 6)
        self.assertEqual(count_words("one-two three four five six"), 6)
        self.assertEqual(count_words("one-two-three"), 3)

    def test_non_ascii_warns(self):
        warnings = check_passphrase_strength("привет мир как дела сегодня тут")
        self.assertEqual(len(warnings), 1)
        self.assertIn("non-ASCII", warnings[0])

    def test_the_whitespace_at_the_ends_warns(self):
        warnings = check_passphrase_strength(" " + LONG_PASSPHRASE)
        self.assertEqual(len(warnings), 1)
        self.assertIn("whitespace", warnings[0])

    def test_a_passphrase_with_several_problems_gives_several_warnings(self):
        warnings = check_passphrase_strength(" привет ")
        self.assertEqual(len(warnings), 3)

    def test_the_warnings_do_not_refuse_the_passphrase(self):
        value = " привет мир это длинная фраза "
        prompt = ScriptedPrompt([value])
        error = io.StringIO()
        with redirect_stderr(error):
            result = get_passphrase("Passphrase: ", prompt)
        self.assertEqual(result, value)
        self.assertIn("Warning", error.getvalue())

    def test_the_warning_text_never_contains_the_passphrase(self):
        value = "секрет-пароль-очень-нехорошо-слово"
        prompt = ScriptedPrompt([value])
        error = io.StringIO()
        with redirect_stderr(error):
            get_passphrase("Passphrase: ", prompt)
        self.assertNotIn(value, error.getvalue())

    def test_the_mismatch_message_does_not_contain_the_passphrase(self):
        first = "the first long passphrase here"
        second = "the second long passphrase here"
        prompt = ScriptedPrompt([first, second, first, first])
        error = io.StringIO()
        with redirect_stderr(error):
            get_new_passphrase(prompt)
        self.assertNotIn(first, error.getvalue())
        self.assertNotIn(second, error.getvalue())

    def test_the_short_passphrase_message_does_not_contain_it(self):
        value = "short"
        prompt = ScriptedPrompt([value, LONG_PASSPHRASE])
        error = io.StringIO()
        with redirect_stderr(error):
            get_passphrase("Passphrase: ", prompt)
        self.assertNotIn(value, error.getvalue())


class TestNoTerminal(unittest.TestCase):
    """Without a terminal the passphrase cannot be asked (exit code 1)."""

    def test_the_default_prompt_without_a_terminal_raises(self):
        original = sys.stdin
        sys.stdin = io.StringIO("")  # not a terminal
        try:
            with self.assertRaises(PassphraseError):
                default_prompt("Passphrase: ")
        finally:
            sys.stdin = original

    def test_the_default_prompt_without_a_terminal_refuses_the_passphrase(self):
        original = sys.stdin
        sys.stdin = io.StringIO("")
        try:
            with self.assertRaises(PassphraseError):
                get_existing_passphrase()
        finally:
            sys.stdin = original

    def test_the_default_prompt_uses_getpass(self):
        """With a terminal the prompt is asked through getpass (no echo)."""
        calls = []

        class FakeStdin:
            def isatty(self):
                return True

            def __bool__(self):
                return True

        def fake_getpass(prompt):
            calls.append(prompt)
            return LONG_PASSPHRASE

        original_stdin = sys.stdin
        original_getpass = passphrase_module.getpass.getpass
        sys.stdin = FakeStdin()
        passphrase_module.getpass.getpass = fake_getpass
        try:
            self.assertEqual(get_existing_passphrase(), LONG_PASSPHRASE)
        finally:
            sys.stdin = original_stdin
            passphrase_module.getpass.getpass = original_getpass
        self.assertEqual(len(calls), 1)

    def test_the_output_of_the_passphrase_is_empty(self):
        """Nothing is printed to stdout by the passphrase request."""
        prompt = ScriptedPrompt([LONG_PASSPHRASE])
        output = io.StringIO()
        with redirect_stdout(output):
            get_existing_passphrase(prompt)
        self.assertEqual(output.getvalue(), "")


class TestConfirmPassphrase(unittest.TestCase):
    """The repeated passphrase of a session (SPEC 4.12)."""

    def test_the_right_passphrase_is_accepted(self):
        prompt = ScriptedPrompt([LONG_PASSPHRASE])
        self.assertTrue(confirm_passphrase(LONG_PASSPHRASE, "Passphrase: ", prompt))
        self.assertEqual(len(prompt.prompts), 1)

    def test_a_wrong_passphrase_is_refused(self):
        prompt = ScriptedPrompt(["a wrong passphrase here"])
        self.assertFalse(confirm_passphrase(LONG_PASSPHRASE, "Passphrase: ", prompt))

    def test_the_passphrase_is_asked_without_a_confirmation_word(self):
        prompt = ScriptedPrompt([LONG_PASSPHRASE])
        confirm_passphrase(LONG_PASSPHRASE, "Passphrase: ", prompt)
        # Only one question: the confirmation word is not asked
        self.assertEqual(len(prompt.prompts), 1)

    def test_without_a_terminal_the_passphrase_is_refused(self):
        original = sys.stdin
        sys.stdin = io.StringIO("")  # not a terminal
        try:
            self.assertFalse(confirm_passphrase(LONG_PASSPHRASE))
        finally:
            sys.stdin = original

    def test_without_a_passphrase_in_memory_it_is_refused(self):
        prompt = ScriptedPrompt([LONG_PASSPHRASE])
        self.assertFalse(confirm_passphrase(None, "Passphrase: ", prompt))
        self.assertEqual(prompt.prompts, [])

    def test_the_passphrase_is_never_printed(self):
        """The passphrase never appears in the output or in a message."""
        prompt = ScriptedPrompt([LONG_PASSPHRASE])
        output = io.StringIO()
        error = io.StringIO()
        with redirect_stdout(output), redirect_stderr(error):
            result = confirm_passphrase(LONG_PASSPHRASE, "Passphrase: ", prompt)
        self.assertTrue(result)
        self.assertNotIn(LONG_PASSPHRASE, output.getvalue())
        self.assertNotIn(LONG_PASSPHRASE, error.getvalue())

    def test_the_wrong_passphrase_is_never_printed(self):
        wrong = "a wrong passphrase here"
        prompt = ScriptedPrompt([wrong])
        output = io.StringIO()
        error = io.StringIO()
        with redirect_stdout(output), redirect_stderr(error):
            result = confirm_passphrase(LONG_PASSPHRASE, "Passphrase: ", prompt)
        self.assertFalse(result)
        self.assertNotIn(wrong, output.getvalue())
        self.assertNotIn(wrong, error.getvalue())
        self.assertNotIn(LONG_PASSPHRASE, error.getvalue())

    def test_the_comparison_is_in_constant_time(self):
        """The comparison uses hmac.compare_digest."""
        import hmac
        calls = []
        real = hmac.compare_digest

        def spy(first, second):
            calls.append((first, second))
            return real(first, second)

        original = passphrase_module.hmac.compare_digest
        passphrase_module.hmac.compare_digest = spy
        try:
            prompt = ScriptedPrompt([LONG_PASSPHRASE])
            self.assertTrue(confirm_passphrase(LONG_PASSPHRASE, "Passphrase: ", prompt))
        finally:
            passphrase_module.hmac.compare_digest = original
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
