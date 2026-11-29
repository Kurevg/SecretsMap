# SPDX-License-Identifier: GPL-3.0-only
"""
The commands of the encrypted mode (SPEC 3.9):
encrypt-catalog, decrypt-catalog and change-passphrase.
"""
import os
import sys
from pathlib import Path
from typing import Callable, Dict, List, Optional

from .cipher import AGE_MAGIC, DecryptionError
from .container import decode_container, encode_container
from .encrypted_store import (
    ERROR_NOT_ENCRYPTED,
    ERROR_WRONG_PASSPHRASE,
    EncryptedStore,
)
from .passphrase import (
    PassphraseError,
    get_existing_passphrase,
    get_new_passphrase,
)
from ..store import FolderStore, StoreError, is_record_file, write_file_atomic
from ..validate import format_validation_report, validate_catalog
from .. import settings


# The words of confirmation (lower case, 3.15)
WORD_DELETE = "delete"
WORD_DECRYPT = "decrypt"

# The reminder about the storage of the deleted data (3.9, step 7)
REMINDER_DELETION = (
    "Reminder: deleting does not erase the data on SSD and flash storage, "
    "and the copies elsewhere remain."
)

# The reminder about the old passphrase (3.9, step 4)
REMINDER_OLD_PASSPHRASE = (
    "Reminder: if the old passphrase was compromised, {name}.prev and every "
    "other old copy of the file stay readable with it."
)

# The warning of decrypt-catalog (3.9, step 2)
WARNING_PLAINTEXT = (
    "Warning: the records will be written to disk in plaintext. "
    "Use this only with test data, and never on Android with real data."
)


class OperationError(Exception):
    """An error of one of the operations (the message is printed)."""
    pass


def _fail(message: str) -> int:
    """Print an error and return the exit code 1."""
    print(message, file=sys.stderr)
    return 1


def _read_text(path: Path) -> str:
    """Read a text file (UTF-8, a BOM is allowed)."""
    with open(path, "r", encoding="utf-8-sig") as handle:
        return handle.read()


def _terminal_available() -> bool:
    """True when the standard input is a terminal."""
    try:
        return bool(sys.stdin) and sys.stdin.isatty()
    except (AttributeError, ValueError):
        return False


def confirm_word(
    prompt: str,
    expected: str,
    input_func: Optional[Callable[[str], str]] = None,
    always_interactive: bool = True,
) -> bool:
    """
    Ask the user to type a word (lower case).
    The word is typed exactly; anything else keeps the files.
    """
    if input_func is None:
        input_func = input
        if always_interactive and not _terminal_available():
            print("No terminal available for the confirmation.", file=sys.stderr)
            return False
    try:
        response = input_func(prompt)
    except (EOFError, KeyboardInterrupt):
        print("No terminal available for the confirmation.", file=sys.stderr)
        return False
    if response is None:
        return False
    return response.strip() == expected


def _ask_passphrase(
    passphrase_source: Optional[Callable[[], str]],
    new: bool = False,
) -> str:
    """
    Ask for the passphrase through the given source (or the default one).
    """
    if passphrase_source is not None:
        return passphrase_source()
    if new:
        return get_new_passphrase()
    return get_existing_passphrase()


def _collect_record_files(src_dir: Path) -> Dict[str, str]:
    """
    The record files of the folder and their content.
    Only the record files are taken; the other files are not touched.
    """
    files: Dict[str, str] = {}
    for entry in sorted(src_dir.iterdir()):
        if not entry.is_file():
            continue
        if not is_record_file(entry.name):
            continue
        try:
            files[entry.name] = _read_text(entry)
        except UnicodeDecodeError as error:
            raise OperationError(
                f"The file is not valid UTF-8: {entry.name}") from error
        except OSError as error:
            raise OperationError(
                f"Failed to read the file {entry.name}: {error}") from error
    return files


def encrypt_catalog(
    src_dir: Path,
    dst_file: Path,
    cipher=None,
    passphrase_source: Optional[Callable[[], str]] = None,
    input_func: Optional[Callable[[str], str]] = None,
    no_input: bool = False,
) -> int:
    """
    encrypt-catalog SRC_DIR DST_FILE (SPEC 3.9).

    An empty source folder gives an empty encrypted catalog: this is the
    documented way to create a new catalog.
    """
    src_dir = Path(src_dir)
    dst_file = Path(dst_file)

    # 1. The source folder is validated first: the errors (E codes) stop the
    # command, the warnings are shown.
    if not src_dir.exists():
        return _fail(f"Source directory does not exist: {src_dir}")
    if not src_dir.is_dir():
        return _fail(f"Source path is not a directory: {src_dir}")

    messages, records = validate_catalog(FolderStore(src_dir))
    print(format_validation_report(messages, records))
    if any(message.is_error for message in messages):
        return _fail("The source catalog has errors: nothing was encrypted.")

    # 2. The destination must not exist.
    if dst_file.exists():
        return _fail(f"The destination already exists: {dst_file}")

    # 3. The new passphrase.
    try:
        passphrase = _ask_passphrase(passphrase_source, new=True)
    except PassphraseError as error:
        return _fail(f"Passphrase error: {error}")

    # 4. Only the record files go into the container.
    try:
        files = _collect_record_files(src_dir)
    except OperationError as error:
        return _fail(str(error))

    # 5. The file is written by 3.8 and verified: every file is decrypted
    # and compared with the content in the folder.
    if cipher is None:
        from .age_cipher import AgeCipher
        cipher = AgeCipher()

    try:
        json_bytes = encode_container(files)
        encrypted = cipher.encrypt(json_bytes, passphrase)
    except Exception as error:
        return _fail(f"Failed to encrypt the catalog: {error}")

    temp_path = dst_file.with_name(f".{dst_file.name}.tmp")
    try:
        with open(temp_path, "wb") as handle:
            handle.write(encrypted)
            handle.flush()
            try:
                os.fsync(handle.fileno())
            except OSError:
                # The platform does not support fsync: continue.
                pass
        with open(temp_path, "rb") as handle:
            written = handle.read()
        try:
            decrypted = cipher.decrypt(written, passphrase)
        except DecryptionError:
            raise OperationError(
                "The written file could not be read back.")
        if decrypted != json_bytes:
            raise OperationError("The written file does not match the catalog.")
        verified = decode_container(decrypted)
        for name, content in files.items():
            if verified.get(name) != content:
                raise OperationError(
                    f"The written file does not match the file {name}.")
        # There was no working file: the previous generation is skipped.
        os.replace(temp_path, dst_file)
    except OperationError as error:
        _remove_quietly(temp_path)
        return _fail(str(error))
    except (OSError, Exception) as error:
        _remove_quietly(temp_path)
        return _fail(f"Failed to write the encrypted catalog: {error}")

    print(f"Encrypted catalog created: {dst_file}")

    # 6. The offer to delete the source record files (the normal mode only,
    # and only when at least one record file was included).
    if files and not no_input:
        if confirm_word(
            "Delete the source record files? Type 'delete' to confirm: ",
            WORD_DELETE,
            input_func,
        ):
            for name in files:
                _remove_quietly(src_dir / name)
            try:
                if not any(src_dir.iterdir()):
                    src_dir.rmdir()
            except OSError:
                pass
            print("The source record files were deleted.")
        else:
            print("The source record files were kept.")

    # 7. The reminder.
    print(REMINDER_DELETION)
    return 0


def decrypt_catalog(
    src_file: Path,
    dst_dir: Path,
    cipher=None,
    passphrase_source: Optional[Callable[[], str]] = None,
    input_func: Optional[Callable[[str], str]] = None,
    no_input: bool = False,
) -> int:
    """
    decrypt-catalog SRC_FILE DST_DIR (SPEC 3.9).

    The confirmation word is always required: --no-input does not bypass it.
    """
    src_file = Path(src_file)
    dst_dir = Path(dst_dir)

    # 1. The destination must exist and be empty.
    if not dst_dir.exists():
        return _fail(f"Destination directory does not exist: {dst_dir}")
    if not dst_dir.is_dir():
        return _fail(f"Destination path is not a directory: {dst_dir}")
    if any(dst_dir.iterdir()):
        return _fail(f"The destination directory is not empty: {dst_dir}")

    # The source file is checked before the passphrase is asked (3.4).
    if not src_file.exists():
        return _fail(f"Source file does not exist: {src_file}")
    if not src_file.is_file():
        return _fail(f"Source path is not a file: {src_file}")
    try:
        with open(src_file, "rb") as handle:
            encrypted = handle.read()
    except OSError as error:
        return _fail(f"Failed to read the source file: {error}")

    magic = getattr(cipher, "magic", AGE_MAGIC)
    if not encrypted.startswith(magic + b"\n"):
        return _fail(ERROR_NOT_ENCRYPTED)

    # 2. The passphrase, then the word 'decrypt' (always interactive).
    try:
        passphrase = _ask_passphrase(passphrase_source)
    except PassphraseError as error:
        return _fail(f"Passphrase error: {error}")

    print(WARNING_PLAINTEXT)
    if not confirm_word(
        "Type 'decrypt' to confirm: ", WORD_DECRYPT, input_func):
        return _fail("Decryption cancelled: nothing was written.")

    if cipher is None:
        from .age_cipher import AgeCipher
        cipher = AgeCipher()

    try:
        decrypted = cipher.decrypt(encrypted, passphrase)
    except DecryptionError:
        return _fail(ERROR_WRONG_PASSPHRASE)

    try:
        files = decode_container(decrypted)
    except Exception:
        return _fail(ERROR_WRONG_PASSPHRASE)

    # 3. The files are written by the rules of 2.8. The source file is not
    # changed.
    for name in sorted(files):
        try:
            write_file_atomic(dst_dir, name, files[name])
        except StoreError as error:
            return _fail(str(error))

    print(f"Catalog decrypted to: {dst_dir}")
    return 0


def decrypt_catalog_in_session(
    store,
    dst_dir: Path,
    confirm=None,
) -> int:
    """
    The shell form of decrypt-catalog (SPEC 4.12): decrypt-catalog DST_DIR.

    The source is the open catalog (it is not decrypted again). The
    repeated passphrase is confirmed by the confirm callable (no
    confirmation word), the plaintext warning is printed, the folder
    DST_DIR/<DECRYPT_DIR_NAME> is created and the record files are written
    into it by the rules of 2.8.

    The confirm callable returns False when the passphrase does not match
    (or when there is no terminal): the command is refused then, the
    session goes on.
    """
    dst_dir = Path(dst_dir)

    # The destination must exist (its content is not checked).
    if not dst_dir.exists():
        return _fail(f"Destination directory does not exist: {dst_dir}")
    if not dst_dir.is_dir():
        return _fail(f"Destination path is not a directory: {dst_dir}")

    # The subfolder must not exist yet.
    target = dst_dir / settings.DECRYPT_DIR_NAME
    if target.exists():
        return _fail(f"The folder already exists: {target}")

    # The repeated passphrase (no confirmation word).
    if confirm is not None and not confirm():
        return _fail("The passphrase does not match: nothing was written.")

    print(WARNING_PLAINTEXT)

    # The record files are written by the rules of 2.8.
    try:
        target.mkdir(parents=False, exist_ok=False)
    except OSError as error:
        return _fail(f"Failed to create the folder {target}: {error}")

    for name in sorted(store.names()):
        try:
            content = store.read(name)
        except StoreError as error:
            return _fail(str(error))
        try:
            write_file_atomic(target, name, content)
        except StoreError as error:
            return _fail(str(error))

    print(f"Catalog decrypted to: {target}")
    return 0


def change_passphrase(
    catalog_path: Path,
    cipher=None,
    passphrase_source: Optional[Callable[[], str]] = None,
    current_passphrase: Optional[str] = None,
    new_passphrase_source: Optional[Callable[[], str]] = None,
    input_func: Optional[Callable[[str], str]] = None,
    no_input: bool = False,
) -> int:
    """
    change-passphrase (SPEC 3.9).

    The catalog is written by 3.8 with the new passphrase; the previous
    generation keeps the bytes that were read and decrypted at open, so it
    stays readable with the old passphrase.
    """
    catalog_path = Path(catalog_path)

    # 1. The catalog is opened with the current passphrase.
    if current_passphrase is not None:
        source = lambda: current_passphrase
    else:
        source = passphrase_source
    try:
        store = EncryptedStore(catalog_path, cipher=cipher,
                               passphrase_source=source)
    except StoreError as error:
        return _fail(str(error))

    # The new passphrase.
    try:
        new_passphrase = _ask_passphrase(new_passphrase_source, new=True)
    except PassphraseError as error:
        store.close()
        return _fail(f"Passphrase error: {error}")

    # 2. The file is written by 3.8 with the new passphrase. The check of
    # step 2 of 3.8 decrypts with the new passphrase.
    try:
        store.commit(passphrase=new_passphrase)
    except StoreError as error:
        store.close()
        return _fail(str(error))
    finally:
        store.close()

    # 3. The previous generation is not deleted.
    # 4. The reminder.
    print(REMINDER_OLD_PASSPHRASE.format(name=catalog_path.name))
    return 0


def _remove_quietly(path: Path) -> None:
    """Delete a file, ignoring the errors."""
    try:
        if path.exists():
            path.unlink()
    except OSError:
        pass


__all__ = [
    "WORD_DELETE",
    "WORD_DECRYPT",
    "REMINDER_DELETION",
    "REMINDER_OLD_PASSPHRASE",
    "WARNING_PLAINTEXT",
    "OperationError",
    "confirm_word",
    "encrypt_catalog",
    "decrypt_catalog",
    "decrypt_catalog_in_session",
    "change_passphrase",
]
