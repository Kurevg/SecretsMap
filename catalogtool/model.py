"""
Constants, type and role tables, ID generation, date normalization.
"""
import re
import secrets
from datetime import date, datetime
from typing import Optional, List, Dict, Any

# =============================================================================
# Constants
# =============================================================================

SCHEMA_VERSION = 1

VALID_STATUSES = {"active", "archived"}
VALID_CRITICALITIES = {"critical", "useful", "trivial"}
VALID_STORAGE = {"vault1", "vault2", "vault3"}
VALID_ROLES = {"first", "second"}

# ID format: slug + 4 chars from alphabet (no i, l, o, 0, 1)
ID_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"
ID_SUFFIX_LENGTH = 4
ID_PATTERN = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*-[a-z0-9]{4}$")

# Criticality to default storage mapping
CRITICALITY_TO_STORAGE = {
    "critical": "vault1",
    "useful": "vault2",
    "trivial": "vault3",
}

# =============================================================================
# Type tables
# =============================================================================

# Auth method types and their required bindings
AUTH_METHOD_TYPES = {
    "password": {"required_binding": "storage", "default_role": "first"},
    "sso": {"required_binding": "via", "default_role": "first"},
    "passkey": {"required_binding": "storage_or_label", "default_role": "first"},
    "totp": {"required_binding": "storage", "default_role": "second"},
    "sms": {"required_binding": "label", "default_role": "second"},
    "code_delivery": {"required_binding": "via", "default_role": "second"},
    "hardware_key": {"required_binding": "storage_or_label", "default_role": "second"},
    "other": {"required_binding": "note", "default_role": None},
}

RECOVERY_METHOD_TYPES = {
    "account_recovery": {"required_binding": "via"},
    "recovery_codes": {"required_binding": "storage"},
    "other": {"required_binding": "note"},
}

ALL_METHOD_TYPES = {**AUTH_METHOD_TYPES, **RECOVERY_METHOD_TYPES}

# Fields allowed in methods (common to both sections)
METHOD_FIELDS = {
    "type", "storage", "via", "label", "note",
    "rotation_days", "rotated", "role", "required"
}

# Fields only allowed in auth_methods
AUTH_ONLY_FIELDS = {"role", "required"}

# Top-level fields
TOP_LEVEL_FIELDS = {
    "schema_version", "id", "title", "service", "kind", "status",
    "criticality", "created", "description", "auth_methods", "recovery",
    "archive", "notes", "ext"
}

# Required top-level fields
REQUIRED_TOP_LEVEL = {
    "schema_version", "id", "title", "service", "status",
    "criticality", "created", "auth_methods"
}

# =============================================================================
# Date normalization
# =============================================================================

DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")

def normalize_date(value: Any) -> str:
    """
    Normalize a date value to ISO format string (YYYY-MM-DD).
    Accepts: str in ISO format, datetime.date, datetime.datetime.
    Raises ValueError for invalid formats or values with time component.
    """
    if isinstance(value, str):
        if not DATE_PATTERN.match(value):
            raise ValueError(f"Date must be in YYYY-MM-DD format: {value}")
        # Validate it's a real date
        try:
            datetime.strptime(value, "%Y-%m-%d")
        except ValueError:
            raise ValueError(f"Invalid date: {value}")
        return value
    elif isinstance(value, datetime):
        if value.time() != datetime.min.time():
            raise ValueError(f"Date must not have time component: {value}")
        return value.date().isoformat()
    elif isinstance(value, date):
        return value.isoformat()
    else:
        raise ValueError(f"Cannot normalize to date: {type(value)}")


def parse_date_input(value: str) -> str:
    """
    Parse date input from user. Accepts 'today' (case-insensitive) or YYYY-MM-DD.
    """
    if value.strip().lower() == "today":
        return date.today().isoformat()
    return normalize_date(value.strip())


# =============================================================================
# ID generation
# =============================================================================

def slugify(service: str) -> str:
    """
    Convert service name to slug: lowercase, non-alphanumeric to '-',
    collapse repeats, trim edges. Empty -> 'acc'.
    """
    # Lowercase
    slug = service.lower()
    # Replace non-alphanumeric with '-'
    slug = re.sub(r"[^a-z0-9]+", "-", slug)
    # Trim leading/trailing '-'
    slug = slug.strip("-")
    # Empty -> 'acc'
    if not slug:
        slug = "acc"
    return slug


def generate_id_suffix() -> str:
    """Generate 4-character random suffix from ID_ALPHABET."""
    return "".join(secrets.choice(ID_ALPHABET) for _ in range(ID_SUFFIX_LENGTH))


def generate_id(service: str, existing_ids: Optional[set] = None) -> str:
    """
    Generate a unique ID for the given service.
    Checks against existing_ids (active + archived) and retries on collision.
    """
    slug = slugify(service)
    if existing_ids is None:
        existing_ids = set()

    max_attempts = 1000
    for _ in range(max_attempts):
        suffix = generate_id_suffix()
        candidate = f"{slug}-{suffix}"
        if candidate not in existing_ids:
            return candidate
    raise RuntimeError(f"Failed to generate unique ID after {max_attempts} attempts")


def validate_id_format(id_str: str) -> bool:
    """Check if ID matches the required format."""
    return bool(ID_PATTERN.match(id_str))


# =============================================================================
# Default storage from criticality
# =============================================================================

def default_storage_for_criticality(criticality: str) -> str:
    """Get default storage vault for a criticality level."""
    return CRITICALITY_TO_STORAGE.get(criticality, "vault3")


# =============================================================================
# Default role for auth method type
# =============================================================================

def default_role_for_auth_type(method_type: str) -> Optional[str]:
    """Get default role for an auth method type."""
    info = AUTH_METHOD_TYPES.get(method_type)
    return info["default_role"] if info else None


# =============================================================================
# Required binding for method type
# =============================================================================

def required_binding_for_type(method_type: str, section: str) -> Optional[str]:
    """
    Get required binding for a method type in a given section.
    Returns None if type unknown.
    """
    if section == "auth_methods":
        info = AUTH_METHOD_TYPES.get(method_type)
    else:  # recovery
        info = RECOVERY_METHOD_TYPES.get(method_type)
    return info["required_binding"] if info else None


# =============================================================================
# Check if method type is valid for section
# =============================================================================

def is_valid_method_type(method_type: str, section: str) -> bool:
    """Check if method type is valid for the given section."""
    if section == "auth_methods":
        return method_type in AUTH_METHOD_TYPES
    else:  # recovery
        return method_type in RECOVERY_METHOD_TYPES


# =============================================================================
# Check if method has storage
# =============================================================================

def method_has_storage(method_type: str, section: str) -> bool:
    """Check if a method type requires/uses storage."""
    binding = required_binding_for_type(method_type, section)
    return binding in ("storage", "storage_or_label")


# =============================================================================
# Validate storage value
# =============================================================================

def validate_storage(value: str) -> bool:
    """Check if storage value is valid."""
    return value in VALID_STORAGE


# =============================================================================
# Validate via format (ID format)
# =============================================================================

def validate_via_format(value: str) -> bool:
    """Check if via value matches ID format."""
    return validate_id_format(value)


# =============================================================================
# Validate label (non-empty)
# =============================================================================

def validate_label(value: str) -> bool:
    """Check if label is non-empty string (not just whitespace)."""
    return isinstance(value, str) and len(value.strip()) > 0


# =============================================================================
# Validate rotation_days (positive integer)
# =============================================================================

def validate_rotation_days(value: Any) -> bool:
    """Check if rotation_days is a positive integer."""
    return isinstance(value, int) and value > 0


# =============================================================================
# Validate role
# =============================================================================

def validate_role(value: str) -> bool:
    """Check if role is valid."""
    return value in VALID_ROLES


# =============================================================================
# Validate required (bool)
# =============================================================================

def validate_required(value: Any) -> bool:
    """Check if required is a boolean."""
    return isinstance(value, bool)