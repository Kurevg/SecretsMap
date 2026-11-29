"""
Graph operations: via links, children, shared labels.
"""
from typing import Dict, List, Any, Set, Tuple, Optional, Iterable
from collections import defaultdict

from .model import validate_id_format

# The two sections of a record that can hold methods, in file order.
SECTIONS = ("auth_methods", "recovery")

# An edge of the via graph: (child_id, section, index, method_type, parent_id)
Edge = Tuple[str, str, int, str, str]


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


def build_edges(records: Dict[str, Dict[str, Any]]) -> List[Edge]:
    """
    Build the edge list of the via graph over the given records (SPEC 4.5).
    Both sections are counted (2.6). One edge per method that has a `via`:
    (child_id, section, index, method_type, parent_id).
    The index is zero-based within its section, in file order (2.6).
    The existence of the parent is not required here: an edge is produced
    even when the parent record is missing.
    The edges are sorted (child id, section order, index), so the result is
    deterministic.
    """
    edges: List[Edge] = []
    for child_id, record in records.items():
        if not isinstance(record, dict):
            continue
        for section_name in SECTIONS:
            methods = record.get(section_name)
            if not isinstance(methods, list):
                continue
            for index, method in enumerate(methods):
                if not isinstance(method, dict):
                    continue
                via = method.get("via")
                if not isinstance(via, str) or not via:
                    continue
                method_type = method.get("type")
                edges.append((child_id, section_name, index,
                              method_type if isinstance(method_type, str) else "unknown",
                              via))
    edges.sort(key=lambda e: (e[0], SECTIONS.index(e[1]), e[2]))
    return edges


def _node_adjacency(edges: Iterable[Edge], nodes: Iterable[str]) -> Dict[str, List[str]]:
    """
    Build the parent -> children adjacency of the via graph.
    Only the edges whose two ends are both in `nodes` are kept.
    The result maps a parent ID to the sorted list of its direct children.
    """
    node_set = set(nodes)
    adjacency: Dict[str, Set[str]] = defaultdict(set)
    for edge in edges:
        child_id, _section, _index, _method_type, parent_id = edge
        if parent_id in node_set and child_id in node_set:
            adjacency[parent_id].add(child_id)
    return {parent: sorted(children) for parent, children in adjacency.items()}


def _strongly_connected_components(adjacency: Dict[str, List[str]]) -> List[List[str]]:
    """
    Tarjan's algorithm, iterative (no recursion, so a long chain is safe).
    Returns the components as lists of IDs, each sorted.
    The components are returned in reverse topological order: a component is
    returned only after all the components it reaches have been returned.
    """
    index: Dict[str, int] = {}
    low: Dict[str, int] = {}
    on_stack: Set[str] = set()
    stack: List[str] = []
    components: List[List[str]] = []
    counter = 0

    for root in list(adjacency):
        if root in index:
            continue
        work: List[Tuple[str, int]] = [(root, 0)]
        while work:
            node, position = work[-1]
            if position == 0:
                index[node] = low[node] = counter
                counter += 1
                stack.append(node)
                on_stack.add(node)
            descended = False
            neighbours = adjacency.get(node, ())
            for offset in range(position, len(neighbours)):
                neighbour = neighbours[offset]
                if neighbour not in index:
                    work[-1] = (node, offset + 1)
                    work.append((neighbour, 0))
                    descended = True
                    break
                if neighbour in on_stack:
                    low[node] = min(low[node], index[neighbour])
            if descended:
                continue
            if low[node] == index[node]:
                members: List[str] = []
                while True:
                    member = stack.pop()
                    on_stack.discard(member)
                    members.append(member)
                    if member == node:
                        break
                components.append(sorted(members))
            work.pop()
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[node])
    return components


def _component_successors(components: List[List[str]],
                         adjacency: Dict[str, List[str]]) -> Tuple[Dict[str, int], List[Set[int]]]:
    """
    The condensation of the graph: the component of every node and the
    direct successors of every component.
    """
    component_of: Dict[str, int] = {}
    for number, component in enumerate(components):
        for member in component:
            component_of[member] = number
    successors: List[Set[int]] = [set() for _ in components]
    for parent, children in adjacency.items():
        parent_component = component_of.get(parent)
        if parent_component is None:
            continue
        for child in children:
            child_component = component_of.get(child)
            if child_component is None or child_component == parent_component:
                continue
            successors[parent_component].add(child_component)
    return component_of, successors


def cycle_groups(edges: Iterable[Edge], nodes: Iterable[str]) -> List[List[str]]:
    """
    The strongly connected groups of the via graph (SPEC 4.5).
    A group is a set of records where every member is reachable from every
    other member. Only the groups of size two or more are returned.
    Each group is a sorted list of IDs, the list of groups is sorted too.
    Only the edges whose two ends are both in `nodes` count.
    """
    node_set = set(nodes)
    adjacency = _node_adjacency(edges, node_set)
    components = _strongly_connected_components(adjacency)
    groups = [component for component in components if len(component) > 1]
    groups.sort()
    return groups


# The positions of the set bits of every byte value.
_BYTE_BITS = tuple(tuple(bit for bit in range(8) if value >> bit & 1)
                    for value in range(256))


def _mask_positions(mask: int) -> List[int]:
    """
    The positions of the set bits of a bit mask, in increasing order.
    The mask is scanned byte by byte, so the cost depends on the width of
    the mask and not on the number of set bits only.
    """
    if not mask:
        return []
    data = mask.to_bytes((mask.bit_length() + 7) // 8, "little")
    positions: List[int] = []
    offset = 0
    for byte in data:
        if byte:
            for bit in _BYTE_BITS[byte]:
                positions.append(offset + bit)
        offset += 8
    return positions


def dependents(edges: Iterable[Edge], nodes: Iterable[str]) -> Dict[str, List[str]]:
    """
    The dependents of every node (SPEC 4.5).
    For every node the sorted list of the node IDs that depend on it directly
    or transitively: the edges are followed from the parent to the child.
    Only the edges whose two ends are both in `nodes` count.
    A node is never in its own list, not even inside a cycle.
    The result maps every node of `nodes` to its list of dependents.
    """
    node_list = sorted(set(nodes))
    node_set = set(node_list)
    adjacency = _node_adjacency(edges, node_set)

    components = _strongly_connected_components(adjacency)
    component_of, successors = _component_successors(components, adjacency)

    # The position of every node in the sorted list of the nodes.
    positions = {node: number for number, node in enumerate(node_list)}

    # The reachable set of every component, as a bit mask over the nodes.
    # The components are in reverse topological order, so the mask of a
    # successor is always known when it is needed.
    masks: List[int] = []
    for number, component in enumerate(components):
        mask = 0
        for member in component:
            mask |= 1 << positions[member]
        for successor in successors[number]:
            mask |= masks[successor]
        masks.append(mask)

    result: Dict[str, List[str]] = {}
    for node in node_list:
        component = component_of.get(node)
        mask = masks[component] if component is not None else 0
        mask &= ~(1 << positions[node])
        result[node] = [node_list[position] for position in _mask_positions(mask)]
    return result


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