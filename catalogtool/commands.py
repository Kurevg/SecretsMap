"""
Commands implementation: find, children, validate, new, archive, delete.
"""
import sys
from typing import List, Dict, Any, Optional
from pathlib import Path
from datetime import date

from .validate import validate_catalog, validate_command, format_validation_report, validate_record
from .graph import filter_records, find_children, find_shared_labels
from .store import StoreError, write_file_atomic, delete_file, get_active_filename, get_archived_filename, file_exists
from .model import generate_id, default_storage_for_criticality, parse_date_input, validate_id_format
from .records import assemble_record_for_write, dump_yaml, load_all_records, load_record
from .dialog import build_record_from_dialog, DialogError, create_input_provider, confirm


def find_command(
    catalog_dir: Path,
    status: Optional[str] = None,
    criticality: Optional[str] = None,
    method_type: Optional[str] = None,
    label: Optional[str] = None,
    via: Optional[str] = None,
    storage: Optional[str] = None,
    kind: Optional[str] = None,
    service: Optional[str] = None,
    text: Optional[str] = None,
) -> int:
    """
    Find records matching filters (AND logic).
    Without method-level filters: table ID | STATUS | CRITICALITY | TITLE (one line per record).
    With method-level filters: table ID | STATUS | CRITICALITY | TITLE | SECTION | TYPE
    (one line per matching method), with the matched value appended.
    """
    records = {r["id"]: r for r in load_all_records(catalog_dir)}
    
    results = filter_records(
        records,
        status=status,
        criticality=criticality,
        method_type=method_type,
        label=label,
        via=via,
        storage=storage,
        kind=kind,
        service=service,
        text=text,
    )
    
    if not results:
        print("Ничего не найдено")
        return 0
    
    has_method_filters = bool(method_type or label or via or storage)
    
    if not has_method_filters:
        # Print table header
        print("ID | STATUS | CRITICALITY | TITLE")
        for r in results:
            print(f"{r['id']} | {r['status']} | {r['criticality']} | {r['title']}")
        return 0
    
    # Print table header with SECTION and TYPE
    print("ID | STATUS | CRITICALITY | TITLE | SECTION | TYPE")
    for r in results:
        match = r.get("match_value", "")
        line = (f"{r['id']} | {r['status']} | {r['criticality']} | {r['title']} | "
                f"{r.get('section', '')} | {r.get('method_type', '')}")
        if match:
            line += f" | {match}"
        print(line)
    
    return 0


def children_command(catalog_dir: Path, target_id: str) -> int:
    """
    List records that reference target_id via via.
    Output: ID, title, status, section, method_type
    """
    records = {r["id"]: r for r in load_all_records(catalog_dir)}
    
    if target_id not in records:
        # Check if file exists (per SPEC: for E12, a record is considered existing if file exists)
        from .store import list_record_files
        found = False
        for filename, _ in list_record_files(catalog_dir):
            if filename.startswith(target_id + ".yaml") or filename.startswith(target_id + ".archived.yaml"):
                found = True
                break
        if not found:
            print(f"Запись не найдена: {target_id}", file=sys.stderr)
            return 1
    
    children = find_children(records, target_id)
    
    if not children:
        print("Ничего не найдено")
        return 0
    
    # Print table header
    print("ID | TITLE | STATUS | SECTION | TYPE")
    for c in children:
        print(f"{c['id']} | {c['title']} | {c['status']} | {c['section']} | {c['method_type']}")
    
    return 0


def new_command(
    catalog_dir: Path,
    service: Optional[str] = None,
    title: Optional[str] = None,
    criticality: Optional[str] = None,
    kind: Optional[str] = None,
    method: Optional[List[str]] = None,
    recovery: Optional[List[str]] = None,
    no_input: bool = False,
) -> int:
    """
    Create a new record via dialog or parameters.
    """
    try:
        record = build_record_from_dialog(
            catalog_dir,
            service=service,
            title=title,
            criticality=criticality,
            kind=kind,
            method_specs=method,
            recovery_specs=recovery,
            no_input=no_input,
        )
    except DialogError as e:
        print(f"Отказ: {e}", file=sys.stderr)
        return 1
    
    # Validate the new record before saving
    existing_records = {r["id"]: r for r in load_all_records(catalog_dir)}
    # Add the new record to existing for validation
    existing_records[record["id"]] = record
    messages = validate_record(record, existing_records, f"{record['id']}.yaml", False)
    
    # Check for errors (E codes)
    errors = [m for m in messages if m.is_error]
    if errors:
        print("Запись не создана: ошибки валидации", file=sys.stderr)
        for e in errors:
            print(f"  {e}", file=sys.stderr)
        return 1
    
    # Write the record
    content = dump_yaml(assemble_record_for_write(record))
    write_file_atomic(catalog_dir, f"{record['id']}.yaml", content)
    
    print(f"Запись создана: {record['id']}")
    
    # Print validation report
    messages, records = validate_catalog(catalog_dir)
    report = format_validation_report(messages, records)
    print(report)
    
    # Return 1 if there are errors in the catalog (per SPEC: exit code 1 with errors)
    error_count = sum(1 for m in messages if m.is_error)
    return 1 if error_count > 0 else 0


def archive_command(
    catalog_dir: Path,
    record_id: str,
    reason: Optional[str] = None,
    neutralized: bool = False,
    no_input: bool = False,
) -> int:
    """
    Archive a record.
    Per SPEC 2.7: write new .archived.yaml, then delete .yaml.
    """
    from .store import list_record_files
    
    # Check if record exists and is active
    active_file = get_active_filename(record_id)
    archived_file = get_archived_filename(record_id)
    
    if not file_exists(catalog_dir, active_file):
        # Check if already archived
        if file_exists(catalog_dir, archived_file):
            print(f"Запись уже архивирована: {record_id}", file=sys.stderr)
            return 1
        # Check if file exists but unreadable
        for filename, status in list_record_files(catalog_dir):
            if filename.startswith(record_id + "."):
                print(f"Запись нечитаема: {record_id}", file=sys.stderr)
                return 1
        print(f"Запись не найдена: {record_id}", file=sys.stderr)
        return 1
    
    # Load the record
    try:
        record = load_record(catalog_dir, active_file)
    except Exception as e:
        print(f"Запись нечитаема: {record_id} ({e})", file=sys.stderr)
        return 1
    
    # Get reason
    if reason is None:
        if no_input:
            print("Причина архивирования обязательна при --no-input", file=sys.stderr)
            return 1
        input_func = create_input_provider(no_input)
        reason = input_func("Причина архивирования: ").strip()
        if not reason:
            print("Причина не может быть пустой", file=sys.stderr)
            return 1
    
    # Get neutralized confirmation
    if not neutralized:
        if no_input:
            neutralized = False
        else:
            input_func = create_input_provider(no_input)
            neutralized = confirm(input_func, 
                "Пароль заменён на заглушку и секреты записи перенесены в vault3?", 
                default=False)
    
    # Prepare archived record
    today = date.today().isoformat()
    prev_criticality = record.get("criticality", "trivial")
    
    # Update record
    record["status"] = "archived"
    record["criticality"] = "trivial"
    record["archive"] = {
        "date": today,
        "reason": reason
    }
    
    # Append previous criticality if not trivial (literal Russian text per SPEC 2.7)
    if prev_criticality != "trivial":
        record["archive"]["reason"] += f" (прежняя критичность: {prev_criticality})"
    
    if neutralized:
        # Move all storage to vault3 (methods without storage are left untouched)
        for section in ["auth_methods", "recovery"]:
            for method in record.get(section, []):
                if isinstance(method, dict) and method.get("storage"):
                    method["storage"] = "vault3"
        # Remove label from password
        for method in record.get("auth_methods", []):
            if isinstance(method, dict) and method.get("type") == "password":
                if "label" in method:
                    del method["label"]
        # Set rotated to today for password
        for method in record.get("auth_methods", []):
            if isinstance(method, dict) and method.get("type") == "password":
                method["rotated"] = today
    
    # Write archived file first (atomic)
    archived_content = dump_yaml(assemble_record_for_write(record))
    write_file_atomic(catalog_dir, archived_file, archived_content)
    
    # Delete active file
    delete_file(catalog_dir, active_file)
    
    print(f"Запись архивирована: {record_id}")
    
    # Print validation report
    messages, records = validate_catalog(catalog_dir)
    report = format_validation_report(messages, records)
    print(report)
    
    # Print W04-W08 warnings for this record as remaining tasks
    w04_w08 = [m for m in messages if m.code in ("W04", "W05", "W06", "W07", "W08") and m.record_id == record_id]
    if w04_w08:
        print("\nОставшиеся задачи:")
        for w in w04_w08:
            print(f"  [{w.code}] {w.field}: {w.message}")
    
    # Return 1 if there are errors in the catalog
    error_count = sum(1 for m in messages if m.is_error)
    return 1 if error_count > 0 else 0


def delete_command(
    catalog_dir: Path,
    record_id: str,
    confirm_id: Optional[str] = None,
    no_input: bool = False,
) -> int:
    """
    Delete a record.
    Refuses if referenced, unreadable files exist, or confirmation fails.
    """
    from .store import list_record_files
    
    # Check if record exists
    active_file = get_active_filename(record_id)
    archived_file = get_archived_filename(record_id)
    
    is_archived = file_exists(catalog_dir, archived_file)
    is_active = file_exists(catalog_dir, active_file)
    
    if not is_active and not is_archived:
        print(f"Запись не найдена: {record_id}", file=sys.stderr)
        return 1
    
    # Check for unreadable files in catalog (all non-ignored files)
    import os
    for entry in os.scandir(catalog_dir):
        if not entry.is_file():
            continue
        filename = entry.name
        # Skip ignored files (dotfiles, *.tmp)
        if filename.startswith(".") or filename.endswith(".tmp"):
            continue
        # Try to load any YAML file
        if filename.endswith(".yaml") or filename.endswith(".yml"):
            try:
                load_record(catalog_dir, filename)
            except Exception:
                print(f"В каталоге есть нечитаемые файлы, удаление отклонено", file=sys.stderr)
                return 1
    
    # Check references from all records (including archived)
    all_records = {r["id"]: r for r in load_all_records(catalog_dir)}
    # Also load archived records that might not be in load_all_records if they have errors
    # But load_all_records skips errored files, so we need to check references differently
    # Per SPEC: refuse while referenced via via from other records of any status and section
    
    references = []
    for other_id, other_record in all_records.items():
        if other_id == record_id:
            continue
        for section_name in ["auth_methods", "recovery"]:
            for i, method in enumerate(other_record.get(section_name, [])):
                if isinstance(method, dict) and method.get("via") == record_id:
                    references.append({
                        "id": other_id,
                        "title": other_record.get("title", ""),
                        "status": other_record.get("status", ""),
                        "section": section_name,
                        "method_type": method.get("type", "unknown"),
                    })
    
    if references:
        print(f"Запись ссылается из других записей, удаление отклонено:", file=sys.stderr)
        for ref in references:
            print(f"  {ref['id']} | {ref['title']} | {ref['status']} | {ref['section']} | {ref['method_type']}", file=sys.stderr)
        return 1
    
    # Show shared labels info (by label value, per SPEC 2.7)
    shared = find_shared_labels(all_records, record_id)
    if shared:
        print("Общие метки с другими записями:")
        for label, other_id, section, method_type, own_section, own_method_type in shared:
            other_record = all_records.get(other_id)
            other_title = other_record.get("title", "") if other_record else ""
            print(f"  {label} — {other_id} ({other_title}), раздел: {section}, тип: {method_type}")
    
    # Reminder about vaults
    print("Напоминание: удалите секреты из хранилищ (vault1/vault2/vault3) вручную.")
    
    # Confirmation
    if no_input:
        if confirm_id is None:
            print("Подтверждение обязательно при --no-input (используйте --confirm ID)", file=sys.stderr)
            return 1
        if confirm_id != record_id:
            print("ID подтверждения не совпадает", file=sys.stderr)
            return 1
    else:
        input_func = create_input_provider(no_input)
        typed_id = input_func(f"Введите ID для подтверждения удаления ({record_id}): ").strip()
        if typed_id != record_id:
            print("ID не совпадает, удаление отменено", file=sys.stderr)
            return 1
    
    # Delete the file
    if is_archived:
        delete_file(catalog_dir, archived_file)
    else:
        delete_file(catalog_dir, active_file)
    
    print(f"Запись удалена: {record_id}")
    
    # Print validation report
    messages, records = validate_catalog(catalog_dir)
    report = format_validation_report(messages, records)
    print(report)
    
    # Return 1 if there are errors in the catalog
    error_count = sum(1 for m in messages if m.is_error)
    return 1 if error_count > 0 else 0