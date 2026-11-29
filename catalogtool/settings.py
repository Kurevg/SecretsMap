# SPDX-License-Identifier: GPL-3.0-only
"""
All the tunable constants of the tool (SPEC 4.4).

They are plain module-level constants. They are not read from .env, from
the environment or from the command line. If a value is ever made
configurable, only this file changes.

This module imports nothing.
"""

# The inactivity timeout of a session: 7 minutes (SPEC 3.10)
SESSION_TIMEOUT_SECONDS = 420

# The hard minimum of the passphrase: 20 characters (SPEC 3.5)
PASSPHRASE_MIN_LENGTH = 20

# The recommended number of words of the passphrase (SPEC 3.5, a warning)
PASSPHRASE_WARN_WORDS = 6

# The limits of the check A08 (SPEC 4.8); None means no limit
A08_MAX_DEPENDENTS = {"critical": 10, "useful": 20, "trivial": None}

# The folder of the exported graph (SPEC 4.10)
EXPORT_DIR_NAME = "Obsidian_chart"

# The marker file of the exported graph (SPEC 4.10, 4.11)
EXPORT_MARKER_NAME = ".catalog-graph"

# The folder of the shell form of decrypt-catalog (SPEC 4.12)
DECRYPT_DIR_NAME = "Catalog_decrypted"


__all__ = [
    "SESSION_TIMEOUT_SECONDS",
    "PASSPHRASE_MIN_LENGTH",
    "PASSPHRASE_WARN_WORDS",
    "A08_MAX_DEPENDENTS",
    "EXPORT_DIR_NAME",
    "EXPORT_MARKER_NAME",
    "DECRYPT_DIR_NAME",
]
