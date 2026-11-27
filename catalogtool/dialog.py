"""
Dialog utilities: input wrappers, --method/--recovery parsing, numbered menus,
sign-in method loop, recovery loop, edit dialog.
"""
import sys
import copy
from typing import List, Dict, Any, Optional, Tuple, Callable
from datetime import date

from .model import (
    AUTH_METHOD_TYPES, RECOVERY_METHOD_TYPES, VALID_STORAGE, VALID_FACTORS, VALID_ROLES,
    AUTH_TYPE_NUMBERS, RECOVERY_TYPE_NUMBERS, VAULT_NUMBERS, CRITICALITY_NUMBERS,
    FACTOR_NUMBERS, ROLE_NUMBERS, EDIT_ACTION_NUMBERS,
    TOP_LEVEL_FIELDS, METHOD_FIELDS, TOP_LEVEL_KEY_ORDER, METHOD_KEY_ORDER,
    required_binding_for_type, method_has_storage, default_factor_for_auth_type,
    validate_storage, validate_via_format, validate_label, validate_rotation_days,
    validate_factor, validate_role, parse_date_input, generate_id,
    default_storage_for_criticality, is_valid_method_type
)
from .store import get_existing_ids, as_store
from .validate import validate_catalog


class DialogError(Exception):
    """Dialog error."""
    pass


class InputProvider:
    """Abstract input provider for testing."""
    
    def __init__(self, inputs: List[str]):
        self.inputs = inputs
        self.index = 0
    
    def __call__(self, prompt: str) -> str:
        if self.index >= len(self.inputs):
            raise DialogError("No more input available")
        value = self.inputs[self.index]
        self.index += 1
        print(f"{prompt}{value}")
        return value


def create_input_provider(no_input: bool, inputs: Optional[List[str]] = None) -> Callable[[str], str]:
    """Create input function based on --no-input flag and test inputs."""
    if no_input:
        def no_input_func(prompt: str) -> str:
            raise DialogError("Input required but --no-input specified")
        return no_input_func
    
    if inputs is not None:
        provider = InputProvider(inputs)
        return provider
    
    return input


def parse_method_spec(spec: str) -> Dict[str, Any]:
    """
    Parse --method or --recovery specification.
    Format: "type:key=value,key=value" or just "type"
    Values contain no commas.
    """
    if ":" not in spec:
        # Just type, no parameters
        return {"type": spec.strip()}
    
    type_part, params_part = spec.split(":", 1)
    method_type = type_part.strip()
    
    result = {"type": method_type}
    
    if params_part:
        for param in params_part.split(","):
            param = param.strip()
            if not param:
                continue
            if "=" not in param:
                raise ValueError(f"Invalid parameter format: {param}")
            key, value = param.split("=", 1)
            key = key.strip()
            value = value.strip()
            
            # Convert value types
            if key == "rotation_days":
                try:
                    value = int(value)
                except ValueError:
                    raise ValueError(f"rotation_days must be integer: {value}")
            elif key in ("factor", "role", "storage", "via", "label", "note"):
                pass  # Keep as string
            
            result[key] = value
    
    return result


def validate_method_input(method: Dict[str, Any], section: str, existing_ids: set,
                          check_exists: bool = True) -> List[str]:
    """
    Validate a method input immediately.
    Returns list of error messages (empty if valid).

    check_exists: when False the existence of the referenced record (via) is
    not checked here; the E12 check of the validator reports it instead.
    The default keeps the behaviour of `new`.
    """
    errors = []
    method_type = method.get("type")
    
    if not method_type:
        errors.append("Method type is required")
        return errors
    
    if not is_valid_method_type(method_type, section):
        errors.append(f"Unknown method type: {method_type}")
        return errors
    
    # Check required binding
    required_binding = required_binding_for_type(method_type, section)
    if required_binding == "storage":
        if not method.get("storage"):
            errors.append(f"Type {method_type} requires the storage field")
        elif not validate_storage(method["storage"]):
            errors.append(f"Invalid storage value: {method['storage']}")
    elif required_binding == "via":
        if not method.get("via"):
            errors.append(f"Type {method_type} requires the via field")
        elif not validate_via_format(method["via"]):
            errors.append(f"via must be in ID format: {method['via']}")
        elif check_exists and method["via"] not in existing_ids:
            errors.append(f"via references a nonexistent record: {method['via']}")
    elif required_binding == "label":
        if not method.get("label") or not validate_label(method["label"]):
            errors.append(f"Type {method_type} requires the label field (non-empty)")
    elif required_binding == "storage_or_label":
        has_storage = method.get("storage") and validate_storage(method["storage"])
        has_label = method.get("label") and validate_label(method["label"])
        if not has_storage and not has_label:
            errors.append(f"Type {method_type} requires the storage or label field")
    elif required_binding == "note":
        if not method.get("note"):
            errors.append(f"Type {method_type} requires the note field")
    
    # Validate optional fields
    if "storage" in method and method["storage"]:
        if not validate_storage(method["storage"]):
            errors.append(f"Invalid storage value: {method['storage']}")
        if method_type == "hardware_key":
            errors.append("The storage field is not allowed for hardware_key")
    
    if "via" in method and method["via"]:
        if not validate_via_format(method["via"]):
            errors.append(f"via must be in ID format: {method['via']}")
        elif method["via"] not in existing_ids:
            errors.append(f"via references a nonexistent record: {method['via']}")
    
    if "label" in method and method["label"]:
        if not validate_label(method["label"]):
            errors.append("Label must not be empty")
    
    if "rotation_days" in method:
        if not validate_rotation_days(method["rotation_days"]):
            errors.append("rotation_days must be a positive integer")
        if not method_has_storage(method_type, section):
            errors.append("rotation_days is only allowed for methods with storage")
    
    if "rotated" in method and method["rotated"]:
        try:
            parse_date_input(method["rotated"])
        except ValueError:
            errors.append("rotated must be in YYYY-MM-DD format or 'today'")
        if not method_has_storage(method_type, section):
            errors.append("rotated is only allowed for methods with storage")
    
    if "factor" in method and method["factor"]:
        if section != "auth_methods":
            errors.append("factor is only allowed in auth_methods")
        elif not validate_factor(method["factor"]):
            errors.append(f"Invalid factor value: {method['factor']}")
    
    if "role" in method and method["role"]:
        if section != "auth_methods":
            errors.append("role is only allowed in auth_methods")
        elif not validate_role(method["role"]):
            errors.append(f"Invalid role value: {method['role']}")
    
    return errors


def prompt_with_validation(
    input_func: Callable[[str], str],
    prompt: str,
    validator: Callable[[str], List[str]],
    default: Optional[str] = None,
) -> str:
    """
    Prompt user for input with validation.
    Repeats until valid input or empty (if default provided).
    """
    while True:
        display_prompt = prompt
        if default:
            display_prompt += f" [{default}]"
        display_prompt += ": "
        
        value = input_func(display_prompt).strip()
        
        if not value and default is not None:
            return default
        
        errors = validator(value)
        if not errors:
            return value
        
        for error in errors:
            print(f"Error: {error}")


def prompt_numbered_menu(
    input_func: Callable[[str], str],
    prompt: str,
    choices: List[str],
    default: Optional[str] = None,
) -> str:
    """
    Generic numbered menu (C12).
    Prints the numbered list, accepts only digits from the list.
    A default is shown in brackets and accepted by an empty Enter.
    Invalid input is rejected with a message and asked again.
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
        
        if value.isdigit():
            idx = int(value) - 1
            if 0 <= idx < len(choices):
                return choices[idx]
        
        print(f"Error: enter a number from 1 to {len(choices)}")


def prompt_choice(
    input_func: Callable[[str], str],
    prompt: str,
    choices: List[str],
    default: Optional[str] = None,
) -> str:
    """Prompt user to choose from a list of choices (number or exact name)."""
    while True:
        print(prompt)
        for i, choice in enumerate(choices, 1):
            print(f"  {i}. {choice}")
        
        display_prompt = "Choice"
        if default:
            display_prompt += f" [{default}]"
        display_prompt += ": "
        
        value = input_func(display_prompt).strip()
        
        if not value and default:
            return default
        
        # Try as number
        try:
            idx = int(value) - 1
            if 0 <= idx < len(choices):
                return choices[idx]
        except ValueError:
            pass
        
        # Try as direct match
        if value in choices:
            return value
        
        print(f"Error: invalid choice. Enter a number or a name.")


def confirm(input_func: Callable[[str], str], prompt: str, default: bool = True) -> bool:
    """Prompt for yes/no confirmation."""
    default_str = "Y/n" if default else "y/N"
    while True:
        value = input_func(f"{prompt} [{default_str}]: ").strip().lower()
        if not value:
            return default
        if value in ("y", "yes", "да", "д"):
            return True
        if value in ("n", "no", "нет", "н"):
            return False
        print("Error: enter y/n")


def _effective_factor(method: Dict[str, Any]) -> Optional[str]:
    """Effective factor of a method: explicit value or the type table default."""
    if "factor" in method and method["factor"]:
        return method["factor"]
    return default_factor_for_auth_type(method.get("type", ""))


def _effective_role(method: Dict[str, Any]) -> str:
    """Effective role of a method: explicit value or the default 'main'."""
    if "role" in method and method["role"]:
        return method["role"]
    return "main"


def apply_factor_role_defaults(methods: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Apply factor/role defaults to a list of auth_methods (in command-line order).
    - Omitted factor: type table default; for 'other': first if it is the first
      method of the record, otherwise second.
    - Omitted role: 'alternative' when an earlier method of the same record has
      the same effective factor, otherwise 'main'.
    Both fields are always written explicitly.
    """
    result = []
    for index, method in enumerate(methods):
        method = dict(method)
        
        # factor
        if not method.get("factor"):
            default = default_factor_for_auth_type(method.get("type", ""))
            if default is None:
                # 'other' (or unknown type): first if it is the first method, else second
                default = "first" if index == 0 else "second"
            method["factor"] = default
        
        # role
        if not method.get("role"):
            same_factor = any(_effective_factor(m) == method["factor"] for m in result)
            method["role"] = "alternative" if same_factor else "main"
        
        result.append(method)
    return result


def apply_defaults_to_new_method(
    method: Dict[str, Any],
    preceding_methods: List[Dict[str, Any]],
    position: int,
) -> Dict[str, Any]:
    """
    Apply the factor/role defaults of `new` to ONE method that was added or
    replaced (SPEC 2.7). The methods that are not added or replaced keep their
    fields unchanged.

    preceding_methods: the methods that precede the method in the resulting list
    position: the zero-based position of the method in the resulting list
    """
    method = dict(method)
    
    if not method.get("factor"):
        default = default_factor_for_auth_type(method.get("type", ""))
        if default is None:
            # 'other': first if it is the first method of the record, else second
            default = "first" if position == 0 else "second"
        method["factor"] = default
    
    if not method.get("role"):
        same_factor = any(_effective_factor(m) == method["factor"]
                          for m in preceding_methods)
        method["role"] = "alternative" if same_factor else "main"
    
    return method


def run_signin_method_loop(
    input_func: Callable[[str], str],
    criticality: str,
    existing_ids: set,
    predefined_methods: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """
    Run the sign-in method loop.
    Per auth_methods item the order is: type -> factor -> role -> binding fields
    -> rotation fields (only if the method has storage).
    Returns list of auth_methods.
    """
    methods = []
    
    # Add predefined methods from --method (with factor/role defaults applied)
    if predefined_methods:
        for method in predefined_methods:
            errors = validate_method_input(method, "auth_methods", existing_ids)
            if errors:
                raise DialogError(f"Invalid method in --method: {', '.join(errors)}")
            methods.append(method)
        methods = apply_factor_role_defaults(methods)
    
    while True:
        # Show the numbered list of auth_methods types
        print("\nAvailable sign-in method types:")
        for i, t in enumerate(AUTH_TYPE_NUMBERS, 1):
            info = AUTH_METHOD_TYPES[t]
            binding = info["required_binding"]
            factor = info["default_factor"]
            factor_str = f" ({factor} factor)" if factor else ""
            print(f"  {i}. {t}{factor_str} — requires: {binding}")
        
        print("  (empty input — finish)")
        
        value = input_func("\nMethod type number: ").strip()
        if not value:
            break
        
        if not value.isdigit():
            print(f"Error: enter a number from 1 to {len(AUTH_TYPE_NUMBERS)}")
            continue
        
        idx = int(value) - 1
        if not (0 <= idx < len(AUTH_TYPE_NUMBERS)):
            print(f"Error: enter a number from 1 to {len(AUTH_TYPE_NUMBERS)}")
            continue
        
        method_type = AUTH_TYPE_NUMBERS[idx]
        info = AUTH_METHOD_TYPES[method_type]
        required_binding = info["required_binding"]
        
        # Build method interactively
        method = {"type": method_type}
        
        # factor (numbered, default from the type table)
        default_factor = info["default_factor"]
        if default_factor is None:
            # 'other': first if the record has no earlier methods, otherwise second
            default_factor = "first" if not methods else "second"
        method["factor"] = prompt_numbered_menu(
            input_func,
            "Authentication factor:",
            FACTOR_NUMBERS,
            default=default_factor,
        )
        
        # role (numbered, default: alternative if an earlier method has the same factor)
        same_factor = any(_effective_factor(m) == method["factor"] for m in methods)
        default_role = "alternative" if same_factor else "main"
        method["role"] = prompt_numbered_menu(
            input_func,
            "Method role:",
            ROLE_NUMBERS,
            default=default_role,
        )
        
        # Binding fields
        if required_binding == "storage":
            method["storage"] = prompt_numbered_menu(
                input_func,
                "Storage (vault):",
                VAULT_NUMBERS,
                default=default_storage_for_criticality(criticality),
            )
        elif required_binding == "via":
            method["via"] = prompt_with_validation(
                input_func,
                "Via (record ID)",
                lambda v: [] if validate_via_format(v) and v in existing_ids else ["Invalid ID or the record does not exist"],
            )
        elif required_binding == "label":
            method["label"] = prompt_with_validation(
                input_func,
                "Label (identifier)",
                lambda v: [] if validate_label(v) else ["Label must not be empty"],
            )
        elif required_binding == "storage_or_label":
            # passkey: ask storage (Enter skips) and label (Enter skips);
            # at least one of them must be given, otherwise ask again.
            while True:
                storage = prompt_numbered_menu_optional(
                    input_func,
                    "Storage (vault, empty input — skip):",
                    VAULT_NUMBERS,
                )
                label = input_func("Label (identifier, empty input — skip): ").strip()
                if storage:
                    method["storage"] = storage
                if label:
                    method["label"] = label
                if storage or label:
                    break
                print("Error: either storage or label is required")
        elif required_binding == "note":
            method["note"] = prompt_with_validation(
                input_func,
                "Note (description)",
                lambda v: [] if v else ["Note must not be empty"],
            )
        
        # Rotation fields: only for methods that have storage
        if method.get("storage"):
            rot_days = input_func("Rotation days (empty — not set): ").strip()
            if rot_days:
                try:
                    value_days = int(rot_days)
                    if value_days <= 0:
                        print("Error: rotation_days must be positive")
                        continue
                    method["rotation_days"] = value_days
                except ValueError:
                    print("Error: rotation_days must be a number")
                    continue
            
            rotated = input_func("Rotated date (YYYY-MM-DD or 'today', empty — not set): ").strip()
            if rotated:
                try:
                    method["rotated"] = parse_date_input(rotated)
                except ValueError as e:
                    print(f"Error: {e}")
                    continue
        
        # Validate complete method
        errors = validate_method_input(method, "auth_methods", existing_ids)
        if errors:
            for error in errors:
                print(f"Error: {error}")
            continue
        
        methods.append(method)
        print(f"Method added: {method_type}")
    
    return methods


def prompt_numbered_menu_optional(
    input_func: Callable[[str], str],
    prompt: str,
    choices: List[str],
    default: Optional[str] = None,
) -> Optional[str]:
    """
    Numbered menu where an empty Enter skips the question (returns None).
    A default is shown in brackets; empty Enter skips the question entirely.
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
        
        if not value:
            return None
        
        if value.isdigit():
            idx = int(value) - 1
            if 0 <= idx < len(choices):
                return choices[idx]
        
        print(f"Error: enter a number from 1 to {len(choices)}")


def run_recovery_method_loop(
    input_func: Callable[[str], str],
    criticality: str,
    existing_ids: set,
    predefined_methods: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """
    Run the recovery method loop.
    Numbered recovery types; no factor/role questions.
    Returns list of recovery methods.
    """
    methods = []
    
    # Add predefined methods from --recovery
    if predefined_methods:
        for method in predefined_methods:
            if "factor" in method or "role" in method:
                raise DialogError("The keys factor and role are not allowed in --recovery")
            errors = validate_method_input(method, "recovery", existing_ids)
            if errors:
                raise DialogError(f"Invalid method in --recovery: {', '.join(errors)}")
            methods.append(method)
    
    while True:
        print("\nAvailable recovery method types:")
        for i, t in enumerate(RECOVERY_TYPE_NUMBERS, 1):
            info = RECOVERY_METHOD_TYPES[t]
            binding = info["required_binding"]
            print(f"  {i}. {t} — requires: {binding}")
        
        print("  (empty input — finish)")
        
        value = input_func("\nMethod type number: ").strip()
        if not value:
            break
        
        if not value.isdigit():
            print(f"Error: enter a number from 1 to {len(RECOVERY_TYPE_NUMBERS)}")
            continue
        
        idx = int(value) - 1
        if not (0 <= idx < len(RECOVERY_TYPE_NUMBERS)):
            print(f"Error: enter a number from 1 to {len(RECOVERY_TYPE_NUMBERS)}")
            continue
        
        method_type = RECOVERY_TYPE_NUMBERS[idx]
        required_binding = RECOVERY_METHOD_TYPES[method_type]["required_binding"]
        
        # Build method interactively
        method = {"type": method_type}
        
        # Required binding (no factor/role questions in recovery)
        if required_binding == "storage":
            method["storage"] = prompt_numbered_menu(
                input_func,
                "Storage (vault):",
                VAULT_NUMBERS,
                default=default_storage_for_criticality(criticality),
            )
        elif required_binding == "via":
            method["via"] = prompt_with_validation(
                input_func,
                "Via (record ID)",
                lambda v: [] if validate_via_format(v) and v in existing_ids else ["Invalid ID or the record does not exist"],
            )
        elif required_binding == "label":
            method["label"] = prompt_with_validation(
                input_func,
                "Label (identifier)",
                lambda v: [] if validate_label(v) else ["Label must not be empty"],
            )
        elif required_binding == "note":
            method["note"] = prompt_with_validation(
                input_func,
                "Note (description)",
                lambda v: [] if v else ["Note must not be empty"],
            )
        
        # Optional fields for methods with storage
        if method.get("storage"):
            rot_days = input_func("Rotation days (empty — not set): ").strip()
            if rot_days:
                try:
                    value_days = int(rot_days)
                    if value_days <= 0:
                        print("Error: rotation_days must be positive")
                        continue
                    method["rotation_days"] = value_days
                except ValueError:
                    print("Error: rotation_days must be a number")
                    continue
            
            rotated = input_func("Rotated date (YYYY-MM-DD or 'today', empty — not set): ").strip()
            if rotated:
                try:
                    method["rotated"] = parse_date_input(rotated)
                except ValueError as e:
                    print(f"Error: {e}")
                    continue
        
        # Validate complete method
        errors = validate_method_input(method, "recovery", existing_ids)
        if errors:
            for error in errors:
                print(f"Error: {error}")
            continue
        
        methods.append(method)
        print(f"Recovery method added: {method_type}")
    
    return methods


def build_record_from_dialog(
    store,
    service: Optional[str] = None,
    title: Optional[str] = None,
    criticality: Optional[str] = None,
    kind: Optional[str] = None,
    method_specs: Optional[List[str]] = None,
    recovery_specs: Optional[List[str]] = None,
    no_input: bool = False,
    test_inputs: Optional[List[str]] = None,
    input_func: Optional[Callable[[str], str]] = None,
) -> Dict[str, Any]:
    """
    Build a record through interactive dialog or from parameters.
    Returns the record dict (not yet saved).
    Raises DialogError on validation errors or user cancellation.
    """
    store = as_store(store)
    if input_func is None:
        input_func = create_input_provider(no_input, test_inputs)
    existing_ids = get_existing_ids(store)
    
    # Parse predefined methods
    predefined_methods = []
    if method_specs:
        for spec in method_specs:
            predefined_methods.append(parse_method_spec(spec))
    
    predefined_recovery = []
    if recovery_specs:
        for spec in recovery_specs:
            predefined_recovery.append(parse_method_spec(spec))
    
    # --recovery does not accept factor/role
    for method in predefined_recovery:
        if "factor" in method or "role" in method:
            raise DialogError("The keys factor and role are not allowed in --recovery")
    
    # --method values are validated immediately (also in --no-input mode)
    for method in predefined_methods:
        errors = validate_method_input(method, "auth_methods", existing_ids)
        if errors:
            raise DialogError(f"Invalid method in --method: {', '.join(errors)}")
    
    for method in predefined_recovery:
        errors = validate_method_input(method, "recovery", existing_ids)
        if errors:
            raise DialogError(f"Invalid method in --recovery: {', '.join(errors)}")
    
    # Required: service
    if service is None:
        if no_input:
            raise DialogError("Service is required with --no-input")
        service = prompt_with_validation(
            input_func,
            "Service (service name, required)",
            lambda v: [] if v else ["Service is required"]
        )
    
    # Title (required under --no-input per SPEC 2.7)
    if title is None:
        if no_input:
            raise DialogError("Title is required with --no-input")
        title = input_func("Title (record title, empty — not set): ").strip()
        if not title:
            title = service
    
    # Criticality (numbered, no default; required under --no-input)
    if criticality is None:
        if no_input:
            raise DialogError("Criticality is required with --no-input")
        criticality = prompt_numbered_menu(
            input_func,
            "Criticality:",
            CRITICALITY_NUMBERS,
            default=None,
        )
    
    # Optional: kind
    if kind is None:
        if no_input:
            kind = ""
        else:
            kind = input_func("Kind (service type, empty — not set): ").strip()
    
    # Sign-in method loop
    if no_input:
        auth_methods = apply_factor_role_defaults(predefined_methods)
    else:
        auth_methods = run_signin_method_loop(input_func, criticality, existing_ids, predefined_methods)
    
    # Recovery methods
    if no_input:
        recovery = predefined_recovery
    else:
        add_recovery = confirm(input_func, "\nAdd recovery methods?", default=False)
        recovery = []
        if add_recovery:
            recovery = run_recovery_method_loop(input_func, criticality, existing_ids, predefined_recovery)
    
    # Summary
    print("\n--- Summary ---")
    print(f"Service: {service}")
    print(f"Title: {title}")
    print(f"Criticality: {criticality}")
    if kind:
        print(f"Kind: {kind}")
    print(f"Auth methods: {len(auth_methods)}")
    for m in auth_methods:
        print(f"  {m['type']}: {', '.join(f'{k}={v}' for k,v in m.items() if k != 'type')}")
    print(f"Recovery methods: {len(recovery)}")
    for m in recovery:
        print(f"  {m['type']}: {', '.join(f'{k}={v}' for k,v in m.items() if k != 'type')}")
    
    # Confirm creation
    if no_input:
        # In --no-input mode, assume confirmation
        pass
    elif not confirm(input_func, "\nCreate the record?", default=True):
        raise DialogError("Creation cancelled by the user")
    
    # Generate ID
    record_id = generate_id(service, existing_ids)
    today = date.today().isoformat()
    
    # Build record
    record = {
        "schema_version": 1,
        "id": record_id,
        "title": title,
        "service": service,
        "kind": kind,
        "status": "active",
        "criticality": criticality,
        "created": today,
        "auth_methods": auth_methods,
        "recovery": recovery,
        "notes": ""
    }
    
    return record


# =============================================================================
# Display helpers (show, edit summary)
# =============================================================================

def _format_value(value: Any) -> str:
    """Format a value for display."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str) and value == "":
        return '""'
    return str(value)


def format_method_line(method: Dict[str, Any]) -> str:
    """
    Format a method as one line: "type key=value ...".
    The keys are printed in the key order of 2.5, unknown keys last.
    """
    if not isinstance(method, dict):
        return _format_value(method)

    parts = []
    method_type = method.get("type")
    if method_type is not None:
        parts.append(_format_value(method_type))

    known = [key for key in METHOD_KEY_ORDER if key in method]
    unknown = [key for key in method if key not in METHOD_KEY_ORDER]

    for key in known + unknown:
        if key == "type":
            continue
        parts.append(f"{key}={_format_value(method[key])}")

    return " ".join(parts)


def format_record_for_display(record: Dict[str, Any]) -> str:
    """
    Format the whole record for display (show).
    Known fields come first, unknown fields (W01) after them.
    Method lines carry the zero-based index within their section.
    """
    lines = []

    known = [key for key in TOP_LEVEL_KEY_ORDER if key in record]
    unknown = [key for key in record if key not in TOP_LEVEL_KEY_ORDER]

    # Top-level fields except the sections and the archive block
    for key in known:
        if key in ("auth_methods", "recovery", "archive"):
            continue
        lines.append(f"{key}: {_format_value(record[key])}")

    # The archive block (archived records)
    if "archive" in known:
        archive = record["archive"]
        if isinstance(archive, dict):
            lines.append("archive:")
            for key, value in archive.items():
                lines.append(f"  {key}: {_format_value(value)}")
        else:
            lines.append(f"archive: {_format_value(archive)}")

    # The sections
    for section in ("auth_methods", "recovery"):
        methods = record.get(section)
        if not isinstance(methods, list):
            methods = []
        lines.append(f"{section}:")
        if not methods:
            lines.append("  (none)")
            continue
        for index, method in enumerate(methods):
            lines.append(f"  [{index}] {format_method_line(method)}")

    # Unknown top-level fields
    for key in unknown:
        lines.append(f"{key}: {_format_value(record[key])}")

    return "\n".join(lines)


# =============================================================================
# Edit dialog
# =============================================================================

def _prompt_method_index(
    input_func: Callable[[str], str],
    methods: List[Dict[str, Any]],
    prompt: str,
) -> int:
    """
    Ask the user to pick a method by its displayed zero-based index.
    Only the displayed indexes are accepted; anything else is re-asked.
    """
    while True:
        for index, method in enumerate(methods):
            print(f"  [{index}] {format_method_line(method)}")

        value = input_func(prompt).strip()

        if value.isdigit():
            index = int(value)
            if 0 <= index < len(methods):
                return index

        print(f"Error: enter an index from 0 to {len(methods) - 1}")


def _build_auth_method_interactively(
    input_func: Callable[[str], str],
    criticality: str,
    existing_ids: set,
    preceding_methods: List[Dict[str, Any]],
    position: int,
) -> Dict[str, Any]:
    """
    Build one auth method interactively (the sub-dialog of the loops of new).
    The type menu is entered directly (no loop): the caller asks for it.

    preceding_methods: the methods that precede the new method in the
    resulting list (used for the factor/role defaults of `new`).
    position: the zero-based position of the method in the resulting list.
    """
    method_type = _prompt_auth_type(input_func)
    info = AUTH_METHOD_TYPES[method_type]
    required_binding = info["required_binding"]

    method = {"type": method_type}

    # factor (numbered, default from the type table)
    default_factor = info["default_factor"]
    if default_factor is None:
        # 'other': first if the record has no earlier methods, otherwise second
        default_factor = "first" if not preceding_methods else "second"
    method["factor"] = prompt_numbered_menu(
        input_func,
        "Authentication factor:",
        FACTOR_NUMBERS,
        default=default_factor,
    )

    # role (numbered, default: alternative if an earlier method has the same factor)
    same_factor = any(_effective_factor(m) == method["factor"] for m in preceding_methods)
    default_role = "alternative" if same_factor else "main"
    method["role"] = prompt_numbered_menu(
        input_func,
        "Method role:",
        ROLE_NUMBERS,
        default=default_role,
    )

    # Binding fields
    if required_binding == "storage":
        method["storage"] = prompt_numbered_menu(
            input_func,
            "Storage (vault):",
            VAULT_NUMBERS,
            default=default_storage_for_criticality(criticality),
        )
    elif required_binding == "via":
        method["via"] = prompt_with_validation(
            input_func,
            "Via (record ID)",
            lambda v: [] if validate_via_format(v) and v in existing_ids else ["Invalid ID or the record does not exist"],
        )
    elif required_binding == "label":
        method["label"] = prompt_with_validation(
            input_func,
            "Label (identifier)",
            lambda v: [] if validate_label(v) else ["Label must not be empty"],
        )
    elif required_binding == "storage_or_label":
        while True:
            storage = prompt_numbered_menu_optional(
                input_func,
                "Storage (vault, empty input — skip):",
                VAULT_NUMBERS,
            )
            label = input_func("Label (identifier, empty input — skip): ").strip()
            if storage:
                method["storage"] = storage
            if label:
                method["label"] = label
            if storage or label:
                break
            print("Error: either storage or label is required")
    elif required_binding == "note":
        method["note"] = prompt_with_validation(
            input_func,
            "Note (description)",
            lambda v: [] if v else ["Note must not be empty"],
        )

    # Rotation fields: only for methods that have storage
    if method.get("storage"):
        rot_days = input_func("Rotation days (empty — not set): ").strip()
        if rot_days:
            try:
                value_days = int(rot_days)
                if value_days <= 0:
                    print("Error: rotation_days must be positive")
                else:
                    method["rotation_days"] = value_days
            except ValueError:
                print("Error: rotation_days must be a number")

        rotated = input_func("Rotated date (YYYY-MM-DD or 'today', empty — not set): ").strip()
        if rotated:
            try:
                method["rotated"] = parse_date_input(rotated)
            except ValueError as e:
                print(f"Error: {e}")

    return method


def _prompt_auth_type(input_func: Callable[[str], str]) -> str:
    """Ask for an auth method type (numbered menu, no empty Enter)."""
    while True:
        print("\nAvailable sign-in method types:")
        for i, t in enumerate(AUTH_TYPE_NUMBERS, 1):
            info = AUTH_METHOD_TYPES[t]
            binding = info["required_binding"]
            factor = info["default_factor"]
            factor_str = f" ({factor} factor)" if factor else ""
            print(f"  {i}. {t}{factor_str} — requires: {binding}")

        value = input_func("\nMethod type number: ").strip()
        if value.isdigit():
            idx = int(value) - 1
            if 0 <= idx < len(AUTH_TYPE_NUMBERS):
                return AUTH_TYPE_NUMBERS[idx]
        print(f"Error: enter a number from 1 to {len(AUTH_TYPE_NUMBERS)}")


def _prompt_recovery_type(input_func: Callable[[str], str]) -> str:
    """Ask for a recovery method type (numbered menu, no empty Enter)."""
    while True:
        print("\nAvailable recovery method types:")
        for i, t in enumerate(RECOVERY_TYPE_NUMBERS, 1):
            info = RECOVERY_METHOD_TYPES[t]
            binding = info["required_binding"]
            print(f"  {i}. {t} — requires: {binding}")

        value = input_func("\nMethod type number: ").strip()
        if value.isdigit():
            idx = int(value) - 1
            if 0 <= idx < len(RECOVERY_TYPE_NUMBERS):
                return RECOVERY_TYPE_NUMBERS[idx]
        print(f"Error: enter a number from 1 to {len(RECOVERY_TYPE_NUMBERS)}")


def _build_recovery_method_interactively(
    input_func: Callable[[str], str],
    criticality: str,
    existing_ids: set,
) -> Dict[str, Any]:
    """Build one recovery method interactively (the sub-dialog of new)."""
    method_type = _prompt_recovery_type(input_func)
    required_binding = RECOVERY_METHOD_TYPES[method_type]["required_binding"]

    method = {"type": method_type}

    if required_binding == "storage":
        method["storage"] = prompt_numbered_menu(
            input_func,
            "Storage (vault):",
            VAULT_NUMBERS,
            default=default_storage_for_criticality(criticality),
        )
    elif required_binding == "via":
        method["via"] = prompt_with_validation(
            input_func,
            "Via (record ID)",
            lambda v: [] if validate_via_format(v) and v in existing_ids else ["Invalid ID or the record does not exist"],
        )
    elif required_binding == "label":
        method["label"] = prompt_with_validation(
            input_func,
            "Label (identifier)",
            lambda v: [] if validate_label(v) else ["Label must not be empty"],
        )
    elif required_binding == "note":
        method["note"] = prompt_with_validation(
            input_func,
            "Note (description)",
            lambda v: [] if v else ["Note must not be empty"],
        )

    # Optional fields for methods with storage
    if method.get("storage"):
        rot_days = input_func("Rotation days (empty — not set): ").strip()
        if rot_days:
            try:
                value_days = int(rot_days)
                if value_days <= 0:
                    print("Error: rotation_days must be positive")
                else:
                    method["rotation_days"] = value_days
            except ValueError:
                print("Error: rotation_days must be a number")

        rotated = input_func("Rotated date (YYYY-MM-DD or 'today', empty — not set): ").strip()
        if rotated:
            try:
                method["rotated"] = parse_date_input(rotated)
            except ValueError as e:
                print(f"Error: {e}")

    return method


def _prompt_text(
    input_func: Callable[[str], str],
    prompt: str,
    current: Optional[str],
    allow_clear: bool = False,
    required: bool = False,
) -> Tuple[bool, Optional[str]]:
    """
    Ask for a text value. The current value is the default (empty Enter keeps it).
    For kind and notes the input '-' clears the field.
    title and service must stay non-empty.
    Returns (changed, value): changed is False when the value was kept.
    """
    while True:
        display_prompt = prompt
        if current:
            display_prompt += f" [{current}]"
        display_prompt += ": "

        value = input_func(display_prompt).strip()

        if not value:
            # An empty Enter keeps the current value
            if current is not None:
                return False, current
            if required:
                print("Error: the value must not be empty")
                continue
            return False, current

        if allow_clear and value == "-":
            return True, ""

        return True, value


def run_edit_dialog(
    store,
    record: Dict[str, Any],
    existing_ids: set,
    no_input: bool = False,
    input_func: Optional[Callable[[str], str]] = None,
) -> Tuple[Dict[str, Any], List[str]]:
    """
    Run the edit dialog (SPEC 2.7).
    Shows the record as by `show`, then the menu "Edit actions" (1 to 11).
    The chosen action is executed in memory, then the menu is shown again;
    an empty Enter finishes.
    Returns (new_record, changes).
    """
    if input_func is None:
        input_func = create_input_provider(no_input)

    new_record = copy.deepcopy(record)
    changes: List[str] = []

    criticality = new_record.get("criticality", "trivial")

    while True:
        # Show the record as by show
        print("\n--- Record ---")
        print(format_record_for_display(new_record))

        # The menu "Edit actions"
        print("\nEdit actions:")
        for i, action in enumerate(EDIT_ACTION_NUMBERS, 1):
            print(f"  {i}. {action}")
        print("  (empty input — finish)")

        value = input_func("\nAction number: ").strip()
        if not value:
            break

        if not value.isdigit():
            print(f"Error: enter a number from 1 to {len(EDIT_ACTION_NUMBERS)}")
            continue

        action_number = int(value)
        if not (1 <= action_number <= len(EDIT_ACTION_NUMBERS)):
            print(f"Error: enter a number from 1 to {len(EDIT_ACTION_NUMBERS)}")
            continue

        action = EDIT_ACTION_NUMBERS[action_number - 1]

        # --- Actions 1 to 5: scalar fields ---
        if action == "title":
            old = new_record.get("title")
            changed, new_value = _prompt_text(input_func, "Title", old, required=True)
            if changed and new_value != old:
                new_record["title"] = new_value
                changes.append(f"title: {old!r} -> {new_value!r}")
        elif action == "service":
            old = new_record.get("service")
            changed, new_value = _prompt_text(input_func, "Service", old, required=True)
            if changed and new_value != old:
                new_record["service"] = new_value
                changes.append(f"service: {old!r} -> {new_value!r}")
        elif action == "kind":
            old = new_record.get("kind")
            changed, new_value = _prompt_text(input_func, "Kind", old, allow_clear=True)
            if changed and new_value != old:
                if new_value == "":
                    new_record.pop("kind", None)
                else:
                    new_record["kind"] = new_value
                changes.append(f"kind: {old!r} -> {new_value!r}")
        elif action == "criticality":
            old = new_record.get("criticality")
            new_value = prompt_numbered_menu(
                input_func,
                "Criticality:",
                CRITICALITY_NUMBERS,
                default=old,
            )
            if new_value != old:
                new_record["criticality"] = new_value
                criticality = new_value
                changes.append(f"criticality: {old!r} -> {new_value!r}")
        elif action == "notes":
            old = new_record.get("notes")
            changed, new_value = _prompt_text(input_func, "Notes", old, allow_clear=True)
            if changed and new_value != old:
                if new_value == "":
                    new_record.pop("notes", None)
                else:
                    new_record["notes"] = new_value
                changes.append(f"notes: {old!r} -> {new_value!r}")

        # --- Action 6: add a sign-in method ---
        elif action == "add sign-in method":
            methods = new_record.get("auth_methods")
            if not isinstance(methods, list):
                methods = []
            method = _build_auth_method_interactively(
                input_func, criticality, existing_ids, methods, len(methods))
            errors = validate_method_input(method, "auth_methods", existing_ids)
            if errors:
                for error in errors:
                    print(f"Error: {error}")
                continue
            methods.append(method)
            new_record["auth_methods"] = methods
            changes.append(
                f"auth_methods[{len(methods) - 1}]: (added) "
                f"{format_method_line(method)}")

        # --- Action 7: replace a sign-in method ---
        elif action == "replace sign-in method":
            methods = new_record.get("auth_methods")
            if not isinstance(methods, list):
                methods = []
            if not methods:
                print("Error: the record has no sign-in methods")
                continue
            index = _prompt_method_index(
                input_func, methods, "\nMethod index to replace: ")
            method = _build_auth_method_interactively(
                input_func, criticality, existing_ids, methods[:index], index)
            errors = validate_method_input(method, "auth_methods", existing_ids)
            if errors:
                for error in errors:
                    print(f"Error: {error}")
                continue
            old = methods[index]
            methods[index] = method
            new_record["auth_methods"] = methods
            changes.append(
                f"auth_methods[{index}]: {format_method_line(old)} -> "
                f"{format_method_line(method)}")

        # --- Action 8: remove a sign-in method ---
        elif action == "remove sign-in method":
            methods = new_record.get("auth_methods")
            if not isinstance(methods, list):
                methods = []
            if not methods:
                print("Error: the record has no sign-in methods")
                continue
            index = _prompt_method_index(
                input_func, methods, "\nMethod index to remove: ")
            if not confirm(input_func, "Delete the method?", default=False):
                print("The method was not deleted")
                continue
            old = methods[index]
            del methods[index]
            new_record["auth_methods"] = methods
            changes.append(
                f"auth_methods[{index}]: {format_method_line(old)} -> (removed)")

        # --- Action 9: add a recovery method ---
        elif action == "add recovery method":
            methods = new_record.get("recovery")
            if not isinstance(methods, list):
                methods = []
            method = _build_recovery_method_interactively(
                input_func, criticality, existing_ids)
            errors = validate_method_input(method, "recovery", existing_ids)
            if errors:
                for error in errors:
                    print(f"Error: {error}")
                continue
            methods.append(method)
            new_record["recovery"] = methods
            changes.append(
                f"recovery[{len(methods) - 1}]: (added) "
                f"{format_method_line(method)}")

        # --- Action 10: replace a recovery method ---
        elif action == "replace recovery method":
            methods = new_record.get("recovery")
            if not isinstance(methods, list):
                methods = []
            if not methods:
                print("Error: the record has no recovery methods")
                continue
            index = _prompt_method_index(
                input_func, methods, "\nMethod index to replace: ")
            method = _build_recovery_method_interactively(
                input_func, criticality, existing_ids)
            errors = validate_method_input(method, "recovery", existing_ids)
            if errors:
                for error in errors:
                    print(f"Error: {error}")
                continue
            old = methods[index]
            methods[index] = method
            new_record["recovery"] = methods
            changes.append(
                f"recovery[{index}]: {format_method_line(old)} -> "
                f"{format_method_line(method)}")

        # --- Action 11: remove a recovery method ---
        elif action == "remove recovery method":
            methods = new_record.get("recovery")
            if not isinstance(methods, list):
                methods = []
            if not methods:
                print("Error: the record has no recovery methods")
                continue
            index = _prompt_method_index(
                input_func, methods, "\nMethod index to remove: ")
            if not confirm(input_func, "Delete the method?", default=False):
                print("The method was not deleted")
                continue
            old = methods[index]
            del methods[index]
            new_record["recovery"] = methods
            changes.append(
                f"recovery[{index}]: {format_method_line(old)} -> (removed)")

    # The defaults for factor and role of the added/replaced auth methods are
    # applied when the method is created (see _build_auth_method_interactively).
    return new_record, changes
