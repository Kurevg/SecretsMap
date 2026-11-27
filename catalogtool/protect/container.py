# SPDX-License-Identifier: GPL-3.0-only
"""
JSON container for encrypted catalog (SPEC 3.6).
Encodes/decodes {"format": 1, "files": {name: text}} with validation.
"""
import json
from typing import Dict, Any, Tuple, List

from .cipher import DecryptionError
from ..store import is_record_file

class ContainerError(Exception):
    """Container format error."""
    pass


def validate_name(name: str) -> bool:
    """
    Validate a record file name per SPEC 3.6:
    - Must be a record file name (same check as folder loader)
    - Must not contain a slash, a backslash, two dots, NUL, or a leading dot
    """
    if not is_record_file(name):
        return False
    if "/" in name or "\\" in name:
        return False
    if ".." in name:
        return False
    if "\x00" in name:
        return False
    if name.startswith("."):
        return False
    return True


def encode_container(files: Dict[str, str]) -> bytes:
    """
    Encode files dict to JSON bytes per SPEC 3.6.
    Uses sort_keys=True, ensure_ascii=False, separators=(",", ":").
    """
    # Validate all names
    for name in files:
        if not validate_name(name):
            raise ContainerError(f"Invalid record file name: {name}")
    
    # Validate all values are strings
    for name, content in files.items():
        if not isinstance(content, str):
            raise ContainerError(f"File content must be string: {name}")
    
    container = {
        "format": 1,
        "files": files
    }
    return json.dumps(
        container,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":")
    ).encode("utf-8")


def decode_container(data: bytes) -> Dict[str, str]:
    """
    Decode JSON bytes to files dict per SPEC 3.6.
    Validates: duplicate keys, format version, string values, valid names.
    """
    def object_pairs_hook(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
        """Reject duplicate keys."""
        seen = set()
        result = {}
        for key, value in pairs:
            if key in seen:
                raise ContainerError(f"Duplicate key in JSON: {key}")
            seen.add(key)
            result[key] = value
        return result
    
    try:
        container = json.loads(data.decode("utf-8"), object_pairs_hook=object_pairs_hook)
    except json.JSONDecodeError as e:
        raise ContainerError(f"Invalid JSON: {e}") from e
    
    if not isinstance(container, dict):
        raise ContainerError("Container root must be an object")
    
    # Check format
    format_val = container.get("format")
    if format_val != 1:
        raise ContainerError(f"Unsupported format version: {format_val}")
    
    files = container.get("files")
    if not isinstance(files, dict):
        raise ContainerError("'files' must be an object")
    
    result = {}
    for name, content in files.items():
        if not isinstance(content, str):
            raise ContainerError(f"File content must be string: {name}")
        if not validate_name(name):
            raise ContainerError(f"Invalid record file name in container: {name}")
        result[name] = content
    
    return result


__all__ = [
    "ContainerError",
    "encode_container",
    "decode_container",
    "validate_name",
]