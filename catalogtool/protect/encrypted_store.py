# SPDX-License-Identifier: GPL-3.0-only
"""
EncryptedStore (SPEC 3.7 and 3.8).

The whole catalog is read into memory on open; write() and delete() change
the memory only; commit() writes to disk following the four steps of 3.8;
close() drops the catalog, the raw bytes and the passphrase from memory.
"""
import os
from pathlib import Path
from typing import Dict, List, Optional

from .cipher import AGE_MAGIC, DecryptionError
from .container import ContainerError, decode_container, encode_container
from .passphrase import PassphraseError, get_existing_passphrase
from ..store import StoreError

# The error texts of 3.4 and 3.5 (the wording is fixed by the specification)
ERROR_NOT_ENCRYPTED = "not an encrypted catalog"
ERROR_WRONG_PASSPHRASE = "wrong passphrase or damaged file"


class EncryptedStore:
    """
    The encrypted store of the catalog.

    On open the whole file is read, decrypted and checked. The bytes that
    were read and successfully decrypted are kept: they are the bytes of the
    previous generation (3.8, step 3).
    """

    def __init__(
        self,
        path: Path,
        cipher=None,
        passphrase_source=None,
    ):
        self._path = Path(path)
        self._cipher = cipher if cipher is not None else self._default_cipher()
        self._passphrase_source = (
            passphrase_source if passphrase_source is not None
            else get_existing_passphrase
        )

        # The in-memory state
        self._files: Dict[str, str] = {}
        self._raw_bytes: Optional[bytes] = None
        self._passphrase: Optional[str] = None
        self._prev_written_this_session = False
        self._closed = False

        self._open()

    # --- opening -----------------------------------------------------------

    @staticmethod
    def _default_cipher():
        """The cipher of the tool (age through pyrage)."""
        from .age_cipher import AgeCipher
        return AgeCipher()

    def _open(self) -> None:
        """Read the file, check the header, decrypt and decode it."""
        if not self._path.exists():
            raise StoreError(f"Catalog file does not exist: {self._path}")
        if not self._path.is_file():
            raise StoreError(f"Catalog path is not a file: {self._path}")

        try:
            with open(self._path, "rb") as handle:
                raw = handle.read()
        except OSError as error:
            raise StoreError(f"Failed to read the catalog file: {error}") from error

        # The header is checked before the passphrase is asked (3.4)
        magic = getattr(self._cipher, "magic", AGE_MAGIC)
        if not raw.startswith(magic + b"\n"):
            raise StoreError(ERROR_NOT_ENCRYPTED)

        try:
            self._passphrase = self._passphrase_source()
        except PassphraseError as error:
            raise StoreError(str(error)) from error

        try:
            decrypted = self._cipher.decrypt(raw, self._passphrase)
        except DecryptionError as error:
            raise StoreError(ERROR_WRONG_PASSPHRASE) from error

        try:
            self._files = decode_container(decrypted)
        except ContainerError as error:
            raise StoreError(ERROR_WRONG_PASSPHRASE) from error

        # The bytes that were read and successfully decrypted
        self._raw_bytes = raw

    # --- the interface of the store ---------------------------------------

    def names(self) -> List[str]:
        """The names of the record files of the catalog."""
        self._check_open()
        return list(self._files.keys())

    def read(self, name: str) -> str:
        """The content of a record file."""
        self._check_open()
        if name not in self._files:
            raise StoreError(f"File not found: {name}")
        return self._files[name]

    def write(self, name: str, text: str) -> None:
        """Write a record file (the memory only, until commit())."""
        self._check_open()
        self._files[name] = text

    def delete(self, name: str) -> None:
        """Delete a record file (the memory only, until commit())."""
        self._check_open()
        self._files.pop(name, None)

    def extra_files(self) -> List[str]:
        """
        The files of the catalog that are not record files (the warning W03).
        The container holds only record file names: there are none.
        """
        return []

    def candidate_names(self) -> List[str]:
        """The files of the catalog that could hold a record."""
        self._check_open()
        return list(self._files.keys())

    def close(self) -> None:
        """Drop the catalog, the raw bytes and the passphrase from memory."""
        self._files.clear()
        self._raw_bytes = None
        self._passphrase = None
        self._closed = True

    # --- the writing -------------------------------------------------------

    def commit(self, passphrase: Optional[str] = None) -> None:
        """
        Write the catalog to disk (the four steps of 3.8).

        The passphrase argument is used by change-passphrase: the file is
        encrypted with the new passphrase while the previous generation
        keeps the bytes that were read and decrypted at open (the old
        passphrase).
        """
        self._check_open()
        if passphrase is None:
            passphrase = self._passphrase
        if passphrase is None:
            raise StoreError("No passphrase available")

        temp_path = self._path.with_name(f".{self._path.name}.tmp")
        prev_temp_path = self._path.with_name(f".{self._path.name}.prev.tmp")
        prev_path = self._path.with_name(f"{self._path.name}.prev")

        try:
            # Step 1: the JSON is built in memory, encrypted and written
            # to the temporary file, which is flushed and fsynced.
            json_bytes = encode_container(self._files)
            encrypted = self._cipher.encrypt(json_bytes, passphrase)
            self._write_temporary(temp_path, encrypted)

            # Step 2: the temporary file is read back, decrypted and
            # compared with the bytes that were meant to be written.
            with open(temp_path, "rb") as handle:
                written = handle.read()
            try:
                decrypted = self._cipher.decrypt(written, passphrase)
            except DecryptionError as error:
                raise StoreError(
                    "The written file could not be read back, the catalog "
                    "was not changed.") from error
            if decrypted != json_bytes:
                raise StoreError(
                    "The written file does not match the catalog, the "
                    "catalog was not changed.")

            # Step 3: the previous generation, once per session, from the
            # bytes that were read and decrypted at open.
            if not self._prev_written_this_session and self._raw_bytes is not None:
                self._write_temporary(prev_temp_path, self._raw_bytes)
                try:
                    os.replace(prev_temp_path, prev_path)
                except OSError as error:
                    raise StoreError(
                        f"Failed to write the previous generation: {error}") from error
                self._prev_written_this_session = True

            # Step 4: the temporary file replaces the working file.
            try:
                os.replace(temp_path, self._path)
            except OSError as error:
                raise StoreError(
                    f"Failed to replace the catalog file: {error}") from error

            # The working file holds the new bytes from now on.
            self._raw_bytes = written
            if passphrase is not self._passphrase:
                self._passphrase = passphrase
        except BaseException:
            # On any failure the temporary files are deleted and the working
            # file stays untouched.
            self._remove_quietly(temp_path)
            self._remove_quietly(prev_temp_path)
            raise

    @staticmethod
    def _write_temporary(path: Path, data: bytes) -> None:
        """Write the temporary file and flush and fsync it."""
        try:
            with open(path, "wb") as handle:
                handle.write(data)
                handle.flush()
                try:
                    os.fsync(handle.fileno())
                except OSError:
                    # The platform does not support fsync: continue.
                    pass
        except OSError as error:
            raise StoreError(f"Failed to write the temporary file: {error}") from error

    @staticmethod
    def _remove_quietly(path: Path) -> None:
        """Delete a file, ignoring the errors."""
        try:
            if path.exists():
                path.unlink()
        except OSError:
            pass

    # --- the session --------------------------------------------------------

    def reload(self) -> None:
        """
        Discard the in-memory state and read the catalog from disk again.
        The session continues: the previous generation is not refreshed a
        second time in the same session.
        """
        self._check_open()
        self._files = {}
        self._raw_bytes = None
        self._open()

    def _check_open(self) -> None:
        if self._closed:
            raise StoreError("The catalog is closed")

    # --- the properties -----------------------------------------------------

    @property
    def path(self) -> Path:
        """The path of the catalog file."""
        return self._path

    @property
    def raw_bytes(self) -> Optional[bytes]:
        """The bytes that were read at open and successfully decrypted."""
        return self._raw_bytes

    @property
    def passphrase(self) -> Optional[str]:
        """The passphrase held in memory."""
        return self._passphrase

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()


__all__ = [
    "EncryptedStore",
    "ERROR_NOT_ENCRYPTED",
    "ERROR_WRONG_PASSPHRASE",
]
