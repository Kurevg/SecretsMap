"""
Constants, type and role tables, ID generation, date normalization.
"""
import re
import secrets
from datetime import date, datetime
from typing import Optional, List, Dict, Any, Tuple

# =============================================================================
# Constants
# =============================================================================

SCHEMA_VERSION = 1

VALID_STATUSES = {"active", "archived"}
VALID_CRITICALITIES = {"critical", "useful", "trivial"}
VALID_STORAGE = {"vault1", "vault2", "vault3"}
VALID_FACTORS = {"first", "second"}
VALID_ROLES = {"main", "alternative"}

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

# Auth method types and their required bindings, default factors
AUTH_METHOD_TYPES = {
    "password": {"required_binding": "storage", "default_factor": "first"},
    "sso": {"required_binding": "via", "default_factor": "first"},
    "passkey": {"required_binding": "storage_or_label", "default_factor": "first"},
    "totp": {"required_binding": "storage", "default_factor": "second"},
    "sms": {"required_binding": "label", "default_factor": "second"},
    "code_delivery": {"required_binding": "via", "default_factor": "second"},
    "hardware_key": {"required_binding": "label", "default_factor": "second"},
    "other": {"required_binding": "note", "default_factor": None},
}

RECOVERY_METHOD_TYPES = {
    "account_recovery": {"required_binding": "via"},
    "sms": {"required_binding": "label"},
    "recovery_codes": {"required_binding": "storage"},
    "other": {"required_binding": "note"},
}

ALL_METHOD_TYPES = {**AUTH_METHOD_TYPES, **RECOVERY_METHOD_TYPES}

# Fields allowed in methods (common to both sections)
METHOD_FIELDS = {
    "type", "factor", "role", "storage", "via", "label", "note",
    "rotation_days", "rotated"
}

# Fields only allowed in auth_methods
AUTH_ONLY_FIELDS = {"factor", "role"}

# Top-level fields (no description, ext)
TOP_LEVEL_FIELDS = {
    "schema_version", "id", "title", "service", "kind", "status",
    "criticality", "created", "auth_methods", "recovery",
    "archive", "notes"
}

# Required top-level fields
REQUIRED_TOP_LEVEL = {
    "schema_version", "id", "title", "service", "status",
    "criticality", "created", "auth_methods"
}

# Key order when writing top-level fields
TOP_LEVEL_KEY_ORDER = [
    "schema_version", "id", "title", "service", "kind", "status",
    "criticality", "created", "auth_methods", "recovery", "archive", "notes"
]

# Key order when writing method fields
METHOD_KEY_ORDER = [
    "type", "factor", "role", "storage", "via", "label", "note",
    "rotation_days", "rotated"
]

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
# Default factor for auth method type
# =============================================================================

def default_factor_for_auth_type(method_type: str) -> Optional[str]:
    """Get default factor for an auth method type."""
    info = AUTH_METHOD_TYPES.get(method_type)
    return info["default_factor"] if info else None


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
# Validate factor
# =============================================================================

def validate_factor(value: str) -> bool:
    """Check if factor is valid."""
    return value in VALID_FACTORS


# =============================================================================
# Validate role
# =============================================================================

def validate_role(value: str) -> bool:
    """Check if role is valid."""
    return value in VALID_ROLES


# Alias for backward compatibility
def default_role_for_auth_type(method_type: str) -> Optional[str]:
    """Get default factor for an auth method type (alias for default_factor_for_auth_type)."""
    return default_factor_for_auth_type(method_type)


def validate_required(value: Any) -> bool:
    """Check if required is a boolean (kept for backward compatibility)."""
    return isinstance(value, bool)


# =============================================================================
# Numbering tables for dialog (fixed, never renumbered)
# =============================================================================

# Auth method types numbering
AUTH_TYPE_NUMBERS = [
    "password", "sso", "passkey", "totp", "sms", "code_delivery", "hardware_key", "other"
]

# Recovery method types numbering
RECOVERY_TYPE_NUMBERS = [
    "account_recovery", "sms", "recovery_codes", "other"
]

# Vaults numbering
VAULT_NUMBERS = ["vault1", "vault2", "vault3"]

# Criticality numbering
CRITICALITY_NUMBERS = ["critical", "useful", "trivial"]

# Factor numbering
FACTOR_NUMBERS = ["first", "second"]

# Role numbering
ROLE_NUMBERS = ["main", "alternative"]

# Edit actions numbering (edit dialog, SPEC 2.7). Never renumbered.
EDIT_ACTION_NUMBERS = [
    "title", "service", "kind", "criticality", "notes",
    "add sign-in method", "replace sign-in method", "remove sign-in method",
    "add recovery method", "replace recovery method", "remove recovery method",
]

# Number of the first edit action that works with a method list
EDIT_ACTION_ADD_METHOD = 6
EDIT_ACTION_REPLACE_METHOD = 7
EDIT_ACTION_REMOVE_METHOD = 8
EDIT_ACTION_ADD_RECOVERY = 9
EDIT_ACTION_REPLACE_RECOVERY = 10
EDIT_ACTION_REMOVE_RECOVERY = 11


def get_numbered_choice(input_func, prompt: str, choices: List[str], default: Optional[str] = None) -> str:
    """
    Generic numbered menu helper.
    Shows numbered list, accepts only digits from the list.
    Default shown in brackets and accepted by empty Enter.
    Invalid input is rejected and re-asked.
    """
    while True:
        print(prompt)
        for i, choice in enumerate(choices, 1):
            print(f"  {i}. {choice}")
        
        display_prompt = "Choice"
        if default:
            display_prompt += f" [{default}]"
        display_prompt += ": "
        
        value = input_func(display_prompt).strip()
        
        if not value and default is not None:
            return default
        
        # Only accept digits
        if value.isdigit():
            idx = int(value) - 1
            if 0 <= idx < len(choices):
                return choices[idx]
        
        print(f"Error: enter a number from 1 to {len(choices)}")


def get_numbered_choice_no_default(input_func, prompt: str, choices: List[str]) -> str:
    """
    Numbered menu helper without default (empty Enter not accepted).
    """
    while True:
        print(prompt)
        for i, choice in enumerate(choices, 1):
            print(f"  {i}. {choice}")
        
        display_prompt = "Choice: "
        
        value = input_func(display_prompt).strip()
        
        if value.isdigit():
            idx = int(value) - 1
            if 0 <= idx < len(choices):
                return choices[idx]
        
        print(f"Error: enter a number from 1 to {len(choices)}")


# =============================================================================
# Rank tables, effective values and display marks (SPEC 4.5)
# =============================================================================

# Criticality and vault ranks: a bigger rank means a stricter level.
# A vault is required for a criticality when both ranks are equal
# (critical -> vault1, useful -> vault2, trivial -> vault3).
CRITICALITY_RANK = {"trivial": 1, "useful": 2, "critical": 3}

VAULT_RANK = {"vault3": 1, "vault2": 2, "vault1": 3}


def required_vault_for_criticality(criticality: str) -> Optional[str]:
    """
    The vault a criticality requires: the vault with the same rank.
    Returns None for an unknown criticality.
    """
    criticality_rank = CRITICALITY_RANK.get(criticality)
    if criticality_rank is None:
        return None
    for vault, rank in VAULT_RANK.items():
        if rank == criticality_rank:
            return vault
    return None


def vault_below_required(criticality: str, vault: str) -> bool:
    """
    True when the vault is below the level the criticality requires
    (a lower rank than the criticality).
    """
    criticality_rank = CRITICALITY_RANK.get(criticality)
    vault_rank = VAULT_RANK.get(vault)
    if criticality_rank is None or vault_rank is None:
        return False
    return vault_rank < criticality_rank


def vault_above_required(criticality: str, vault: str) -> bool:
    """
    True when the vault is above the level the criticality requires
    (a higher rank than the criticality).
    """
    criticality_rank = CRITICALITY_RANK.get(criticality)
    vault_rank = VAULT_RANK.get(vault)
    if criticality_rank is None or vault_rank is None:
        return False
    return vault_rank > criticality_rank


def effective_factor(method: Dict[str, Any]) -> Tuple[Optional[str], str]:
    """
    The effective factor of a method of auth_methods and the source of the
    value (SPEC 4.5). Returns (value, source):
      - (value, "file") when the factor is given in the file;
      - (default, "default") when it is absent and the type table of 2.5
        defines a default factor;
      - (None, "unknown") for `other` without a factor.
    """
    value = method.get("factor")
    if value:
        return value, "file"
    default = default_factor_for_auth_type(method.get("type", ""))
    if default is None:
        return None, "unknown"
    return default, "default"


def effective_role(method: Dict[str, Any]) -> Tuple[str, str]:
    """
    The effective role of a method and the source of the value (SPEC 4.5).
    Returns (value, source):
      - (value, "file") when the role is given in the file;
      - ("main", "default") when it is absent (2.5).
    """
    value = method.get("role")
    if value:
        return value, "file"
    return "main", "default"


def format_effective_value(value: Optional[str], source: str) -> str:
    """
    Format a value for output (SPEC 4.5): a value taken from a default is
    printed with a trailing `*` (second*), an unknown value as `?`.
    """
    if source == "unknown" or value is None:
        return "?"
    if source == "default":
        return f"{value}*"
    return str(value)
