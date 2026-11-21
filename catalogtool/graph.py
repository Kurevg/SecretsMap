"""
Graph operations: via links, children, shared labels.
"""
from typing import Dict, List, Any, Set, Tuple, Optional
from collections import defaultdict

from .model import validate_id_format


def build_via_index(records: Dict[str, Dict[str, Any]]) -> Dict[str, List[Tuple[str, str, str]]]:
    """
    Build reverse index of via references.
    Returns dict: target_id -> list of (source_id, section, method_type)
    """
    index = defaultdict(list)
    for source_id, record in records.items():
        for section_name in ["auth_methods", "recovery"]:
            for method in record.get(section_name, []):
                if not isinstance(method, dict):
                    continue
                via = method.get("via")
                if via and validate_id_format(via):
                    index[via].append((source_id, section_name, method.get("type", "unknown")))
    return dict(index)


def find_children(records: Dict[str, Dict[str, Any]], target_id: str) -> List[Dict[str, Any]]:
    """
    Find records that reference target_id via via.
    Returns list of dicts with: id, title, status, section, method_type
    """
    via_index = build_via_index(records)
    children = []
    for source_id, section, method_type in via_index.get(target_id, []):
        source_record = records.get(source_id)
        if source_record:
            children.append({
                "id": source_id,
                "title": source_record.get("title", ""),
                "status": source_record.get("status", "unknown"),
                "section": section,
                "method_type": method_type,
            })
    # Sort by ID
    children.sort(key=lambda x: x["id"])
    return children


def find_shared_labels(records: Dict[str, Dict[str, Any]], record_id: str) -> List[Tuple[str, str, str, str, str, str]]:
    """
    Find labels shared with other records (by label VALUE only, per SPEC 2.2).
    Two methods share a label if their label strings are equal (exact,
    case-sensitive), regardless of method type and section.
    Returns list of (label, other_record_id, section, method_type,
                     own_section, own_method_type) entries for other records only.
    """
    record = records.get(record_id)
    if not record:
        return []
    
    # Collect this record's labels: label -> list of (section, method_type)
    my_labels = {}
    for section_name in ["auth_methods", "recovery"]:
        for method in record.get(section_name, []):
            if not isinstance(method, dict):
                continue
            label = method.get("label")
            method_type = method.get("type")
            if label and method_type:
                my_labels.setdefault(label, []).append((section_name, method_type))
    
    # Find matches in other records
    shared = []
    for other_id, other_record in records.items():
        if other_id == record_id:
            continue
        for section_name in ["auth_methods", "recovery"]:
            for method in other_record.get(section_name, []):
                if not isinstance(method, dict):
                    continue
                label = method.get("label")
                method_type = method.get("type")
                if not label or not method_type:
                    continue
                if label in my_labels:
                    for own_section, own_method_type in my_labels[label]:
                        shared.append((label, other_id, section_name, method_type,
                                       own_section, own_method_type))
    
    return shared


def filter_records(
    records: Dict[str, Dict[str, Any]],
    status: Optional[str] = None,
    criticality: Optional[str] = None,
    method_type: Optional[str] = None,
    label: Optional[str] = None,
    via: Optional[str] = None,
    storage: Optional[str] = None,
    kind: Optional[str] = None,
    service: Optional[str] = None,
    text: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Filter records by multiple criteria (AND logic).
    Record-level filters: status, criticality, kind, service, text.
    Method-level filters: method_type, label, via, storage. They search both
    sections and must all be satisfied by the SAME method.
    Without method-level filters: one entry per record.
    With at least one method-level filter: one entry per matching method
    (with 'section', 'method_type' and 'match_value' keys).
    Returns list of matching entries with id, status, criticality, title.
    """
    has_method_filters = bool(method_type or label or via or storage)
    
    results = []
    for record_id, record in records.items():
        # Status filter
        if status and record.get("status") != status:
            continue
        
        # Criticality filter
        if criticality and record.get("criticality") != criticality:
            continue
        
        # Kind filter
        if kind and record.get("kind") != kind:
            continue
        
        # Service filter
        if service and record.get("service") != service:
            continue
        
        # Text filter (case-insensitive substring in id, title, service, kind, notes)
        if text:
            text_lower = text.lower()
            searchable = " ".join([
                record_id,
                record.get("title", ""),
                record.get("service", ""),
                record.get("kind", ""),
                record.get("notes", ""),
            ]).lower()
            if text_lower not in searchable:
                continue
        
        base = {
            "id": record_id,
            "status": record.get("status", ""),
            "criticality": record.get("criticality", ""),
            "title": record.get("title", ""),
        }
        
        if not has_method_filters:
            results.append(dict(base))
            continue
        
        # Method-level filters: one line per matching method
        for section_name in ["auth_methods", "recovery"]:
            for index, method in enumerate(record.get(section_name, [])):
                if not isinstance(method, dict):
                    continue
                if method_type and method.get("type") != method_type:
                    continue
                if label and method.get("label") != label:
                    continue
                if via and method.get("via") != via:
                    continue
                if storage and method.get("storage") != storage:
                    continue
                entry = dict(base)
                entry["section"] = section_name
                entry["method_type"] = method.get("type", "")
                entry["index"] = index
                entry["match_value"] = _match_value(method, method_type, label, via, storage)
                results.append(entry)
    
    # Sort by ID, then section (auth_methods first), then position in the list
    results.sort(key=lambda x: (x["id"], 0 if x.get("section") == "auth_methods" else 1,
                                 x.get("index", 0)))
    return results


def _match_value(method: Dict[str, Any], method_type: Optional[str], label: Optional[str],
                 via: Optional[str], storage: Optional[str]) -> str:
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