"""
Validation rules E01-E14, W01-W08 per SPEC 2.6.
"""
import re
from typing import List, Dict, Any, Optional, Set, Tuple
from datetime import date

from .model import (
    SCHEMA_VERSION,
    VALID_STATUSES,
    VALID_CRITICALITIES,
    VALID_STORAGE,
    VALID_FACTORS,
    VALID_ROLES,
    ID_PATTERN,
    AUTH_METHOD_TYPES,
    RECOVERY_METHOD_TYPES,
    METHOD_FIELDS,
    AUTH_ONLY_FIELDS,
    TOP_LEVEL_FIELDS,
    REQUIRED_TOP_LEVEL,
    validate_id_format,
    validate_storage,
    validate_via_format,
    validate_label,
    validate_rotation_days,
    validate_factor,
    validate_role,
    is_valid_method_type,
    method_has_storage,
    required_binding_for_type,
    default_factor_for_auth_type,
)


class ValidationMessage:
    """Represents a validation error or warning."""
    
    def __init__(self, code: str, record_id: str, field: str, message: str, is_error: bool):
        self.code = code
        self.record_id = record_id
        self.field = field
        self.message = message
        self.is_error = is_error
    
    def __str__(self) -> str:
        level = "ERROR" if self.is_error else "WARNING"
        return f"[{level} {self.code}] {self.record_id}: {self.field}: {self.message}"
    
    def __lt__(self, other):
        # Sort by code, then record_id, then field
        return (self.code, self.record_id, self.field) < (other.code, other.record_id, other.field)


def validate_record(record: Dict[str, Any], all_records: Dict[str, Dict[str, Any]], 
                    filename: str, is_archived: bool) -> List[ValidationMessage]:
    """
    Validate a single record against all rules.
    Returns list of ValidationMessage objects.
    """
    messages = []
    record_id = record.get("id", "unknown")
    
    # E01: File unreadable - handled at load time, not here
    
    # E02: schema_version missing or not equal to 1
    if "schema_version" not in record:
        messages.append(ValidationMessage("E02", record_id, "schema_version", 
            "отсутствует обязательное поле schema_version", True))
    elif record["schema_version"] != SCHEMA_VERSION:
        messages.append(ValidationMessage("E02", record_id, "schema_version", 
            f"schema_version должен быть равен {SCHEMA_VERSION}", True))
    
    # E03: Required field missing or wrong type
    for field in REQUIRED_TOP_LEVEL:
        if field == "schema_version":
            continue  # Already checked
        if field not in record:
            messages.append(ValidationMessage("E03", record_id, field, 
                f"отсутствует обязательное поле {field}", True))
        else:
            # Type checks
            if field == "auth_methods" and not isinstance(record[field], list):
                messages.append(ValidationMessage("E03", record_id, field, 
                    "auth_methods должен быть списком", True))
            elif field in ("title", "service", "status", "criticality") and not isinstance(record[field], str):
                messages.append(ValidationMessage("E03", record_id, field, 
                    f"{field} должен быть строкой", True))
            elif field == "created" and not _is_valid_iso_date(record[field]):
                messages.append(ValidationMessage("E03", record_id, field, 
                    "created должен быть датой в формате YYYY-MM-DD", True))
            elif field == "id" and not isinstance(record[field], str):
                messages.append(ValidationMessage("E03", record_id, field, 
                    "id должен быть строкой", True))
    
    # If we don't have an id, we can't continue with many checks
    if "id" not in record or not isinstance(record["id"], str):
        return messages
    
    record_id = record["id"]
    
    # E04: id does not match format or does not match file name
    if not validate_id_format(record_id):
        messages.append(ValidationMessage("E04", record_id, "id", 
            "id не соответствует формату", True))
    
    # Check id matches filename
    expected_id = filename
    if filename.endswith(".archived.yaml"):
        expected_id = filename[:-len(".archived.yaml")]
    elif filename.endswith(".yaml"):
        expected_id = filename[:-len(".yaml")]
    
    if record_id != expected_id:
        messages.append(ValidationMessage("E04", record_id, "id", 
            f"id не совпадает с именем файла ({expected_id})", True))
    
    # E05: Duplicate IDs - checked globally, not per record
    
    # E06: status invalid or does not match file name suffix
    if "status" in record:
        status = record["status"]
        if status not in VALID_STATUSES:
            messages.append(ValidationMessage("E06", record_id, "status", 
                f"недопустимый status: {status}", True))
        else:
            # Check match with filename
            expected_status = "archived" if is_archived else "active"
            if status != expected_status:
                messages.append(ValidationMessage("E06", record_id, "status", 
                    f"status ({status}) не соответствует суффиксу файла ({expected_status})", True))
    
    # E07: criticality invalid
    if "criticality" in record:
        if record["criticality"] not in VALID_CRITICALITIES:
            messages.append(ValidationMessage("E07", record_id, "criticality", 
                f"недопустимая criticality: {record['criticality']}", True))
    
    # E08: Date not in ISO format
    for date_field in ["created", "rotated"]:
        if date_field == "created":
            if "created" in record:
                if not _is_valid_iso_date(record["created"]):
                    messages.append(ValidationMessage("E08", record_id, "created", 
                        "created должен быть в формате YYYY-MM-DD", True))
        else:
            # Check rotated in auth_methods and recovery
            for section in ["auth_methods", "recovery"]:
                for i, method in enumerate(record.get(section, [])):
                    if "rotated" in method:
                        if not _is_valid_iso_date(method["rotated"]):
                            messages.append(ValidationMessage("E08", record_id, 
                                f"{section}[{i}].rotated", 
                                "rotated должен быть в формате YYYY-MM-DD", True))
    
    # Check archive.date
    if "archive" in record and isinstance(record["archive"], dict):
        if "date" in record["archive"]:
            if not _is_valid_iso_date(record["archive"]["date"]):
                messages.append(ValidationMessage("E08", record_id, "archive.date", 
                    "archive.date должен быть в формате YYYY-MM-DD", True))
    
    # E09: Unknown method type
    # E10: Required binding missing
    # E11: Invalid value (storage, via, label)
    # E14: Wrong types of optional fields
    _validate_methods(record, record_id, messages, all_records)
    
    # E12: via points to nonexistent record or self
    _validate_via_references(record, record_id, messages, all_records)
    
    # E13: archive block missing/incomplete for archived, present for active
    _validate_archive_block(record, record_id, messages, is_archived)
    
    # W01: Unknown top-level field or unknown field inside method
    _validate_unknown_fields(record, record_id, messages)
    
    # W02: Empty auth_methods
    if "auth_methods" in record and isinstance(record["auth_methods"], list):
        if len(record["auth_methods"]) == 0:
            messages.append(ValidationMessage("W02", record_id, "auth_methods", 
                "auth_methods пуст", False))
    
    # W04-W08: Archived record warnings
    if is_archived:
        _validate_archived_warnings(record, record_id, messages, all_records)
    
    return messages


def _is_valid_iso_date(value: Any) -> bool:
    """Check if value is a valid ISO date (string YYYY-MM-DD or date object)."""
    from datetime import date as date_cls
    if isinstance(value, date_cls):
        return True
    if not isinstance(value, str):
        return False
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", value):
        return False
    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        return False


def _validate_methods(record: Dict[str, Any], record_id: str, 
                      messages: List[ValidationMessage], all_records: Dict[str, Dict[str, Any]]) -> None:
    """Validate auth_methods and recovery sections."""
    for section_name in ["auth_methods", "recovery"]:
        methods = record.get(section_name, [])
        if not isinstance(methods, list):
            continue  # Already reported as E03
        
        for i, method in enumerate(methods):
            if not isinstance(method, dict):
                messages.append(ValidationMessage("E03", record_id, f"{section_name}[{i}]", 
                    "метод должен быть объектом", True))
                continue
            
            # Check type field
            if "type" not in method:
                messages.append(ValidationMessage("E03", record_id, f"{section_name}[{i}].type", 
                    "отсутствует обязательное поле type", True))
                continue
            
            method_type = method["type"]
            if not isinstance(method_type, str):
                messages.append(ValidationMessage("E03", record_id, f"{section_name}[{i}].type", 
                    "type должен быть строкой", True))
                continue
            
            # E09: Unknown method type
            if not is_valid_method_type(method_type, section_name):
                messages.append(ValidationMessage("E09", record_id, f"{section_name}[{i}].type", 
                    f"неизвестный тип метода: {method_type}", True))
                continue
            
            # E10: Required binding missing
            required_binding = required_binding_for_type(method_type, section_name)
            if required_binding:
                _check_required_binding(record_id, section_name, i, method, method_type, 
                                       required_binding, messages)
            
            # E11: Invalid values
            _check_invalid_values(record_id, section_name, i, method, method_type, section_name, messages)
            
            # E14: Wrong types of optional fields
            _check_optional_field_types(record_id, section_name, i, method, method_type, section_name, messages)


def _check_required_binding(record_id: str, section_name: str, index: int, 
                            method: Dict[str, Any], method_type: str, 
                            required_binding: str, messages: List[ValidationMessage]) -> None:
    """Check required binding for a method type."""
    if required_binding == "storage":
        if "storage" not in method or not method["storage"]:
            messages.append(ValidationMessage("E10", record_id, f"{section_name}[{index}].storage", 
                f"для типа {method_type} обязательно поле storage", True))
    elif required_binding == "via":
        if "via" not in method or not method["via"]:
            messages.append(ValidationMessage("E10", record_id, f"{section_name}[{index}].via", 
                f"для типа {method_type} обязательное поле via", True))
    elif required_binding == "label":
        if "label" not in method or not method["label"]:
            messages.append(ValidationMessage("E10", record_id, f"{section_name}[{index}].label", 
                f"для типа {method_type} обязательное поле label", True))
    elif required_binding == "storage_or_label":
        has_storage = "storage" in method and method["storage"]
        has_label = "label" in method and method["label"]
        if not has_storage and not has_label:
            messages.append(ValidationMessage("E10", record_id, f"{section_name}[{index}]", 
                f"для типа {method_type} обязательно поле storage или label", True))
    elif required_binding == "note":
        if "note" not in method or not method["note"]:
            messages.append(ValidationMessage("E10", record_id, f"{section_name}[{index}].note", 
                f"для типа {method_type} обязательное поле note", True))


def _check_invalid_values(record_id: str, section_name: str, index: int, 
                          method: Dict[str, Any], method_type: str, 
                          section: str, messages: List[ValidationMessage]) -> None:
    """Check invalid values for storage, via, label."""
    # storage
    if "storage" in method and method["storage"] is not None:
        if not validate_storage(method["storage"]):
            messages.append(ValidationMessage("E11", record_id, f"{section_name}[{index}].storage", 
                f"недопустимое значение storage: {method['storage']}", True))
    
    # via
    if "via" in method and method["via"] is not None:
        if not validate_via_format(method["via"]):
            messages.append(ValidationMessage("E11", record_id, f"{section_name}[{index}].via", 
                f"via должен быть в формате ID: {method['via']}", True))
        elif method["via"] == record_id:
            messages.append(ValidationMessage("E12", record_id, f"{section_name}[{index}].via", 
                "via не может ссылаться на саму запись", True))
    
    # label
    if "label" in method and method["label"] is not None:
        if not validate_label(method["label"]):
            messages.append(ValidationMessage("E11", record_id, f"{section_name}[{index}].label", 
                "label не может быть пустым", True))


def _check_optional_field_types(record_id: str, section_name: str, index: int, 
                                method: Dict[str, Any], method_type: str, 
                                section: str, messages: List[ValidationMessage]) -> None:
    """Check types of optional fields (E14)."""
    # rotation_days
    if "rotation_days" in method:
        if not validate_rotation_days(method["rotation_days"]):
            messages.append(ValidationMessage("E14", record_id, f"{section_name}[{index}].rotation_days", 
                "rotation_days должен быть положительным целым числом", True))
        # Check if method has storage
        if not method_has_storage(method_type, section):
            messages.append(ValidationMessage("E14", record_id, f"{section_name}[{index}].rotation_days", 
                "rotation_days допустим только для методов с storage", True))
    
    # rotated
    if "rotated" in method:
        if not _is_valid_iso_date(method["rotated"]):
            messages.append(ValidationMessage("E14", record_id, f"{section_name}[{index}].rotated", 
                "rotated должен быть в формате YYYY-MM-DD", True))
        if not method_has_storage(method_type, section):
            messages.append(ValidationMessage("E14", record_id, f"{section_name}[{index}].rotated", 
                "rotated допустим только для методов с storage", True))
    
    # factor (only in auth_methods)
    if "factor" in method:
        if section != "auth_methods":
            messages.append(ValidationMessage("E14", record_id, f"{section_name}[{index}].factor", 
                "factor допустим только в auth_methods", True))
        elif not validate_factor(method["factor"]):
            messages.append(ValidationMessage("E14", record_id, f"{section_name}[{index}].factor", 
                f"недопустимое значение factor: {method['factor']}", True))
    
    # role (only in auth_methods)
    if "role" in method:
        if section != "auth_methods":
            messages.append(ValidationMessage("E14", record_id, f"{section_name}[{index}].role", 
                "role допустим только в auth_methods", True))
        elif not validate_role(method["role"]):
            messages.append(ValidationMessage("E14", record_id, f"{section_name}[{index}].role", 
                f"недопустимое значение role: {method['role']}", True))
    
    # note
    if "note" in method and not isinstance(method["note"], str):
        messages.append(ValidationMessage("E14", record_id, f"{section_name}[{index}].note", 
            "note должен быть строкой", True))
    
    # storage on hardware_key
    if method_type == "hardware_key" and "storage" in method and method["storage"]:
        messages.append(ValidationMessage("E14", record_id, f"{section_name}[{index}].storage", 
            "storage недопустим для hardware_key", True))


def _validate_via_references(record: Dict[str, Any], record_id: str, 
                             messages: List[ValidationMessage], 
                             all_records: Dict[str, Dict[str, Any]]) -> None:
    """Check via references (E12)."""
    for section_name in ["auth_methods", "recovery"]:
        for i, method in enumerate(record.get(section_name, [])):
            if not isinstance(method, dict):
                continue
            if "via" in method and method["via"]:
                via_id = method["via"]
                if via_id == record_id:
                    # Already caught in _check_invalid_values
                    continue
                if via_id not in all_records:
                    messages.append(ValidationMessage("E12", record_id, f"{section_name}[{i}].via", 
                        f"via ссылается на несуществующую запись: {via_id}", True))


def _validate_archive_block(record: Dict[str, Any], record_id: str, 
                            messages: List[ValidationMessage], is_archived: bool) -> None:
    """Validate archive block (E13)."""
    has_archive = "archive" in record and isinstance(record["archive"], dict)
    
    if is_archived:
        if not has_archive:
            messages.append(ValidationMessage("E13", record_id, "archive", 
                "archived запись должна иметь блок archive", True))
        else:
            archive = record["archive"]
            if "date" not in archive:
                messages.append(ValidationMessage("E13", record_id, "archive.date", 
                    "archive.date обязателен для archived записи", True))
            if "reason" not in archive:
                messages.append(ValidationMessage("E13", record_id, "archive.reason", 
                    "archive.reason обязателен для archived записи", True))
    else:
        if has_archive:
            messages.append(ValidationMessage("E13", record_id, "archive", 
                "active запись не должна иметь блок archive", True))


def _validate_unknown_fields(record: Dict[str, Any], record_id: str, 
                             messages: List[ValidationMessage]) -> None:
    """Check for unknown fields (W01)."""
    # Top-level fields
    for key in record:
        if key not in TOP_LEVEL_FIELDS:
            messages.append(ValidationMessage("W01", record_id, key, 
                f"неизвестное поле верхнего уровня: {key}", False))
    
    # Method fields
    for section_name in ["auth_methods", "recovery"]:
        for i, method in enumerate(record.get(section_name, [])):
            if not isinstance(method, dict):
                continue
            for key in method:
                if key not in METHOD_FIELDS:
                    messages.append(ValidationMessage("W01", record_id, f"{section_name}[{i}].{key}", 
                        f"неизвестное поле в методе: {key}", False))
                elif key in AUTH_ONLY_FIELDS and section_name == "recovery":
                    messages.append(ValidationMessage("W01", record_id, f"{section_name}[{i}].{key}", 
                        f"поле {key} недопустимо в recovery", False))


def _validate_archived_warnings(record: Dict[str, Any], record_id: str, 
                                messages: List[ValidationMessage], 
                                all_records: Dict[str, Dict[str, Any]]) -> None:
    """Validate warnings for archived records (W04-W08)."""
    # W04: criticality is not trivial
    if record.get("criticality") != "trivial":
        messages.append(ValidationMessage("W04", record_id, "criticality", 
            "archived запись должна иметь criticality=trivial", False))
    
    # W05: some storage is not vault3 (ignore methods without storage)
    for section_name in ["auth_methods", "recovery"]:
        for i, method in enumerate(record.get(section_name, [])):
            if not isinstance(method, dict):
                continue
            if "storage" in method and method["storage"] != "vault3":
                messages.append(ValidationMessage("W05", record_id, f"{section_name}[{i}].storage", 
                    "archived запись должна иметь storage=vault3", False))
    
    # W06: password method has label
    for i, method in enumerate(record.get("auth_methods", [])):
        if not isinstance(method, dict):
            continue
        if method.get("type") == "password" and "label" in method and method["label"]:
            messages.append(ValidationMessage("W06", record_id, f"auth_methods[{i}].label", 
                "archived запись: password метод не должен иметь label", False))
    
    # W07: password has no rotated, or rotated earlier than archive.date
    archive_date = None
    if "archive" in record and isinstance(record["archive"], dict):
        if "date" in record["archive"]:
            try:
                archive_date = date.fromisoformat(record["archive"]["date"])
            except ValueError:
                pass
    
    for i, method in enumerate(record.get("auth_methods", [])):
        if not isinstance(method, dict):
            continue
        if method.get("type") == "password":
            if "rotated" not in method or not method["rotated"]:
                messages.append(ValidationMessage("W07", record_id, f"auth_methods[{i}].rotated", 
                    "archived запись: password метод должен иметь rotated", False))
            elif archive_date:
                try:
                    rotated_date = date.fromisoformat(method["rotated"])
                    if rotated_date < archive_date:
                        messages.append(ValidationMessage("W07", record_id, f"auth_methods[{i}].rotated", 
                            "archived запись: rotated не может быть раньше archive.date", False))
                except ValueError:
                    pass
    
    # W08: referenced by active records via via
    for other_id, other_record in all_records.items():
        if other_id == record_id:
            continue
        other_status = other_record.get("status")
        if other_status != "active":
            continue
        for section_name in ["auth_methods", "recovery"]:
            for i, method in enumerate(other_record.get(section_name, [])):
                if not isinstance(method, dict):
                    continue
                if method.get("via") == record_id:
                    messages.append(ValidationMessage("W08", record_id, f"{section_name}[{i}].via", 
                        f"archived запись ссылается из активной записи {other_id}", False))


def validate_catalog(catalog_dir) -> Tuple[List[ValidationMessage], Dict[str, Dict[str, Any]]]:
    """
    Validate entire catalog.
    Returns (messages, records_dict) where records_dict maps id -> record.
    """
    from .store import list_record_files, is_record_file, is_ignored_file
    from .records import load_record
    import os
    
    # First pass: load all records
    loaded_records = []  # list of (record, filename, status)
    file_errors = []  # (filename, error_message)
    
    for filename, status in list_record_files(catalog_dir):
        try:
            record = load_record(catalog_dir, filename)
            loaded_records.append((record, filename, status))
        except Exception as e:
            # E01: File unreadable
            record_id = filename
            if filename.endswith(".archived.yaml"):
                record_id = filename[:-len(".archived.yaml")]
            elif filename.endswith(".yaml"):
                record_id = filename[:-len(".yaml")]
            file_errors.append(ValidationMessage("E01", record_id, "file", 
                f"файл нечитаем: {e}", True))
    
    # Build records dict for reference (keyed by record's actual ID)
    records = {}
    for record, filename, status in loaded_records:
        records[record["id"]] = record
    
    # Check E05: Duplicate IDs (by filename)
    id_counts = {}
    for filename, status in list_record_files(catalog_dir):
        record_id = filename
        if filename.endswith(".archived.yaml"):
            record_id = filename[:-len(".archived.yaml")]
        elif filename.endswith(".yaml"):
            record_id = filename[:-len(".yaml")]
        id_counts[record_id] = id_counts.get(record_id, 0) + 1
    
    for record_id, count in id_counts.items():
        if count > 1:
            file_errors.append(ValidationMessage("E05", record_id, "id", 
                f"дубликат ID: найдено {count} файлов с этим ID", True))
    
    # W03: Extra files in catalog (not matching record pattern, including *.sync-conflict-*)
    # Scan all files in directory
    try:
        for entry in os.scandir(catalog_dir):
            if not entry.is_file():
                continue
            filename = entry.name
            # Ignore dotfiles and *.tmp per SPEC
            if filename.startswith(".") or filename.endswith(".tmp"):
                continue
            if not is_record_file(filename):
                # This is an extra file (including *.sync-conflict-*)
                file_errors.append(ValidationMessage("W03", filename, "file", 
                    f"лишний файл в каталоге: {filename}", False))
    except OSError:
        pass  # Directory not accessible
    
    # Second pass: validate each loaded record
    all_messages = file_errors[:]
    for record, filename, status in loaded_records:
        is_archived = (status == "archived")
        messages = validate_record(record, records, filename, is_archived)
        all_messages.extend(messages)
    
    # Sort messages
    all_messages.sort()
    
    return all_messages, records


def format_validation_report(messages: List[ValidationMessage], 
                             records: Dict[str, Dict[str, Any]]) -> str:
    """Format validation report as string."""
    lines = []
    
    # Summary
    active_count = sum(1 for r in records.values() if r.get("status") == "active")
    archived_count = sum(1 for r in records.values() if r.get("status") == "archived")
    error_count = sum(1 for m in messages if m.is_error)
    warning_count = sum(1 for m in messages if not m.is_error)
    
    lines.append(f"records {len(records)} (active {active_count}, archived {archived_count}), "
                 f"errors {error_count}, warnings {warning_count}")
    
    # Messages
    for msg in messages:
        lines.append(str(msg))
    
    return "\n".join(lines)


def validate_command(catalog_dir, strict: bool = False) -> int:
    """
    Run validate command.
    Returns exit code: 0 (no errors), 1 (errors or strict with warnings), 2 (invalid params).
    """
    messages, records = validate_catalog(catalog_dir)
    report = format_validation_report(messages, records)
    print(report)
    
    error_count = sum(1 for m in messages if m.is_error)
    warning_count = sum(1 for m in messages if not m.is_error)
    
    if error_count > 0:
        return 1
    if strict and warning_count > 0:
        return 1
    return 0