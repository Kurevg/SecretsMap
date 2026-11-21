"""
Dialog utilities: input wrappers, --method/--recovery parsing, numbered menus,
sign-in method loop, recovery loop.
"""
import sys
from typing import List, Dict, Any, Optional, Tuple, Callable
from datetime import date

from .model import (
    AUTH_METHOD_TYPES, RECOVERY_METHOD_TYPES, VALID_STORAGE, VALID_FACTORS, VALID_ROLES,
    AUTH_TYPE_NUMBERS, RECOVERY_TYPE_NUMBERS, VAULT_NUMBERS, CRITICALITY_NUMBERS,
    FACTOR_NUMBERS, ROLE_NUMBERS,
    required_binding_for_type, method_has_storage, default_factor_for_auth_type,
    validate_storage, validate_via_format, validate_label, validate_rotation_days,
    validate_factor, validate_role, parse_date_input, generate_id,
    default_storage_for_criticality, is_valid_method_type
)
from .store import get_existing_ids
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


def validate_method_input(method: Dict[str, Any], section: str, existing_ids: set) -> List[str]:
    """
    Validate a method input immediately.
    Returns list of error messages (empty if valid).
    """
    errors = []
    method_type = method.get("type")
    
    if not method_type:
        errors.append("Тип метода обязателен")
        return errors
    
    if not is_valid_method_type(method_type, section):
        errors.append(f"Неизвестный тип метода: {method_type}")
        return errors
    
    # Check required binding
    required_binding = required_binding_for_type(method_type, section)
    if required_binding == "storage":
        if not method.get("storage"):
            errors.append(f"Для типа {method_type} обязательно поле storage")
        elif not validate_storage(method["storage"]):
            errors.append(f"Недопустимое значение storage: {method['storage']}")
    elif required_binding == "via":
        if not method.get("via"):
            errors.append(f"Для типа {method_type} обязательное поле via")
        elif not validate_via_format(method["via"]):
            errors.append(f"Via должен быть в формате ID: {method['via']}")
        elif method["via"] not in existing_ids:
            errors.append(f"Via ссылается на несуществующую запись: {method['via']}")
    elif required_binding == "label":
        if not method.get("label") or not validate_label(method["label"]):
            errors.append(f"Для типа {method_type} обязательное поле label (непустое)")
    elif required_binding == "storage_or_label":
        has_storage = method.get("storage") and validate_storage(method["storage"])
        has_label = method.get("label") and validate_label(method["label"])
        if not has_storage and not has_label:
            errors.append(f"Для типа {method_type} обязательно поле storage или label")
    elif required_binding == "note":
        if not method.get("note"):
            errors.append(f"Для типа {method_type} обязательное поле note")
    
    # Validate optional fields
    if "storage" in method and method["storage"]:
        if not validate_storage(method["storage"]):
            errors.append(f"Недопустимое значение storage: {method['storage']}")
        if method_type == "hardware_key":
            errors.append("Поле storage недопустимо для hardware_key")
    
    if "via" in method and method["via"]:
        if not validate_via_format(method["via"]):
            errors.append(f"Via должен быть в формате ID: {method['via']}")
        elif method["via"] not in existing_ids:
            errors.append(f"Via ссылается на несуществующую запись: {method['via']}")
    
    if "label" in method and method["label"]:
        if not validate_label(method["label"]):
            errors.append("Label не может быть пустым")
    
    if "rotation_days" in method:
        if not validate_rotation_days(method["rotation_days"]):
            errors.append("rotation_days должен быть положительным целым числом")
        if not method_has_storage(method_type, section):
            errors.append("rotation_days допустим только для методов с storage")
    
    if "rotated" in method and method["rotated"]:
        try:
            parse_date_input(method["rotated"])
        except ValueError:
            errors.append("rotated должен быть в формате YYYY-MM-DD или 'today'")
        if not method_has_storage(method_type, section):
            errors.append("rotated допустим только для методов с storage")
    
    if "factor" in method and method["factor"]:
        if section != "auth_methods":
            errors.append("factor допустим только в auth_methods")
        elif not validate_factor(method["factor"]):
            errors.append(f"Недопустимое значение factor: {method['factor']}")
    
    if "role" in method and method["role"]:
        if section != "auth_methods":
            errors.append("role допустим только в auth_methods")
        elif not validate_role(method["role"]):
            errors.append(f"Недопустимое значение role: {method['role']}")
    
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
            print(f"Ошибка: {error}")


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
        
        display_prompt = "Выбор"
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
        
        print(f"Ошибка: введите номер от 1 до {len(choices)}")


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
        
        display_prompt = "Выбор"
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
        
        print(f"Ошибка: недопустимый выбор. Введите номер или название.")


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
        print("Ошибка: введите y/n")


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
                raise DialogError(f"Неверный метод из --method: {', '.join(errors)}")
            methods.append(method)
        methods = apply_factor_role_defaults(methods)
    
    while True:
        # Show the numbered list of auth_methods types
        print("\nДоступные типы методов входа:")
        for i, t in enumerate(AUTH_TYPE_NUMBERS, 1):
            info = AUTH_METHOD_TYPES[t]
            binding = info["required_binding"]
            factor = info["default_factor"]
            factor_str = f" ({factor} фактор)" if factor else ""
            print(f"  {i}. {t}{factor_str} — требует: {binding}")
        
        print("  (пустой ввод — завершить)")
        
        value = input_func("\nНомер типа метода: ").strip()
        if not value:
            break
        
        if not value.isdigit():
            print(f"Ошибка: введите номер от 1 до {len(AUTH_TYPE_NUMBERS)}")
            continue
        
        idx = int(value) - 1
        if not (0 <= idx < len(AUTH_TYPE_NUMBERS)):
            print(f"Ошибка: введите номер от 1 до {len(AUTH_TYPE_NUMBERS)}")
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
            "Фактор аутентификации:",
            FACTOR_NUMBERS,
            default=default_factor,
        )
        
        # role (numbered, default: alternative if an earlier method has the same factor)
        same_factor = any(_effective_factor(m) == method["factor"] for m in methods)
        default_role = "alternative" if same_factor else "main"
        method["role"] = prompt_numbered_menu(
            input_func,
            "Роль метода:",
            ROLE_NUMBERS,
            default=default_role,
        )
        
        # Binding fields
        if required_binding == "storage":
            method["storage"] = prompt_numbered_menu(
                input_func,
                "Хранилище (vault):",
                VAULT_NUMBERS,
                default=default_storage_for_criticality(criticality),
            )
        elif required_binding == "via":
            method["via"] = prompt_with_validation(
                input_func,
                "Via (ID записи)",
                lambda v: [] if validate_via_format(v) and v in existing_ids else ["Недопустимый ID или запись не существует"],
            )
        elif required_binding == "label":
            method["label"] = prompt_with_validation(
                input_func,
                "Label (идентификатор)",
                lambda v: [] if validate_label(v) else ["Label не может быть пустым"],
            )
        elif required_binding == "storage_or_label":
            # passkey: ask storage (Enter skips) and label (Enter skips);
            # at least one of them must be given, otherwise ask again.
            while True:
                storage = prompt_numbered_menu_optional(
                    input_func,
                    "Хранилище (vault, пустой ввод — пропустить):",
                    VAULT_NUMBERS,
                )
                label = input_func("Label (идентификатор, пустой ввод — пропустить): ").strip()
                if storage:
                    method["storage"] = storage
                if label:
                    method["label"] = label
                if storage or label:
                    break
                print("Ошибка: нужен либо storage, либо label")
        elif required_binding == "note":
            method["note"] = prompt_with_validation(
                input_func,
                "Note (описание)",
                lambda v: [] if v else ["Note не может быть пустым"],
            )
        
        # Rotation fields: only for methods that have storage
        if method.get("storage"):
            rot_days = input_func("Rotation days (пусто — не задано): ").strip()
            if rot_days:
                try:
                    value_days = int(rot_days)
                    if value_days <= 0:
                        print("Ошибка: rotation_days должен быть положительным")
                        continue
                    method["rotation_days"] = value_days
                except ValueError:
                    print("Ошибка: rotation_days должен быть числом")
                    continue
            
            rotated = input_func("Rotated date (YYYY-MM-DD или 'today', пусто — не задано): ").strip()
            if rotated:
                try:
                    method["rotated"] = parse_date_input(rotated)
                except ValueError as e:
                    print(f"Ошибка: {e}")
                    continue
        
        # Validate complete method
        errors = validate_method_input(method, "auth_methods", existing_ids)
        if errors:
            for error in errors:
                print(f"Ошибка: {error}")
            continue
        
        methods.append(method)
        print(f"Добавлен метод: {method_type}")
    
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
        
        display_prompt = "Выбор"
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
        
        print(f"Ошибка: введите номер от 1 до {len(choices)}")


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
                raise DialogError("В --recovery недопустимы ключи factor и role")
            errors = validate_method_input(method, "recovery", existing_ids)
            if errors:
                raise DialogError(f"Неверный метод из --recovery: {', '.join(errors)}")
            methods.append(method)
    
    while True:
        print("\nДоступные типы методов восстановления:")
        for i, t in enumerate(RECOVERY_TYPE_NUMBERS, 1):
            info = RECOVERY_METHOD_TYPES[t]
            binding = info["required_binding"]
            print(f"  {i}. {t} — требует: {binding}")
        
        print("  (пустой ввод — завершить)")
        
        value = input_func("\nНомер типа метода: ").strip()
        if not value:
            break
        
        if not value.isdigit():
            print(f"Ошибка: введите номер от 1 до {len(RECOVERY_TYPE_NUMBERS)}")
            continue
        
        idx = int(value) - 1
        if not (0 <= idx < len(RECOVERY_TYPE_NUMBERS)):
            print(f"Ошибка: введите номер от 1 до {len(RECOVERY_TYPE_NUMBERS)}")
            continue
        
        method_type = RECOVERY_TYPE_NUMBERS[idx]
        required_binding = RECOVERY_METHOD_TYPES[method_type]["required_binding"]
        
        # Build method interactively
        method = {"type": method_type}
        
        # Required binding (no factor/role questions in recovery)
        if required_binding == "storage":
            method["storage"] = prompt_numbered_menu(
                input_func,
                "Хранилище (vault):",
                VAULT_NUMBERS,
                default=default_storage_for_criticality(criticality),
            )
        elif required_binding == "via":
            method["via"] = prompt_with_validation(
                input_func,
                "Via (ID записи)",
                lambda v: [] if validate_via_format(v) and v in existing_ids else ["Недопустимый ID или запись не существует"],
            )
        elif required_binding == "label":
            method["label"] = prompt_with_validation(
                input_func,
                "Label (идентификатор)",
                lambda v: [] if validate_label(v) else ["Label не может быть пустым"],
            )
        elif required_binding == "note":
            method["note"] = prompt_with_validation(
                input_func,
                "Note (описание)",
                lambda v: [] if v else ["Note не может быть пустым"],
            )
        
        # Optional fields for methods with storage
        if method.get("storage"):
            rot_days = input_func("Rotation days (пусто — не задано): ").strip()
            if rot_days:
                try:
                    value_days = int(rot_days)
                    if value_days <= 0:
                        print("Ошибка: rotation_days должен быть положительным")
                        continue
                    method["rotation_days"] = value_days
                except ValueError:
                    print("Ошибка: rotation_days должен быть числом")
                    continue
            
            rotated = input_func("Rotated date (YYYY-MM-DD или 'today', пусто — не задано): ").strip()
            if rotated:
                try:
                    method["rotated"] = parse_date_input(rotated)
                except ValueError as e:
                    print(f"Ошибка: {e}")
                    continue
        
        # Validate complete method
        errors = validate_method_input(method, "recovery", existing_ids)
        if errors:
            for error in errors:
                print(f"Ошибка: {error}")
            continue
        
        methods.append(method)
        print(f"Добавлен метод восстановления: {method_type}")
    
    return methods


def build_record_from_dialog(
    catalog_dir,
    service: Optional[str] = None,
    title: Optional[str] = None,
    criticality: Optional[str] = None,
    kind: Optional[str] = None,
    method_specs: Optional[List[str]] = None,
    recovery_specs: Optional[List[str]] = None,
    no_input: bool = False,
    test_inputs: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Build a record through interactive dialog or from parameters.
    Returns the record dict (not yet saved).
    Raises DialogError on validation errors or user cancellation.
    """
    input_func = create_input_provider(no_input, test_inputs)
    existing_ids = get_existing_ids(catalog_dir)
    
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
            raise DialogError("В --recovery недопустимы ключи factor и role")
    
    # --method values are validated immediately (also in --no-input mode)
    for method in predefined_methods:
        errors = validate_method_input(method, "auth_methods", existing_ids)
        if errors:
            raise DialogError(f"Неверный метод из --method: {', '.join(errors)}")
    
    for method in predefined_recovery:
        errors = validate_method_input(method, "recovery", existing_ids)
        if errors:
            raise DialogError(f"Неверный метод из --recovery: {', '.join(errors)}")
    
    # Required: service
    if service is None:
        if no_input:
            raise DialogError("Service обязателен при --no-input")
        service = prompt_with_validation(
            input_func,
            "Service (название сервиса, обязательно)",
            lambda v: [] if v else ["Service обязателен"]
        )
    
    # Title (required under --no-input per SPEC 2.7)
    if title is None:
        if no_input:
            raise DialogError("Title обязателен при --no-input")
        title = input_func("Title (название записи, пусто — не задано): ").strip()
        if not title:
            title = service
    
    # Criticality (numbered, no default; required under --no-input)
    if criticality is None:
        if no_input:
            raise DialogError("Criticality обязательна при --no-input")
        criticality = prompt_numbered_menu(
            input_func,
            "Критичность:",
            CRITICALITY_NUMBERS,
            default=None,
        )
    
    # Optional: kind
    if kind is None:
        if no_input:
            kind = ""
        else:
            kind = input_func("Kind (тип сервиса, пусто — не задано): ").strip()
    
    # Sign-in method loop
    if no_input:
        auth_methods = apply_factor_role_defaults(predefined_methods)
    else:
        auth_methods = run_signin_method_loop(input_func, criticality, existing_ids, predefined_methods)
    
    # Recovery methods
    if no_input:
        recovery = predefined_recovery
    else:
        add_recovery = confirm(input_func, "\nДобавить методы восстановления?", default=False)
        recovery = []
        if add_recovery:
            recovery = run_recovery_method_loop(input_func, criticality, existing_ids, predefined_recovery)
    
    # Summary
    print("\n--- Сводка ---")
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
    elif not confirm(input_func, "\nСоздать запись?", default=True):
        raise DialogError("Создание отменено пользователем")
    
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
