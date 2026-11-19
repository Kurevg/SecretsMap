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


def find_shared_labels(records: Dict[str, Dict[str, Any]], record_id: str) -> List[Tuple[str, str, str]]:
    """
    Find labels (type, label) shared with other records.
    Returns list of (type, label, other_record_id)
    """
    record = records.get(record_id)
    if not record:
        return []
    
    # Collect this record's labels
    my_labels = set()
    for section_name in ["auth_methods", "recovery"]:
        for method in record.get(section_name, []):
            if not isinstance(method, dict):
                continue
            label = method.get("label")
            method_type = method.get("type")
            if label and method_type:
                my_labels.add((method_type, label))
    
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
                if label and method_type and (method_type, label) in my_labels:
                    shared.append((method_type, label, other_id))
    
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
    Returns list of matching records with id, status, criticality, title.
    """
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
        
        # Text filter (case-insensitive substring in id, title, service, kind, description, notes)
        if text:
            text_lower = text.lower()
            searchable = " ".join([
                record_id,
                record.get("title", ""),
                record.get("service", ""),
                record.get("kind", ""),
                record.get("description", ""),
                record.get("notes", ""),
            ]).lower()
            if text_lower not in searchable:
                continue
        
        # Method type filter
        if method_type:
            found = False
            for section_name in ["auth_methods", "recovery"]:
                for method in record.get(section_name, []):
                    if isinstance(method, dict) and method.get("type") == method_type:
                        found = True
                        break
                if found:
                    break
            if not found:
                continue
        
        # Label filter
        if label:
            found = False
            for section_name in ["auth_methods", "recovery"]:
                for method in record.get(section_name, []):
                    if isinstance(method, dict) and method.get("label") == label:
                        found = True
                        break
                if found:
                    break
            if not found:
                continue
        
        # Via filter
        if via:
            found = False
            for section_name in ["auth_methods", "recovery"]:
                for method in record.get(section_name, []):
                    if isinstance(method, dict) and method.get("via") == via:
                        found = True
                        break
                if found:
                    break
            if not found:
                continue
        
        # Storage filter
        if storage:
            found = False
            for section_name in ["auth_methods", "recovery"]:
                for method in record.get(section_name, []):
                    if isinstance(method, dict) and method.get("storage") == storage:
                        found = True
                        break
                if found:
                    break
            if not found:
                continue
        
        # All filters passed
        results.append({
            "id": record_id,
            "status": record.get("status", ""),
            "criticality": record.get("criticality", ""),
            "title": record.get("title", ""),
        })
    
    # Sort by ID
    results.sort(key=lambda x: x["id"])
    return results