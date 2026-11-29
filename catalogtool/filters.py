# SPDX-License-Identifier: GPL-3.0-only
"""
The shared filter layer (SPEC 4.6).

The filters of `find` (2.7) live here and are used by `find` and by the
reports of stage 3. The behavior and the output of `find` do not change.

Record-level filters: --status, --criticality, --kind, --service, --text.
Method-level filters: --method, --label, --via, --storage.
All the filters combine with AND; a method matches only if it satisfies all
the given method-level filters at once.
"""
import argparse
from typing import Any, Dict, Iterator, List, Optional, Tuple

# The sections of a record, in the order they are searched
SECTIONS = ("auth_methods", "recovery")


# =============================================================================
# The command-line arguments of the filters
# =============================================================================

def add_filter_arguments(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    """
    Add the filter arguments of 2.7 to an argument parser.
    The parser is returned, so that the call can be chained.
    The options are the same as the ones of the command `find`.
    """
    parser.add_argument("--status", choices=["active", "archived"])
    parser.add_argument("--criticality", choices=["critical", "useful", "trivial"])
    parser.add_argument("--method", help="Method type (password, totp, ...)")
    parser.add_argument("--label", help="Label (label)")
    parser.add_argument("--via", help="ID of the record in via")
    parser.add_argument("--storage", choices=["vault1", "vault2", "vault3"])
    parser.add_argument("--kind", help="Service type (kind)")
    parser.add_argument("--service", help="Service name (service)")
    parser.add_argument("--text", help="Substring in fields (id, title, service, kind, notes)")
    return parser


# =============================================================================
# The record-level filters
# =============================================================================

def record_matches(record: Dict[str, Any],
                   record_id: Optional[str] = None,
                   status: Optional[str] = None,
                   criticality: Optional[str] = None,
                   kind: Optional[str] = None,
                   service: Optional[str] = None,
                   text: Optional[str] = None) -> bool:
    """
    Check a record against the record-level filters (AND logic).
    `record_id` is the ID of the record; it is searched by the text filter
    together with the title, the service, the kind and the notes.
    """
    if status and record.get("status") != status:
        return False
    if criticality and record.get("criticality") != criticality:
        return False
    if kind and record.get("kind") != kind:
        return False
    if service and record.get("service") != service:
        return False
    if text:
        text_lower = text.lower()
        searchable = " ".join([
            record_id or record.get("id", ""),
            record.get("title", ""),
            record.get("service", ""),
            record.get("kind", ""),
            record.get("notes", ""),
        ]).lower()
        if text_lower not in searchable:
            return False
    return True


def select_records(records: Dict[str, Dict[str, Any]],
                   status: Optional[str] = None,
                   criticality: Optional[str] = None,
                   kind: Optional[str] = None,
                   service: Optional[str] = None,
                   text: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    Select the records that satisfy the record-level filters.
    The records are sorted by ID.
    Returns a list of dicts with the keys id, status, criticality and title.
    """
    selected = []
    for record_id, record in records.items():
        if not record_matches(record, record_id, status=status,
                              criticality=criticality, kind=kind,
                              service=service, text=text):
            continue
        selected.append({
            "id": record_id,
            "status": record.get("status", ""),
            "criticality": record.get("criticality", ""),
            "title": record.get("title", ""),
        })
    selected.sort(key=lambda entry: entry["id"])
    return selected


# =============================================================================
# The method-level filters
# =============================================================================

def method_matches(method: Dict[str, Any],
                   method_type: Optional[str] = None,
                   label: Optional[str] = None,
                   via: Optional[str] = None,
                   storage: Optional[str] = None) -> bool:
    """
    Check a method against the method-level filters (AND logic).
    A method matches only if it satisfies all the given filters at once.
    """
    if method_type and method.get("type") != method_type:
        return False
    if label and method.get("label") != label:
        return False
    if via and method.get("via") != via:
        return False
    if storage and method.get("storage") != storage:
        return False
    return True


def iter_matching_methods(record: Dict[str, Any],
                          method_type: Optional[str] = None,
                          label: Optional[str] = None,
                          via: Optional[str] = None,
                          storage: Optional[str] = None
                          ) -> Iterator[Tuple[str, int, Dict[str, Any]]]:
    """
    Yield the methods of a record that satisfy all the given method-level
    filters at once, as (section, index, method).
    Both sections are searched, `auth_methods` first.
    """
    for section in SECTIONS:
        for index, method in enumerate(record.get(section, [])):
            if not isinstance(method, dict):
                continue
            if method_matches(method, method_type=method_type, label=label,
                              via=via, storage=storage):
                yield section, index, method


def select_methods(records: Dict[str, Dict[str, Any]],
                   method_type: Optional[str] = None,
                   label: Optional[str] = None,
                   via: Optional[str] = None,
                   storage: Optional[str] = None,
                   status: Optional[str] = None,
                   criticality: Optional[str] = None,
                   kind: Optional[str] = None,
                   service: Optional[str] = None,
                   text: Optional[str] = None
                   ) -> Iterator[Tuple[Dict[str, Any], str, int, Dict[str, Any]]]:
    """
    Yield (record, section, index, method) for the methods that satisfy all
    the given method-level filters at once.
    The record-level filters (when given) select the records.
    The result is sorted by ID, then by section (`auth_methods` first), then
    by the position of the method in the section.
    """
    for record_id in sorted(records):
        record = records[record_id]
        if not record_matches(record, record_id, status=status,
                              criticality=criticality, kind=kind,
                              service=service, text=text):
            continue
        for section, index, method in iter_matching_methods(
                record, method_type=method_type, label=label,
                via=via, storage=storage):
            yield record, section, index, method


def select_records_with_methods(records: Dict[str, Dict[str, Any]],
                                method_type: Optional[str] = None,
                                label: Optional[str] = None,
                                via: Optional[str] = None,
                                storage: Optional[str] = None,
                                status: Optional[str] = None,
                                criticality: Optional[str] = None,
                                kind: Optional[str] = None,
                                service: Optional[str] = None,
                                text: Optional[str] = None
                                ) -> List[Dict[str, Any]]:
    """
    Select the records that have at least one method satisfying all the given
    method-level filters at once (SPEC 4.6).
    The record-level filters (when given) select the records too.
    The records are sorted by ID.
    Returns a list of dicts with the keys id, status, criticality and title.
    """
    selected = []
    for record_id in sorted(records):
        record = records[record_id]
        if not record_matches(record, record_id, status=status,
                              criticality=criticality, kind=kind,
                              service=service, text=text):
            continue
        has_match = any(True for _ in iter_matching_methods(
            record, method_type=method_type, label=label,
            via=via, storage=storage))
        if not has_match:
            continue
        selected.append({
            "id": record_id,
            "status": record.get("status", ""),
            "criticality": record.get("criticality", ""),
            "title": record.get("title", ""),
        })
    return selected


# =============================================================================
# The matched value (the extra column of the output of `find`)
# =============================================================================

def match_value(method: Dict[str, Any],
                method_type: Optional[str] = None,
                label: Optional[str] = None,
                via: Optional[str] = None,
                storage: Optional[str] = None) -> str:
    """Get the matched value for the extra output column."""
    if label:
        return method.get("label", "") or ""
    if via:
        return method.get("via", "") or ""
    if storage:
        return method.get("storage", "") or ""
    if method_type:
        return method.get("type", "") or ""
    return ""
