"""
YAML loading with duplicate key detection, BOM handling, date normalization.
"""
import yaml
import copy
from typing import Any, Dict, List, Optional, Set
from datetime import date

from .model import normalize_date, DATE_PATTERN, default_factor_for_auth_type
from .store import StoreError


class DuplicateKeyError(ValueError):
    """Raised when duplicate keys are found in YAML mapping."""
    pass


class UniqueKeyLoader(yaml.SafeLoader):
    """YAML SafeLoader that detects duplicate keys in mappings."""
    
    def __init__(self, stream):
        super().__init__(stream)
        self._keys_stack: List[Set[str]] = []
    
    def construct_mapping(self, node, deep=False):
        if not isinstance(node, yaml.MappingNode):
            raise yaml.constructor.ConstructorError(
                None, None, f"Expected a mapping node, got {node.id}", node.start_mark
            )
        
        # Track keys for duplicate detection
        keys = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, str):
                # Only track string keys for duplicate detection
                continue
            if key in keys:
                raise DuplicateKeyError(f"Duplicate key found: {key}")
            keys.add(key)
        
        return super().construct_mapping(node, deep=deep)


def load_yaml(content: str) -> Dict[str, Any]:
    """
    Load YAML content with duplicate key detection.
    Uses utf-8-sig compatible loader (content already decoded).
    Raises DuplicateKeyError for duplicate keys.
    Raises yaml.YAMLError for other YAML errors.
    """
    try:
        return yaml.load(content, Loader=UniqueKeyLoader)
    except DuplicateKeyError:
        raise
    except yaml.YAMLError as e:
        raise


def apply_defaults_on_read(record: Dict[str, Any]) -> Dict[str, Any]:
    """
    Apply default values for factor and role when reading a record.
    - role defaults to 'main' if absent
    - factor defaults to type table default (None for 'other')
    Does not modify the original record; returns a new dict with defaults applied.
    """
    record = copy.deepcopy(record)
    
    # Apply defaults to auth_methods
    for method in record.get("auth_methods", []):
        if not isinstance(method, dict):
            continue
        # role defaults to 'main'
        if "role" not in method:
            method["role"] = "main"
        # factor defaults to type table default (None for 'other')
        if "factor" not in method:
            method_type = method.get("type")
            if method_type:
                method["factor"] = default_factor_for_auth_type(method_type)
    
    return record


def normalize_record_dates(record: Dict[str, Any]) -> Dict[str, Any]:
    """
    Normalize all date fields in a record to ISO format strings.
    Modifies the record in place and returns it.
    """
    # Top-level dates
    if "created" in record:
        record["created"] = normalize_date(record["created"])
    
    if "archive" in record and isinstance(record["archive"], dict):
        if "date" in record["archive"]:
            record["archive"]["date"] = normalize_date(record["archive"]["date"])
    
    # Auth methods dates
    for method in record.get("auth_methods", []):
        if "rotated" in method:
            method["rotated"] = normalize_date(method["rotated"])
    
    # Recovery methods dates
    for method in record.get("recovery", []):
        if "rotated" in method:
            method["rotated"] = normalize_date(method["rotated"])
    
    return record


def load_record(catalog_dir, filename: str) -> Dict[str, Any]:
    """
    Load and parse a record file.
    Returns the parsed record dict WITHOUT normalizing dates (validation will check format).
    Applies defaults for factor/role on read.
    Raises StoreError for file issues, DuplicateKeyError for duplicate keys,
    yaml.YAMLError for YAML parsing errors, ValueError for root not mapping.
    """
    from .store import read_file
    content = read_file(catalog_dir, filename)
    record = load_yaml(content)
    if not isinstance(record, dict):
        raise ValueError("Root is not a mapping")
    # Apply defaults for factor/role
    record = apply_defaults_on_read(record)
    return record


def load_all_records(catalog_dir) -> List[Dict[str, Any]]:
    """
    Load all records from the catalog directory.
    Returns list of record dicts with normalized dates.
    Skips files that fail to load (they will be reported by validator).
    """
    from .store import list_record_files
    records = []
    for filename, status in list_record_files(catalog_dir):
        try:
            record = load_record(catalog_dir, filename)
            records.append(record)
        except Exception:
            # Invalid records will be caught by validator
            pass
    return records


def order_record_for_write(record: Dict[str, Any]) -> Dict[str, Any]:
    """
    Reorder record fields for writing according to SPEC key order.
    Top-level: schema_version, id, title, service, kind, status, criticality, created,
               auth_methods, recovery, archive, notes
    Methods: type, factor, role, storage, via, label, note, rotation_days, rotated
    The removed fields (description, ext, required) are never emitted.
    """
    from .model import TOP_LEVEL_KEY_ORDER, METHOD_KEY_ORDER
    
    record = copy.deepcopy(record)
    
    # Fields removed in revision 2 are never written
    for removed in ("description", "ext"):
        record.pop(removed, None)
    
    # Reorder top-level keys
    ordered = {}
    for key in TOP_LEVEL_KEY_ORDER:
        if key in record:
            ordered[key] = record[key]
    # Add any remaining keys (unknown fields are kept: they are reported as W01)
    for key in record:
        if key not in ordered:
            ordered[key] = record[key]
    
    # Reorder auth_methods
    if "auth_methods" in ordered and isinstance(ordered["auth_methods"], list):
        new_auth_methods = []
        for method in ordered["auth_methods"]:
            if not isinstance(method, dict):
                new_auth_methods.append(method)
                continue
            method.pop("required", None)
            ordered_method = {}
            for key in METHOD_KEY_ORDER:
                if key in method:
                    ordered_method[key] = method[key]
            # Add any remaining keys
            for key in method:
                if key not in ordered_method:
                    ordered_method[key] = method[key]
            new_auth_methods.append(ordered_method)
        ordered["auth_methods"] = new_auth_methods
    
    # Reorder recovery
    if "recovery" in ordered and isinstance(ordered["recovery"], list):
        new_recovery = []
        for method in ordered["recovery"]:
            if not isinstance(method, dict):
                new_recovery.append(method)
                continue
            method.pop("required", None)
            ordered_method = {}
            for key in METHOD_KEY_ORDER:
                if key in method:
                    ordered_method[key] = method[key]
            # Add any remaining keys
            for key in method:
                if key not in ordered_method:
                    ordered_method[key] = method[key]
            new_recovery.append(ordered_method)
        ordered["recovery"] = new_recovery
    
    return ordered


def assemble_record_for_write(record: Dict[str, Any]) -> Dict[str, Any]:
    """
    Prepare a record for writing by ensuring all dates are quoted strings
    and fields are in the correct order.
    """
    # Create a copy to avoid modifying the original
    record = copy.deepcopy(record)
    
    # Ensure dates are strings (they should already be normalized)
    if "created" in record and not isinstance(record["created"], str):
        record["created"] = str(record["created"])
    
    if "archive" in record and isinstance(record["archive"], dict):
        if "date" in record["archive"] and not isinstance(record["archive"]["date"], str):
            record["archive"]["date"] = str(record["archive"]["date"])
    
    for method in record.get("auth_methods", []):
        if "rotated" in method and not isinstance(method["rotated"], str):
            method["rotated"] = str(method["rotated"])
    
    for method in record.get("recovery", []):
        if "rotated" in method and not isinstance(method["rotated"], str):
            method["rotated"] = str(method["rotated"])
    
    # Apply key ordering
    record = order_record_for_write(record)
    
    # Ensure recovery is present (empty list if absent)
    if "recovery" not in record:
        record["recovery"] = []
    
    return record


def dump_yaml(record: Dict[str, Any]) -> str:
    """
    Dump record to YAML string with proper formatting.
    Uses safe_dump with sort_keys=False, allow_unicode=True, default_flow_style=False.
    """
    return yaml.safe_dump(
        record,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
        encoding=None  # Return string, not bytes
    )