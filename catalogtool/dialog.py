"""
Dialog utilities: input wrappers, --method/--recovery parsing, sign-in method loop, recovery loop.
"""
import sys
from typing import List, Dict, Any, Optional, Tuple, Callable
from datetime import date

from .model import (
    AUTH_METHOD_TYPES, RECOVERY_METHOD_TYPES, VALID_STORAGE, VALID_ROLES,
    required_binding_for_type, method_has_storage, default_role_for_auth_type,
    validate_storage, validate_via_format, validate_label, validate_rotation_days,
    validate_role, validate_required, parse_date_input, generate_id,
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
            elif key == "required":
                value = value.lower() in ("true", "yes", "1", "y")
            elif key in ("role", "storage", "via", "label", "note"):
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
    
    if "role" in method and method["role"]:
        if section != "auth_methods":
            errors.append("role допустим только в auth_methods")
        elif not validate_role(method["role"]):
            errors.append(f"Недопустимое значение role: {method['role']}")
    
    if "required" in method:
        if section != "auth_methods":
            errors.append("required допустим только в auth_methods")
        elif not validate_required(method["required"]):
            errors.append("required должен быть булевым значением")
    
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


def prompt_choice(
    input_func: Callable[[str], str],
    prompt: str,
    choices: List[str],
    default: Optional[str] = None,
) -> str:
    """Prompt user to choose from a list of choices."""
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


def run_signin_method_loop(
    input_func: Callable[[str], str],
    criticality: str,
    existing_ids: set,
    predefined_methods: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """
    Run the sign-in method loop.
    Returns list of auth_methods.
    """
    methods = []
    
    # Add predefined methods from --method
    if predefined_methods:
        for method in predefined_methods:
            errors = validate_method_input(method, "auth_methods", existing_ids)
            if errors:
                raise DialogError(f"Неверный метод из --method: {', '.join(errors)}")
            methods.append(method)
    
    # Show available types
    auth_types = list(AUTH_METHOD_TYPES.keys())
    
    while True:
        print("\nДоступные типы методов входа:")
        for t in auth_types:
            info = AUTH_METHOD_TYPES[t]
            binding = info["required_binding"]
            role = info["default_role"]
            role_str = f" ({role} фактор)" if role else ""
            print(f"  {t}{role_str} — требует: {binding}")
        
        print("  (пустой ввод — завершить)")
        
        method_type = input_func("\nТип метода: ").strip()
        if not method_type:
            break
        
        if not is_valid_method_type(method_type, "auth_methods"):
            print(f"Ошибка: неизвестный тип метода: {method_type}")
            continue
        
        # Build method interactively
        method = {"type": method_type}
        info = AUTH_METHOD_TYPES[method_type]
        required_binding = info["required_binding"]
        default_role = info["default_role"]
        
        # Required binding
        if required_binding == "storage":
            storage = prompt_with_validation(
                input_func,
                f"Storage (vault1/vault2/vault3)",
                lambda v: [] if validate_storage(v) else ["Недопустимый storage"],
                default=default_storage_for_criticality(criticality)
            )
            method["storage"] = storage
        elif required_binding == "via":
            via = prompt_with_validation(
                input_func,
                f"Via (ID записи)",
                lambda v: [] if validate_via_format(v) and v in existing_ids else ["Недопустимый ID или запись не существует"],
            )
            method["via"] = via
        elif required_binding == "label":
            label = prompt_with_validation(
                input_func,
                f"Label (идентификатор)",
                lambda v: [] if validate_label(v) else ["Label не может быть пустым"],
            )
            method["label"] = label
        elif required_binding == "storage_or_label":
            # Ask which one
            choice = prompt_choice(input_func, "Выберите binding:", ["storage", "label"])
            if choice == "storage":
                storage = prompt_with_validation(
                    input_func,
                    f"Storage (vault1/vault2/vault3)",
                    lambda v: [] if validate_storage(v) else ["Недопустимый storage"],
                    default=default_storage_for_criticality(criticality)
                )
                method["storage"] = storage
            else:
                label = prompt_with_validation(
                    input_func,
                    f"Label (идентификатор)",
                    lambda v: [] if validate_label(v) else ["Label не может быть пустым"],
                )
                method["label"] = label
        elif required_binding == "note":
            note = prompt_with_validation(
                input_func,
                f"Note (описание)",
                lambda v: [] if v else ["Note не может быть пустым"],
            )
            method["note"] = note
        
        # Optional fields for methods with storage
        if method_has_storage(method_type, "auth_methods"):
            # rotation_days
            rot_days = input_func("Rotation days (пусто — не задано): ").strip()
            if rot_days:
                try:
                    method["rotation_days"] = int(rot_days)
                    if method["rotation_days"] <= 0:
                        print("Ошибка: rotation_days должен быть положительным")
                        continue
                except ValueError:
                    print("Ошибка: rotation_days должен быть числом")
                    continue
            
            # rotated
            rotated = input_func("Rotated date (YYYY-MM-DD или 'today', пусто — не задано): ").strip()
            if rotated:
                try:
                    method["rotated"] = parse_date_input(rotated)
                except ValueError as e:
                    print(f"Ошибка: {e}")
                    continue
        
        # role and required (optional, with defaults)
        if default_role:
            role_input = input_func(f"Role (first/second) [{default_role}]: ").strip()
            if role_input:
                if validate_role(role_input):
                    method["role"] = role_input
                else:
                    print("Ошибка: role должен быть first или second")
                    continue
            else:
                method["role"] = default_role
        
        required_input = input_func("Required (y/n) [n]: ").strip().lower()
        if required_input in ("y", "yes", "да", "д"):
            method["required"] = True
        elif required_input:
            method["required"] = False
        
        # Validate complete method
        errors = validate_method_input(method, "auth_methods", existing_ids)
        if errors:
            for error in errors:
                print(f"Ошибка: {error}")
            continue
        
        methods.append(method)
        print(f"Добавлен метод: {method_type}")
    
    return methods


def run_recovery_method_loop(
    input_func: Callable[[str], str],
    criticality: str,
    existing_ids: set,
    predefined_methods: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """
    Run the recovery method loop.
    Returns list of recovery methods.
    """
    methods = []
    
    # Add predefined methods from --recovery
    if predefined_methods:
        for method in predefined_methods:
            errors = validate_method_input(method, "recovery", existing_ids)
            if errors:
                raise DialogError(f"Неверный метод из --recovery: {', '.join(errors)}")
            methods.append(method)
    
    # Show available types
    recovery_types = list(RECOVERY_METHOD_TYPES.keys())
    
    while True:
        print("\nДоступные типы методов восстановления:")
        for t in recovery_types:
            info = RECOVERY_METHOD_TYPES[t]
            binding = info["required_binding"]
            print(f"  {t} — требует: {binding}")
        
        print("  (пустой ввод — завершить)")
        
        method_type = input_func("\nТип метода: ").strip()
        if not method_type:
            break
        
        if not is_valid_method_type(method_type, "recovery"):
            print(f"Ошибка: неизвестный тип метода: {method_type}")
            continue
        
        # Build method interactively
        method = {"type": method_type}
        required_binding = RECOVERY_METHOD_TYPES[method_type]["required_binding"]
        
        # Required binding
        if required_binding == "storage":
            storage = prompt_with_validation(
                input_func,
                f"Storage (vault1/vault2/vault3)",
                lambda v: [] if validate_storage(v) else ["Недопустимый storage"],
                default=default_storage_for_criticality(criticality)
            )
            method["storage"] = storage
        elif required_binding == "via":
            via = prompt_with_validation(
                input_func,
                f"Via (ID записи)",
                lambda v: [] if validate_via_format(v) and v in existing_ids else ["Недопустимый ID или запись не существует"],
            )
            method["via"] = via
        elif required_binding == "note":
            note = prompt_with_validation(
                input_func,
                f"Note (описание)",
                lambda v: [] if v else ["Note не может быть пустым"],
            )
            method["note"] = note
        
        # Optional fields for methods with storage
        if method_has_storage(method_type, "recovery"):
            rot_days = input_func("Rotation days (пусто — не задано): ").strip()
            if rot_days:
                try:
                    method["rotation_days"] = int(rot_days)
                    if method["rotation_days"] <= 0:
                        print("Ошибка: rotation_days должен быть положительным")
                        continue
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
    description: Optional[str] = None,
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
    
    # Required: service
    if service is None:
        if no_input:
            raise DialogError("Service обязателен при --no-input")
        service = prompt_with_validation(
            input_func,
            "Service (название сервиса, обязательно)",
            lambda v: [] if v else ["Service обязателен"]
        )
    
    # Optional: title
    if title is None:
        if no_input:
            title = service
        else:
            title = input_func("Title (название записи, пусто — не задано): ").strip()
            if not title:
                title = service
    
    # Optional: criticality
    if criticality is None:
        if no_input:
            criticality = "trivial"
        else:
            criticality = prompt_choice(
                input_func,
                "Criticality:",
                ["critical", "useful", "trivial"],
                default="trivial"
            )
    
    # Optional: kind
    if kind is None:
        if no_input:
            kind = ""
        else:
            kind = input_func("Kind (тип сервиса, пусто — не задано): ").strip()
    
    # Optional: description
    if description is None:
        if no_input:
            description = ""
        else:
            description = input_func("Description (описание, пусто — не задано): ").strip()
    
    # Sign-in method loop
    if no_input:
        auth_methods = predefined_methods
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
    if description:
        print(f"Description: {description}")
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
        "description": description,
        "auth_methods": auth_methods,
        "recovery": recovery,
        "notes": "",
        "ext": {}
    }
    
    return record