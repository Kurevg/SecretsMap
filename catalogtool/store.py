"""
Filesystem operations for the catalog.
Only module that touches the filesystem.
Interface: list file names, read, atomic write, delete, file name filter.
"""
import os
import re
import tempfile
from pathlib import Path
from typing import List, Optional, Tuple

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


def list_record_files(catalog_dir: Path) -> List[Tuple[str, str]]:
    """
    List all record files in the catalog directory.
    Returns list of (filename, status) where status is 'active' or 'archived'.
    Ignores dotfiles, *.tmp, *.sync-conflict-*.
    """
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


def read_file(catalog_dir: Path, filename: str) -> str:
    """
    Read a file from the catalog directory.
    Uses utf-8-sig to handle BOM.
    """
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


def get_existing_ids(catalog_dir: Path) -> set:
    """Get all existing record IDs (active and archived)."""
    ids = set()
    for filename, _ in list_record_files(catalog_dir):
        record_id = extract_id_from_filename(filename)
        if record_id:
            ids.add(record_id)
    return ids


def file_exists(catalog_dir: Path, filename: str) -> bool:
    """Check if a file exists in the catalog directory."""
    return (catalog_dir / filename).exists()