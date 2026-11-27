"""
Filesystem operations for the catalog.
Only module that touches the filesystem.
Interface: list file names, read, atomic write, delete, file name filter.
"""
import os
import re
import tempfile
from pathlib import Path
from typing import List, Optional, Tuple, Protocol, runtime_checkable

from .model import ID_PATTERN


class StoreError(Exception):
    """Store operation error."""
    pass


# File name patterns
ACTIVE_PATTERN = re.compile(r"^([a-z0-9]+(-[a-z0-9]+)*-[a-z0-9]{4})\.yaml$")
ARCHIVED_PATTERN = re.compile(r"^([a-z0-9]+(-[a-z0-9]+)*-[a-z0-9]{4})\.archived\.yaml$")
TEMP_SUFFIX = ".tmp"


def is_active_file(filename: str) -> bool:
    """Check if filename matches active record pattern."""
    return bool(ACTIVE_PATTERN.match(filename))


def is_archived_file(filename: str) -> bool:
    """Check if filename matches archived record pattern."""
    return bool(ARCHIVED_PATTERN.match(filename))


def is_record_file(filename: str) -> bool:
    """Check if filename is a record file (active or archived)."""
    return is_active_file(filename) or is_archived_file(filename)


def extract_id_from_filename(filename: str) -> Optional[str]:
    """Extract ID from record filename."""
    match = ACTIVE_PATTERN.match(filename)
    if match:
        return match.group(1)
    match = ARCHIVED_PATTERN.match(filename)
    if match:
        return match.group(1)
    return None


def is_ignored_file(filename: str) -> bool:
    """
    Check if file should be ignored (dotfiles, *.tmp, *.sync-conflict-*).
    Per SPEC: files and folders starting with a dot, and *.tmp are ignored.
    Also ignore *.sync-conflict-* per W03.
    """
    if filename.startswith("."):
        return True
    if filename.endswith(".tmp"):
        return True
    if ".sync-conflict-" in filename:
        return True
    return False


def list_record_files(catalog_dir) -> List[Tuple[str, str]]:
    """
    List all record files in the catalog directory.
    Returns list of (filename, status) where status is 'active' or 'archived'.
    Ignores dotfiles, *.tmp, *.sync-conflict-*.
    Accepts a path (plain-folder mode) or a store object (both modes).
    """
    if isinstance(catalog_dir, Store):
        return [
            (name, "archived" if is_archived_file(name) else "active")
            for name in catalog_dir.names()
        ]
    if not catalog_dir.exists():
        raise StoreError(f"Catalog directory does not exist: {catalog_dir}")
    if not catalog_dir.is_dir():
        raise StoreError(f"Catalog path is not a directory: {catalog_dir}")

    result = []
    for entry in catalog_dir.iterdir():
        if not entry.is_file():
            continue
        filename = entry.name
        if is_ignored_file(filename):
            continue
        if is_active_file(filename):
            result.append((filename, "active"))
        elif is_archived_file(filename):
            result.append((filename, "archived"))
    return result


def read_file(catalog_dir, filename: str) -> str:
    """
    Read a file from the catalog directory.
    Uses utf-8-sig to handle BOM.
    Accepts a path (plain-folder mode) or a store object (both modes).
    """
    if isinstance(catalog_dir, Store):
        return catalog_dir.read(filename)
    filepath = catalog_dir / filename
    if not filepath.exists():
        raise StoreError(f"File not found: {filename}")
    if not filepath.is_file():
        raise StoreError(f"Not a file: {filename}")

    try:
        with open(filepath, "r", encoding="utf-8-sig") as f:
            return f.read()
    except UnicodeDecodeError as e:
        raise StoreError(f"File not valid UTF-8: {filename}") from e


def write_file_atomic(catalog_dir: Path, filename: str, content: str) -> None:
    """
    Write a file atomically using os.replace.
    Writes to .<filename>.tmp first, then replaces.
    """
    if not catalog_dir.exists():
        raise StoreError(f"Catalog directory does not exist: {catalog_dir}")

    temp_name = f".{filename}{TEMP_SUFFIX}"
    temp_path = catalog_dir / temp_name
    target_path = catalog_dir / filename

    try:
        # Write to temp file
        with open(temp_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
        # Atomic replace
        os.replace(temp_path, target_path)
    except Exception as e:
        # Clean up temp file on error
        if temp_path.exists():
            try:
                temp_path.unlink()
            except Exception:
                pass
        raise StoreError(f"Failed to write file {filename}: {e}") from e


def delete_file(catalog_dir: Path, filename: str) -> None:
    """Delete a file from the catalog directory."""
    filepath = catalog_dir / filename
    if not filepath.exists():
        raise StoreError(f"File not found: {filename}")
    try:
        filepath.unlink()
    except Exception as e:
        raise StoreError(f"Failed to delete file {filename}: {e}") from e


def get_active_filename(record_id: str) -> str:
    """Get active filename for a record ID."""
    return f"{record_id}.yaml"


def get_archived_filename(record_id: str) -> str:
    """Get archived filename for a record ID."""
    return f"{record_id}.archived.yaml"


def get_existing_ids(catalog_dir) -> set:
    """Get all existing record IDs (active and archived)."""
    ids = set()
    for filename, _ in list_record_files(catalog_dir):
        record_id = extract_id_from_filename(filename)
        if record_id:
            ids.add(record_id)
    return ids


def file_exists(catalog_dir, filename: str) -> bool:
    """Check if a file exists in the catalog directory."""
    if isinstance(catalog_dir, Store):
        return filename in catalog_dir.names()
    return (catalog_dir / filename).exists()


# =============================================================================
# Store interface (Stage 2)
# =============================================================================

@runtime_checkable
class Store(Protocol):
    """Store interface for both plain-folder and encrypted modes."""
    
    def names(self) -> List[str]:
        """Return list of record file names."""
        ...
    
    def read(self, name: str) -> str:
        """Read a record file by name."""
        ...
    
    def write(self, name: str, text: str) -> None:
        """Write a record file (staged, committed on commit())."""
        ...
    
    def delete(self, name: str) -> None:
        """Delete a record file (staged, committed on commit())."""
        ...
    
    def commit(self) -> None:
        """Commit staged changes to disk."""
        ...
    
    def close(self) -> None:
        """Close the store, releasing resources."""
        ...
    
    def extra_files(self) -> List[str]:
        """Return the names of the files that are not record files (warning W03)."""
        ...
    
    def candidate_names(self) -> List[str]:
        """Return the names of the files that could hold a record."""
        ...


class FolderStore:
    """Plain-folder store implementation (Stage 1 behavior)."""
    
    def __init__(self, catalog_dir: Path):
        self._catalog_dir = catalog_dir
    
    def names(self) -> List[str]:
        return [name for name, _ in list_record_files(self._catalog_dir)]
    
    def read(self, name: str) -> str:
        return read_file(self._catalog_dir, name)
    
    def write(self, name: str, text: str) -> None:
        write_file_atomic(self._catalog_dir, name, text)
    
    def delete(self, name: str) -> None:
        delete_file(self._catalog_dir, name)
    
    def commit(self) -> None:
        # In plain-folder mode, writes are immediate; nothing to commit
        pass
    
    def close(self) -> None:
        # Nothing to close in plain-folder mode
        pass
    
    def extra_files(self) -> List[str]:
        """The files of the folder that are not record files (warning W03)."""
        result = []
        try:
            for entry in self._catalog_dir.iterdir():
                if not entry.is_file():
                    continue
                filename = entry.name
                if filename.startswith(".") or filename.endswith(".tmp"):
                    continue
                if not is_record_file(filename):
                    result.append(filename)
        except OSError:
            pass
        return result
    
    def candidate_names(self) -> List[str]:
        """The files of the folder that could hold a record."""
        result = []
        try:
            for entry in self._catalog_dir.iterdir():
                if not entry.is_file():
                    continue
                filename = entry.name
                if filename.startswith(".") or filename.endswith(".tmp"):
                    continue
                if filename.endswith(".yaml") or filename.endswith(".yml"):
                    result.append(filename)
        except OSError:
            pass
        return result


def as_store(target) -> Store:
    """
    Return a Store for the given target.
    A Store is returned unchanged; a path is wrapped into a FolderStore.
    """
    if isinstance(target, Store):
        return target
    return FolderStore(Path(target))


def open_store(path: Path, cipher=None, passphrase_source=None) -> Store:
    """
    Open a store for the given path.
    Chooses implementation by SPEC 3.4:
    - If path is a directory: FolderStore (plain-folder mode)
    - If path is a file: EncryptedStore (encrypted mode)
    - If path does not exist: error (the commands that create paths handle
      it themselves)

    The cipher and the source of the passphrase are passed in from outside
    (they are substitutable in the tests, 3.7).
    """
    path = Path(path)
    if path.exists():
        if path.is_dir():
            return FolderStore(path)
        elif path.is_file():
            # Import here to avoid a circular import
            from .protect.encrypted_store import EncryptedStore
            return EncryptedStore(path, cipher=cipher,
                                  passphrase_source=passphrase_source)
        else:
            raise StoreError(f"Path is not a file or directory: {path}")
    else:
        # Path does not exist - error per SPEC 3.4
        # The commands that create paths (encrypt-catalog, decrypt-catalog)
        # will handle the creation themselves
        raise StoreError(f"Path does not exist: {path}")


__all__ = [
    "StoreError",
    "is_active_file",
    "is_archived_file",
    "is_record_file",
    "extract_id_from_filename",
    "is_ignored_file",
    "list_record_files",
    "read_file",
    "write_file_atomic",
    "delete_file",
    "get_active_filename",
    "get_archived_filename",
    "get_existing_ids",
    "file_exists",
    "Store",
    "FolderStore",
    "as_store",
    "open_store",
]