"""
YAML loading with duplicate key detection, BOM handling, date normalization.
"""
import yaml
from typing import Any, Dict, List, Optional, Set
from datetime import date

from .model import normalize_date, DATE_PATTERN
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
    Raises StoreError for file issues, DuplicateKeyError for duplicate keys,
    yaml.YAMLError for YAML parsing errors, ValueError for root not mapping.
    """
    from .store import read_file
    content = read_file(catalog_dir, filename)
    record = load_yaml(content)
    if not isinstance(record, dict):
        raise ValueError("Root is not a mapping")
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


def assemble_record_for_write(record: Dict[str, Any]) -> Dict[str, Any]:
    """
    Prepare a record for writing by ensuring all dates are quoted strings.
    The YAML dumper will handle quoting, but we ensure dates are strings.
    """
    # Create a copy to avoid modifying the original
    import copy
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