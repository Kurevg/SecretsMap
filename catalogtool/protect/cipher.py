# SPDX-License-Identifier: GPL-3.0-only
"""
Cipher interface for encrypted catalog (SPEC 3.7).
"""
from typing import Protocol


class DecryptionError(Exception):
    """Raised when decryption fails (wrong passphrase or damaged file)."""
    pass


class Cipher(Protocol):
    """Cipher interface."""
    
    # The magic header bytes that identify an age-encrypted file
    magic: bytes
    
    def encrypt(self, data: bytes, passphrase: str) -> bytes:
        """Encrypt data with passphrase."""
        ...
    
    def decrypt(self, data: bytes, passphrase: str) -> bytes:
        """Decrypt data with passphrase. Raises DecryptionError on failure."""
        ...


# The age file header (SPEC 3.4)
AGE_MAGIC = b"age-encryption.org/v1"


class SubstituteCipher:
    """
    Fast substitute cipher for testing (reversible toy transformation).
    Has the same magic header as age.

    The transformation is a repeating-key XOR over the payload plus a short
    keyed checksum of the plaintext. The checksum makes a wrong passphrase
    detectable: the decryption raises DecryptionError instead of returning
    garbage. It is NOT a cipher of any strength; it is a test double that
    keeps the tests fast.
    """
    magic = AGE_MAGIC
    
    # The header of the toy format: magic, newline, marker, checksum
    MARKER = b"SC1"
    CHECKSUM_LENGTH = 16
    
    def encrypt(self, data: bytes, passphrase: str) -> bytes:
        key = self._derive_key(passphrase)
        payload = self._xor(data, key)
        checksum = self._checksum(data, key)
        return self.magic + b"\n" + self.MARKER + checksum + payload
    
    def decrypt(self, data: bytes, passphrase: str) -> bytes:
        prefix = self.magic + b"\n" + self.MARKER
        if not data.startswith(prefix):
            raise DecryptionError("Decryption failed")
        key = self._derive_key(passphrase)
        offset = len(prefix)
        checksum = data[offset:offset + self.CHECKSUM_LENGTH]
        payload = data[offset + self.CHECKSUM_LENGTH:]
        plain = self._xor(payload, key)
        if not self._constant_time_equal(checksum, self._checksum(plain, key)):
            # A wrong passphrase or a damaged file: the two are not distinguished
            raise DecryptionError("Decryption failed")
        return plain
    
    @staticmethod
    def _xor(data: bytes, key: bytes) -> bytes:
        """The repeating-key XOR of the data."""
        result = bytearray(len(data))
        key_length = len(key)
        for index, byte in enumerate(data):
            result[index] = byte ^ key[index % key_length]
        return bytes(result)
    
    @staticmethod
    def _checksum(data: bytes, key: bytes) -> bytes:
        """The keyed checksum of the plaintext."""
        import hashlib
        digest = hashlib.sha256(key + data).digest()
        return digest[:SubstituteCipher.CHECKSUM_LENGTH]
    
    @staticmethod
    def _constant_time_equal(left: bytes, right: bytes) -> bool:
        """Compare two byte strings without an early exit."""
        if len(left) != len(right):
            return False
        difference = 0
        for a, b in zip(left, right):
            difference |= a ^ b
        return difference == 0
    
    @staticmethod
    def _derive_key(passphrase: str) -> bytes:
        # Simple deterministic key derivation for testing
        import hashlib
        return hashlib.sha256(passphrase.encode("utf-8")).digest()


__all__ = [
    "DecryptionError",
    "Cipher",
    "AGE_MAGIC",
    "SubstituteCipher",
]