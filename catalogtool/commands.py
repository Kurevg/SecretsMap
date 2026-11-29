"""
Commands implementation: find, children, validate, new, show, edit, archive, delete.
"""
import sys
import copy
from typing import List, Dict, Any, Optional, Tuple
from pathlib import Path
from datetime import date

from .validate import validate_catalog, validate_command, format_validation_report, validate_record
from .graph import find_children, find_shared_labels
from .filters import (
    select_records, select_methods, match_value,
)
from .store import (
    StoreError, Store, as_store, get_active_filename, get_archived_filename,
    list_record_files, file_exists,
)
from .model import (
    generate_id, default_storage_for_criticality, parse_date_input, validate_id_format,
    required_binding_for_type,
)
from .records import assemble_record_for_write, dump_yaml, load_all_records, load_record
from .dialog import (
    build_record_from_dialog, DialogError, create_input_provider, confirm,
    parse_method_spec, apply_defaults_to_new_method, run_edit_dialog,
    format_record_for_display, format_method_line,
)


def find_command(
    store,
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
    The filters live in the shared layer filters.py (SPEC 4.6).
    """
    store = as_store(store)
    records = {r["id"]: r for r in load_all_records(store)}
    
    has_method_filters = bool(method_type or label or via or storage)
    
    if not has_method_filters:
        results = select_records(
            records,
            status=status,
            criticality=criticality,
            kind=kind,
            service=service,
            text=text,
        )
        
        if not results:
            print("Nothing found")
            return 0
        
        # Print table header
        print("ID | STATUS | CRITICALITY | TITLE")
        for r in results:
            print(f"{r['id']} | {r['status']} | {r['criticality']} | {r['title']}")
        return 0
    
    methods = list(select_methods(
        records,
        method_type=method_type,
        label=label,
        via=via,
        storage=storage,
        status=status,
        criticality=criticality,
        kind=kind,
        service=service,
        text=text,
    ))
    
    if not methods:
        print("Nothing found")
        return 0
    
    # Print table header with SECTION and TYPE
    print("ID | STATUS | CRITICALITY | TITLE | SECTION | TYPE")
    for record, section, _index, method in methods:
        match = match_value(method, method_type=method_type, label=label,
                            via=via, storage=storage)
        line = (f"{record.get('id', '')} | {record.get('status', '')} | "
                f"{record.get('criticality', '')} | {record.get('title', '')} | "
                f"{section} | {method.get('type', '')}")
        if match:
            line += f" | {match}"
        print(line)
    
    return 0


def children_command(store, target_id: str) -> int:
    """
    List records that reference target_id via via.
    Output: ID, title, status, section, method_type
    """
    store = as_store(store)
    records = {r["id"]: r for r in load_all_records(store)}
    
    if target_id not in records:
        # Check if file exists (per SPEC: for E12, a record is considered existing if file exists)
        found = False
        for filename, _ in list_record_files(store):
            if filename.startswith(target_id + ".yaml") or filename.startswith(target_id + ".archived.yaml"):
                found = True
                break
        if not found:
            print(f"Record not found: {target_id}", file=sys.stderr)
            return 1
    
    children = find_children(records, target_id)
    
    if not children:
        print("Nothing found")
        return 0
    
    # Print table header
    print("ID | TITLE | STATUS | SECTION | TYPE")
    for c in children:
        print(f"{c['id']} | {c['title']} | {c['status']} | {c['section']} | {c['method_type']}")
    
    return 0


def _locate_record_file(store, record_id: str) -> Tuple[Optional[str], str]:
    """
    Find the file of a record and report why it cannot be used.
    Returns (filename, status): filename is None when the record is missing
    or unreadable; status is 'missing', 'unreadable' or 'active'/'archived'.
    """
    store = as_store(store)
    active_file = get_active_filename(record_id)
    archived_file = get_archived_filename(record_id)
    if file_exists(store, active_file):
        return active_file, "active"
    if file_exists(store, archived_file):
        return archived_file, "archived"
    # A file with the record's name exists but does not match the naming rules
    for filename, _ in list_record_files(store):
        if filename.startswith(record_id + "."):
            return filename, "unreadable"
    return None, "missing"


def show_command(store, record_id: str) -> int:
    """
    Show the whole record (SPEC 2.7).
    Read-only: nothing is written and no validate report is printed.
    """
    store = as_store(store)
    filename, status = _locate_record_file(store, record_id)
    if filename is None:
        print(f"Record not found: {record_id}", file=sys.stderr)
        return 1

    try:
        record = load_record(store, filename)
    except Exception as e:
        print(f"Record is unreadable: {record_id} ({e})", file=sys.stderr)
        return 1

    print(format_record_for_display(record))
    return 0


def new_command(
    store,
    service: Optional[str] = None,
    title: Optional[str] = None,
    criticality: Optional[str] = None,
    kind: Optional[str] = None,
    method: Optional[List[str]] = None,
    recovery: Optional[List[str]] = None,
    no_input: bool = False,
    input_func=None,
) -> int:
    """
    Create a new record via dialog or parameters.
    """
    store = as_store(store)
    try:
        record = build_record_from_dialog(
            store,
            service=service,
            title=title,
            criticality=criticality,
            kind=kind,
            method_specs=method,
            recovery_specs=recovery,
            no_input=no_input,
            input_func=input_func,
        )
    except DialogError as e:
        print(f"Refused: {e}", file=sys.stderr)
        return 1
    
    # Validate the new record before saving
    existing_records = {r["id"]: r for r in load_all_records(store)}
    # Add the new record to existing for validation
    existing_records[record["id"]] = record
    messages = validate_record(record, existing_records, f"{record['id']}.yaml", False)
    
    # Check for errors (E codes)
    errors = [m for m in messages if m.is_error]
    if errors:
        print("Record not created: validation errors", file=sys.stderr)
        for e in errors:
            print(f"  {e}", file=sys.stderr)
        return 1
    
    # Write the record
    content = dump_yaml(assemble_record_for_write(record))
    try:
        store.write(f"{record['id']}.yaml", content)
        store.commit()
    except StoreError as e:
        print(f"Failed to write the record: {e}", file=sys.stderr)
        return 1
    
    print(f"Record created: {record['id']}")
    
    # Print validation report
    messages, records = validate_catalog(store)
    report = format_validation_report(messages, records)
    print(report)
    
    # Return 1 if there are errors in the catalog (per SPEC: exit code 1 with errors)
    error_count = sum(1 for m in messages if m.is_error)
    return 1 if error_count > 0 else 0


def archive_command(
    store,
    record_id: str,
    reason: Optional[str] = None,
    neutralized: bool = False,
    no_input: bool = False,
    input_func=None,
) -> int:
    """
    Archive a record.
    Per SPEC 2.7: write new .archived.yaml, then delete .yaml.
    """
    store = as_store(store)
    
    # Check if record exists and is active
    active_file = get_active_filename(record_id)
    archived_file = get_archived_filename(record_id)
    
    if not file_exists(store, active_file):
        # Check if already archived
        if file_exists(store, archived_file):
            print(f"Record is already archived: {record_id}", file=sys.stderr)
            return 1
        # Check if file exists but unreadable
        for filename, status in list_record_files(store):
            if filename.startswith(record_id + "."):
                print(f"Record is unreadable: {record_id}", file=sys.stderr)
                return 1
        print(f"Record not found: {record_id}", file=sys.stderr)
        return 1
    
    # Load the record
    try:
        record = load_record(store, active_file)
    except Exception as e:
        print(f"Record is unreadable: {record_id} ({e})", file=sys.stderr)
        return 1
    
    # Get reason
    if reason is None:
        if no_input:
            print("A reason for archiving is required with --no-input", file=sys.stderr)
            return 1
        if input_func is None:
            input_func = create_input_provider(no_input)
        reason = input_func("Reason for archiving: ").strip()
        if not reason:
            print("The reason must not be empty", file=sys.stderr)
            return 1
    
    # Get neutralized confirmation
    if not neutralized:
        if no_input:
            neutralized = False
        else:
            if input_func is None:
                input_func = create_input_provider(no_input)
            neutralized = confirm(input_func, 
                "Has the password been replaced with a placeholder and the record's secrets moved to vault3?", 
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
    
    # Append previous criticality if not trivial (literal text per SPEC 2.7)
    if prev_criticality != "trivial":
        record["archive"]["reason"] += f" (previous criticality: {prev_criticality})"
    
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
    
    # Write archived file first (atomic in the plain-folder mode)
    archived_content = dump_yaml(assemble_record_for_write(record))
    try:
        store.write(archived_file, archived_content)
        # Delete active file
        store.delete(active_file)
        # A single commit reaches the disk (3.7): the archive is atomic
        store.commit()
    except StoreError as e:
        print(f"Failed to write the record: {e}", file=sys.stderr)
        return 1
    
    print(f"Record archived: {record_id}")
    
    # Print validation report
    messages, records = validate_catalog(store)
    report = format_validation_report(messages, records)
    print(report)
    
    # Print W04-W08 warnings for this record as remaining tasks
    w04_w08 = [m for m in messages if m.code in ("W04", "W05", "W06", "W07", "W08") and m.record_id == record_id]
    if w04_w08:
        print("\nRemaining tasks:")
        for w in w04_w08:
            print(f"  [{w.code}] {w.field}: {w.message}")
    
    # Return 1 if there are errors in the catalog
    error_count = sum(1 for m in messages if m.is_error)
    return 1 if error_count > 0 else 0


def delete_command(
    store,
    record_id: str,
    confirm_id: Optional[str] = None,
    no_input: bool = False,
    input_func=None,
) -> int:
    """
    Delete a record.
    Refuses if referenced, unreadable files exist, or confirmation fails.
    """
    store = as_store(store)
    
    # Check if record exists
    active_file = get_active_filename(record_id)
    archived_file = get_archived_filename(record_id)
    
    is_archived = file_exists(store, archived_file)
    is_active = file_exists(store, active_file)
    
    if not is_active and not is_archived:
        print(f"Record not found: {record_id}", file=sys.stderr)
        return 1
    
    # Check for unreadable files in catalog (all non-ignored files)
    for filename in store.candidate_names():
        # Try to load any YAML file
        try:
            load_record(store, filename)
        except Exception:
            print(f"The catalog contains unreadable files, deletion refused", file=sys.stderr)
            return 1
    
    # Check references from all records (including archived)
    all_records = {r["id"]: r for r in load_all_records(store)}
    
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
        print(f"The record is referenced from other records, deletion refused:", file=sys.stderr)
        for ref in references:
            print(f"  {ref['id']} | {ref['title']} | {ref['status']} | {ref['section']} | {ref['method_type']}", file=sys.stderr)
        return 1
    
    # Show shared labels info (by label value, per SPEC 2.7)
    shared = find_shared_labels(all_records, record_id)
    if shared:
        print("Labels shared with other records:")
        for label, other_id, section, method_type, own_section, own_method_type in shared:
            other_record = all_records.get(other_id)
            other_title = other_record.get("title", "") if other_record else ""
            print(f"  {label} — {other_id} ({other_title}), section: {section}, type: {method_type}")
    
    # Reminder about vaults
    print("Reminder: delete the secrets from the vaults (vault1/vault2/vault3) manually.")
    
    # Confirmation
    if no_input:
        if confirm_id is None:
            print("Confirmation is required with --no-input (use --confirm ID)", file=sys.stderr)
            return 1
        if confirm_id != record_id:
            print("The confirmation ID does not match", file=sys.stderr)
            return 1
    else:
        if input_func is None:
            input_func = create_input_provider(no_input)
        typed_id = input_func(f"Enter the ID to confirm deletion ({record_id}): ").strip()
        if typed_id != record_id:
            print("The ID does not match, deletion cancelled", file=sys.stderr)
            return 1
    
    # Delete the file
    try:
        if is_archived:
            store.delete(archived_file)
        else:
            store.delete(active_file)
        store.commit()
    except StoreError as e:
        print(f"Failed to delete the record: {e}", file=sys.stderr)
        return 1
    
    print(f"Record deleted: {record_id}")
    
    # Print validation report
    messages, records = validate_catalog(store)
    report = format_validation_report(messages, records)
    print(report)
    
    # Return 1 if there are errors in the catalog
    error_count = sum(1 for m in messages if m.is_error)
    return 1 if error_count > 0 else 0


# =============================================================================
# edit
# =============================================================================

# Scalar fields that the edit command can change
EDITABLE_SCALAR_FIELDS = ("title", "service", "kind", "criticality", "notes")


class EditParameterError(Exception):
    """Invalid edit parameters (exit code 2)."""
    pass


def _parse_index(value: Any, option: str) -> int:
    """Parse a zero-based method index given on the command line."""
    if isinstance(value, bool):
        raise EditParameterError(f"{option} expects a zero-based method index, got: {value}")
    if isinstance(value, int):
        index = value
    else:
        try:
            index = int(str(value).strip())
        except (TypeError, ValueError):
            raise EditParameterError(
                f"{option} expects a zero-based method index, got: {value}")
    if index < 0:
        raise EditParameterError(f"{option} expects a zero-based method index, got: {value}")
    return index


def _parse_replacement(value: Any, option: str) -> Tuple[int, str]:
    """
    Parse a --replace-* value "N SPEC" (two values).
    Accepts a string "N SPEC" or a pair (N, SPEC).
    Returns (index, spec).
    """
    if isinstance(value, (list, tuple)):
        parts = [str(part) for part in value]
    else:
        parts = str(value).split(" ", 1)
    if len(parts) != 2 or not parts[0].strip() or not parts[1].strip():
        raise EditParameterError(f"{option} expects two values: N and SPEC")
    index = _parse_index(parts[0].strip(), option)
    return index, parts[1].strip()


def _parse_spec(spec: str, option: str) -> Dict[str, Any]:
    """
    Parse a method specification given on the command line.
    Raises EditParameterError for a malformed spec (exit code 2).
    """
    try:
        method = parse_method_spec(spec)
    except ValueError as e:
        raise EditParameterError(f"{option}: {e}")
    if "note" in method:
        raise EditParameterError(
            "The key note cannot be given on the command line, use the dialog")
    # A type that requires a note (other) cannot be built without the dialog
    required_binding = required_binding_for_type(method.get("type", ""), "auth_methods")
    if required_binding == "note":
        raise EditParameterError(
            f"The type {method.get('type')} requires the note field, use the dialog")
    return method


def _build_edited_record(
    record: Dict[str, Any],
    title: Optional[str] = None,
    service: Optional[str] = None,
    kind: Optional[str] = None,
    criticality: Optional[str] = None,
    notes: Optional[str] = None,
    add_methods: Optional[List[str]] = None,
    add_recoveries: Optional[List[str]] = None,
    replace_methods: Optional[List[Tuple[int, str]]] = None,
    replace_recoveries: Optional[List[Tuple[int, str]]] = None,
    remove_methods: Optional[List[int]] = None,
    remove_recoveries: Optional[List[int]] = None,
) -> Tuple[Dict[str, Any], List[str]]:
    """
    Build the edited record in memory.
    Returns (new_record, list of change descriptions).
    Raises EditParameterError for invalid parameters (exit code 2).
    """
    new_record = copy.deepcopy(record)
    changes: List[str] = []

    # --- Scalar fields ---
    for name, value in (("title", title), ("service", service),
                        ("kind", kind), ("criticality", criticality),
                        ("notes", notes)):
        if value is None:
            continue
        old = new_record.get(name)
        if name == "title" and not value.strip():
            raise EditParameterError("--title must not be empty")
        if name == "service" and not value.strip():
            raise EditParameterError("--service must not be empty")
        if name == "criticality" and value not in ("critical", "useful", "trivial"):
            raise EditParameterError(
                "--criticality must be one of: critical, useful, trivial")
        if name in ("kind", "notes") and value == "":
            # An empty string clears the field (the key is removed)
            if name in new_record:
                del new_record[name]
            changes.append(f"{name}: {old!r} -> (cleared)")
        else:
            if old != value:
                changes.append(f"{name}: {old!r} -> {value!r}")
            new_record[name] = value

    # --- Method sections ---
    for section, specs, replacements, removals in (
        ("auth_methods", add_methods, replace_methods, remove_methods),
        ("recovery", add_recoveries, replace_recoveries, remove_recoveries),
    ):
        methods = new_record.get(section)
        if not isinstance(methods, list):
            methods = []
        methods = [dict(m) if isinstance(m, dict) else m for m in methods]

        # Validate the indexes against the ORIGINAL list
        original_len = len(methods)
        touched = {}
        for index, _ in (replacements or []):
            if index >= original_len:
                raise EditParameterError(
                    f"{section} index {index} is out of range "
                    f"(the record has {original_len} methods)")
            if index in touched:
                raise EditParameterError(
                    f"{section} index {index} is given more than once "
                    f"(replace and {touched[index]})")
            touched[index] = "replace"
        for index in (removals or []):
            if index >= original_len:
                raise EditParameterError(
                    f"{section} index {index} is out of range "
                    f"(the record has {original_len} methods)")
            if index in touched:
                raise EditParameterError(
                    f"{section} index {index} is given more than once "
                    f"(remove and {touched[index]})")
            touched[index] = "remove"

        # Parse the replacement specs
        parsed_replacements = []
        for index, spec in (replacements or []):
            method = _parse_spec(spec, "--replace-method")
            if section == "recovery" and ("factor" in method or "role" in method):
                raise EditParameterError(
                    "The keys factor and role are not allowed in a recovery method")
            parsed_replacements.append((index, method))

        # Parse the addition specs
        parsed_additions = []
        for spec in (specs or []):
            method = _parse_spec(spec, "--add-method")
            if section == "recovery" and ("factor" in method or "role" in method):
                raise EditParameterError(
                    "The keys factor and role are not allowed in a recovery method")
            parsed_additions.append(method)

        # Apply replacements and removals by ORIGINAL index.
        # `is_new` marks the methods that were added or replaced: only they get
        # the factor/role defaults of `new` (2.7).
        new_methods = []
        is_new = []
        for index, method in enumerate(methods):
            replacement = None
            for rep_index, rep_method in parsed_replacements:
                if rep_index == index:
                    replacement = rep_method
            if replacement is not None:
                changes.append(
                    f"{section}[{index}]: {format_method_line(method)} -> "
                    f"{format_method_line(replacement)}")
                new_methods.append(replacement)
                is_new.append(True)
                continue
            if index in (removals or []):
                changes.append(
                    f"{section}[{index}]: {format_method_line(method)} -> (removed)")
                continue
            new_methods.append(method)
            is_new.append(False)

        # Additions are appended at the end, in command-line order
        for method in parsed_additions:
            new_methods.append(method)
            is_new.append(True)
            changes.append(
                f"{section}[{len(new_methods) - 1}]: (added) "
                f"{format_method_line(method)}")

        # The defaults of `new` are applied only to the added and replaced
        # methods; the other methods keep their fields.
        if section == "auth_methods":
            for position, method in enumerate(new_methods):
                if is_new[position]:
                    new_methods[position] = apply_defaults_to_new_method(
                        method, new_methods[:position], position)

        new_record[section] = new_methods

    return new_record, changes


def _print_change_summary(record: Dict[str, Any], changes: List[str]) -> None:
    """Print the summary of the changes (always printed before writing)."""
    print("\n--- Changes ---")
    if not changes:
        print("  (no changes)")
        return
    for change in changes:
        print(f"  {change}")


def edit_command(
    store,
    record_id: str,
    title: Optional[str] = None,
    service: Optional[str] = None,
    kind: Optional[str] = None,
    criticality: Optional[str] = None,
    notes: Optional[str] = None,
    add_method: Optional[List[str]] = None,
    add_recovery: Optional[List[str]] = None,
    replace_method: Optional[List[str]] = None,
    replace_recovery: Optional[List[str]] = None,
    remove_method: Optional[List[int]] = None,
    remove_recovery: Optional[List[int]] = None,
    no_input: bool = False,
    input_func=None,
) -> int:
    """
    Edit a record (SPEC 2.7).
    Exit codes: 0 success, 1 error or refusal, 2 invalid parameters.
    """
    store = as_store(store)
    # 1. Refuse if the record is not found or unreadable
    filename, status = _locate_record_file(store, record_id)
    if filename is None:
        print(f"Record not found: {record_id}", file=sys.stderr)
        return 1

    try:
        record = load_record(store, filename)
    except Exception as e:
        print(f"Record is unreadable: {record_id} ({e})", file=sys.stderr)
        return 1

    from .store import get_existing_ids
    existing_ids = get_existing_ids(store)

    # Parse the repeatable options
    try:
        parsed_replace_methods = [
            _parse_replacement(v, "--replace-method") for v in (replace_method or [])]
        parsed_replace_recoveries = [
            _parse_replacement(v, "--replace-recovery") for v in (replace_recovery or [])]
        parsed_remove_methods = [
            _parse_index(str(v), "--remove-method") for v in (remove_method or [])]
        parsed_remove_recoveries = [
            _parse_index(str(v), "--remove-recovery") for v in (remove_recovery or [])]
    except EditParameterError as e:
        print(f"Invalid parameters: {e}", file=sys.stderr)
        return 2

    has_change_params = any([
        title is not None, service is not None, kind is not None,
        criticality is not None, notes is not None,
        add_method, add_recovery,
        parsed_replace_methods, parsed_replace_recoveries,
        parsed_remove_methods, parsed_remove_recoveries,
    ])

    # 2. No change parameters: the dialog starts (under --no-input: exit code 2)
    if not has_change_params:
        if no_input:
            print("At least one change parameter is required with --no-input",
                  file=sys.stderr)
            return 2
        # One input provider for the whole flow (the dialog and the confirmation)
        if input_func is None:
            input_func = create_input_provider(no_input)
        try:
            new_record, changes = run_edit_dialog(
                store, record, existing_ids, no_input=no_input,
                input_func=input_func)
        except DialogError as e:
            print(f"Refused: {e}", file=sys.stderr)
            return 1
        if new_record == record:
            # The actions cancelled each other out: the record is unchanged
            print("No changes, nothing was written")
            return 0
    else:
        try:
            new_record, changes = _build_edited_record(
                record,
                title=title, service=service, kind=kind,
                criticality=criticality, notes=notes,
                add_methods=add_method, add_recoveries=add_recovery,
                replace_methods=parsed_replace_methods,
                replace_recoveries=parsed_replace_recoveries,
                remove_methods=parsed_remove_methods,
                remove_recoveries=parsed_remove_recoveries,
            )
        except EditParameterError as e:
            print(f"Invalid parameters: {e}", file=sys.stderr)
            return 2

    # 3. Error-level checks of the edited record (including E12)
    all_records = {r["id"]: r for r in load_all_records(store)}
    all_records[new_record["id"]] = new_record
    messages = validate_record(new_record, all_records, filename, status == "archived")
    errors = [m for m in messages if m.is_error]
    if errors:
        print("Record not changed: validation errors", file=sys.stderr)
        for e in errors:
            print(f"  {e}", file=sys.stderr)
        return 1

    # 4. Summary of the changes, then the confirmation
    _print_change_summary(new_record, changes)
    if not no_input:
        if input_func is None:
            input_func = create_input_provider(no_input)
        if not confirm(input_func, "Apply?", default=True):
            print("Nothing was written", file=sys.stderr)
            return 1

    # 5. Write the record atomically under the same file name
    content = dump_yaml(assemble_record_for_write(new_record))
    try:
        store.write(filename, content)
        store.commit()
    except StoreError as e:
        print(f"Failed to write the record: {e}", file=sys.stderr)
        return 1

    print(f"Record updated: {record_id}")

    # The validate report is printed after success
    report_messages, report_records = validate_catalog(store)
    report = format_validation_report(report_messages, report_records)
    print(report)

    error_count = sum(1 for m in report_messages if m.is_error)
    return 1 if error_count > 0 else 0