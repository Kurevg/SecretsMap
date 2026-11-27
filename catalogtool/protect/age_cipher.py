# SPDX-License-Identifier: GPL-3.0-only
"""
The age cipher (SPEC 3.2, 3.7).

This is the only file that imports pyrage. The import is lazy (inside the
functions), so the plain-folder mode and the whole test suite work without
pyrage installed.
"""
from .cipher import AGE_MAGIC, DecryptionError


class AgeCipher:
    """The age cipher in the passphrase mode (scrypt) through pyrage."""

    # The header of the binary age format (3.4)
    magic = AGE_MAGIC

    def encrypt(self, data: bytes, passphrase: str) -> bytes:
        """Encrypt the data with the passphrase."""
        import pyrage
        try:
            return pyrage.passphrase.encrypt(data, passphrase)
        except Exception as error:
            # The message never contains the passphrase or the content.
            raise DecryptionError("The encryption failed") from error

    def decrypt(self, data: bytes, passphrase: str) -> bytes:
        """Decrypt the data with the passphrase."""
        import pyrage
        try:
            return pyrage.passphrase.decrypt(data, passphrase)
        except Exception as error:
            # Every failure of pyrage becomes a DecryptionError. The
            # message never contains the passphrase or the content.
            raise DecryptionError("The decryption failed") from error


__all__ = [
    "AgeCipher",
]
