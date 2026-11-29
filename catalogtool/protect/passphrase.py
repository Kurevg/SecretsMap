# SPDX-License-Identifier: GPL-3.0-only
"""
Requesting the passphrase (SPEC 3.5).

The passphrase is asked only interactively, with getpass (no echo). It is
never taken from the arguments, the environment, a file or the standard
input. The prompt function is injectable so that the tests do not need a
terminal.
"""
import getpass
import hmac
import sys
from typing import Callable, List, Optional

from .. import settings
from ..settings import PASSPHRASE_MIN_LENGTH


# The hard minimum of 3.5: a shorter passphrase is rejected and asked again
# (the value lives in settings.py, 4.4)
MINIMUM_LENGTH = PASSPHRASE_MIN_LENGTH

# The prompt of the passphrase (English)
PROMPT_EXISTING = "Passphrase: "
PROMPT_NEW = "New passphrase: "
PROMPT_REPEAT = "Repeat the passphrase: "

# The prompt of the repeated passphrase of a session (SPEC 4.12): the
# passphrase is asked again, without a confirmation word
PROMPT_REENTRY = "Repeat the passphrase: "

# The three warnings of 3.5 (they never refuse the passphrase)


def _few_words_warning() -> str:
    """
    The text of the warning about the number of words. The threshold is
    read from settings.py (4.4) at the moment of the warning.
    """
    words = settings.PASSPHRASE_WARN_WORDS
    return (f"the passphrase has fewer than {words} words "
            f"({words} or more are recommended)")


WARNING_FEW_WORDS = _few_words_warning()
WARNING_NON_ASCII = ("the passphrase contains non-ASCII characters "
                      "(ASCII is recommended, so that the phrase does not "
                      "depend on keyboard layouts and Unicode forms)")
WARNING_WHITESPACE = ("the passphrase has leading or trailing whitespace")


class PassphraseError(Exception):
    """The passphrase could not be obtained (no terminal, interrupted)."""
    pass


def count_words(text: str) -> int:
    """
    Count the words of a passphrase (the separators are the space and the
    hyphen).
    """
    words = []
    for part in text.split():
        words.extend(part.split("-"))
    return len([word for word in words if word])


def check_passphrase_strength(passphrase: str) -> List[str]:
    """
    The warnings of 3.5. They never refuse the passphrase.
    Returns the list of the warning texts (empty when there is no warning).
    """
    warnings = []
    if count_words(passphrase) < settings.PASSPHRASE_WARN_WORDS:
        warnings.append(_few_words_warning())
    if any(ord(character) > 127 for character in passphrase):
        warnings.append(WARNING_NON_ASCII)
    if passphrase != passphrase.strip():
        warnings.append(WARNING_WHITESPACE)
    return warnings


def default_prompt(prompt: str) -> str:
    """
    Ask for a line without echo (getpass).
    Without a terminal the passphrase cannot be asked: the error is raised
    and the caller exits with the code 1.
    """
    try:
        interactive = bool(sys.stdin) and sys.stdin.isatty()
    except (AttributeError, ValueError):
        interactive = False
    if not interactive:
        raise PassphraseError("no terminal available for the passphrase")
    try:
        return getpass.getpass(prompt)
    except (EOFError, KeyboardInterrupt):
        raise PassphraseError("the passphrase was not entered")


def _ask(prompt_func: Callable[[str], str], prompt: str) -> str:
    """Ask one line through the prompt function."""
    try:
        value = prompt_func(prompt)
    except PassphraseError:
        raise
    except (EOFError, KeyboardInterrupt):
        raise PassphraseError("the passphrase was not entered")
    if value is None:
        raise PassphraseError("the passphrase was not entered")
    return value


def get_passphrase(
    prompt: str = PROMPT_EXISTING,
    input_func: Optional[Callable[[str], str]] = None,
    confirm: bool = False,
    min_length: Optional[int] = None,
) -> str:
    """
    Ask for the passphrase (3.5).

    The passphrase is not normalized and not trimmed. A passphrase shorter
    than min_length is rejected and asked again; the two entries must match
    when confirm is true. The number of attempts is not limited.

    Without min_length the hard minimum of settings.py is used (4.4).
    """
    prompt_func = input_func if input_func is not None else default_prompt
    if min_length is None:
        min_length = settings.PASSPHRASE_MIN_LENGTH

    while True:
        passphrase = _ask(prompt_func, prompt)

        if len(passphrase) < min_length:
            print(f"The passphrase must be at least {min_length} characters long.",
                  file=sys.stderr)
            continue

        for warning in check_passphrase_strength(passphrase):
            print(f"Warning: {warning}", file=sys.stderr)

        if confirm:
            repeated = _ask(prompt_func, PROMPT_REPEAT)
            if passphrase != repeated:
                print("The two entries do not match.", file=sys.stderr)
                continue

        return passphrase


def get_new_passphrase(
    input_func: Optional[Callable[[str], str]] = None,
) -> str:
    """Ask for a new passphrase (entered twice, the entries must match)."""
    return get_passphrase(PROMPT_NEW, input_func=input_func, confirm=True)


def get_existing_passphrase(
    input_func: Optional[Callable[[str], str]] = None,
) -> str:
    """Ask for the passphrase of an existing catalog."""
    return get_passphrase(PROMPT_EXISTING, input_func=input_func, confirm=False)


def confirm_passphrase(
    passphrase: Optional[str],
    prompt: str = PROMPT_REENTRY,
    input_func: Optional[Callable[[str], str]] = None,
) -> bool:
    """
    Ask for the passphrase again and compare it in constant time with the
    one held in memory (SPEC 4.12, the re-entry of the passphrase).

    The passphrase is asked through getpass (no echo) by default; the
    source is injectable for the tests. The comparison uses
    hmac.compare_digest, so the time it takes does not depend on the
    contents.

    The result is True when the two passphrases are equal. The passphrase
    is never printed and never returned. Without a terminal (and without a
    passphrase in memory) the result is False: the caller refuses the
    command.
    """
    if not passphrase:
        # There is nothing to compare with: the passphrase is refused.
        return False
    prompt_func = input_func if input_func is not None else default_prompt
    try:
        repeated = _ask(prompt_func, prompt)
    except PassphraseError:
        # No terminal, an interrupt or an empty answer: refused.
        return False
    try:
        return hmac.compare_digest(repeated.encode("utf-8"),
                                   passphrase.encode("utf-8"))
    except (AttributeError, TypeError, UnicodeError):
        return False


__all__ = [
    "MINIMUM_LENGTH",
    "PROMPT_EXISTING",
    "PROMPT_NEW",
    "PROMPT_REPEAT",
    "PROMPT_REENTRY",
    "WARNING_FEW_WORDS",
    "WARNING_NON_ASCII",
    "WARNING_WHITESPACE",
    "PassphraseError",
    "count_words",
    "check_passphrase_strength",
    "default_prompt",
    "get_passphrase",
    "get_new_passphrase",
    "get_existing_passphrase",
    "confirm_passphrase",
]
