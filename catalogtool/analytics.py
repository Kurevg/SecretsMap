# SPDX-License-Identifier: GPL-3.0-only
"""
The reports of the command `report` (SPEC 4.7) and their helpers.

The module is read-only (SPEC 4.9): it never writes a file, never calls
commit() and touches no file of the catalog itself (the records are read
through the store). No cryptography is imported here.

The public helpers:
  - load_records(store): the readable records and the number of the unreadable ones
  - format_table(header, rows): the table of 4.7 (padded, never truncated)
  - today(): the local date; replaceable in the tests
  - add_report_arguments(parser): the arguments of the command `report`
  - report_command(store, ...): the command itself
"""
import argparse
import datetime
from typing import (Any, Dict, Iterator, List, Optional, Sequence, Tuple)

from . import filters
from .filters import (iter_matching_methods, method_matches, record_matches,
                      select_methods)
from .model import (effective_factor, effective_role, format_effective_value,
                    normalize_date)
from .records import load_yaml
from .store import extract_id_from_filename, list_record_files


# =============================================================================
# The names of the reports and their options (SPEC 4.7)
# =============================================================================

# The reports that are implemented in this step
REPORT_NAMES = ("count", "created", "auth-methods", "recovery", "vaults",
                "sms", "phones")

# The values of --by of the report `count`
COUNT_BY_VALUES = ("service", "kind", "status", "criticality",
                   "method-type", "storage")

# The values of --order of the report `created`
CREATED_ORDERS = ("oldest-first", "newest-first")

# The values of --order of the report `auth-methods`
AUTH_METHOD_ORDERS = ("most-first", "fewest-first")

# The default type of the report `vaults`
DEFAULT_VAULT_METHOD = "password"

# The type that cannot have a storage: it is refused by the report `vaults`
NO_STORAGE_METHOD = "hardware_key"

# The order of the vaults in the output of the report `vaults`
VAULT_ORDER = ("vault1", "vault2", "vault3")

# The order of the sections in the output (auth_methods first)
SECTION_ORDER = ("auth_methods", "recovery")

# The value of an empty cell of a table
EMPTY_CELL = "-"

# The message of an empty result
NOTHING_FOUND = "Nothing found."

# The line that is printed before the table of `count --by service|kind`
SPELLING_NOTE = ("note: the values are counted exactly as written, "
                 "so spell them consistently.")

# The line that is printed when some records could not be read
UNREADABLE_NOTE = "unreadable records skipped: {count}"


class InvalidReportParameters(Exception):
    """An invalid parameter of a report (the exit code is 2)."""


# =============================================================================
# The helpers of the module
# =============================================================================

def today() -> datetime.date:
    """
    The local date of today (SPEC 4.6).
    The function is replaceable in the tests.
    """
    return datetime.date.today()


def load_records(store) -> Tuple[Dict[str, Dict[str, Any]], int]:
    """
    Read the records of the store.
    Returns the readable records (a dict: the ID of the record -> the record)
    and the number of the unreadable records (E01).
    A record file that cannot be read or parsed is unreadable (the same
    rule as the validator).
    The records are keyed by the ID of the record itself (as `find` does);
    when two files give one ID, the active file wins.

    The file is parsed as it is: the defaults of `factor` and `role` are
    NOT applied, because the reports of 4.7 show the effective values
    with their source (the `*` and the `?` of 4.5).
    """
    by_file_id: Dict[str, Tuple[str, Dict[str, Any]]] = {}
    unreadable = 0

    for filename, status in list_record_files(store):
        file_id = extract_id_from_filename(filename)
        if file_id is None:
            # Not a record file (an extra file of the catalog): it is
            # neither a record nor an unreadable record.
            continue
        try:
            content = store.read(filename)
            record = load_yaml(content)
        except Exception:
            unreadable += 1
            continue
        if not isinstance(record, dict):
            unreadable += 1
            continue
        if file_id in by_file_id and by_file_id[file_id][0] == "active":
            # The active file is already loaded.
            continue
        by_file_id[file_id] = (status, record)

    records: Dict[str, Dict[str, Any]] = {}
    statuses: Dict[str, str] = {}
    for file_id in sorted(by_file_id):
        status, record = by_file_id[file_id]
        record_id = record.get("id") or file_id
        if not isinstance(record_id, str) or not record_id:
            record_id = file_id
        if record_id in records and statuses.get(record_id) == "active":
            continue
        records[record_id] = record
        statuses[record_id] = status

    return records, unreadable


def format_table(header: Sequence[str],
                 rows: Sequence[Sequence[Any]],
                 separator: str = " | ") -> List[str]:
    """
    Format a table (SPEC 4.7): a header line and the rows, the columns are
    separated by `separator` and the cells of the rows are padded to the
    widest cell of the column. The values are never truncated; an empty
    value is printed as `-`.
    The header line is printed as it is given (the same convention as the
    output of `find`).
    """
    head = [str(cell) for cell in header]
    body: List[List[str]] = []
    for row in rows:
        body.append([EMPTY_CELL if str(cell) == "" else str(cell)
                     for cell in row])

    column_count = len(head)
    widths = []
    for index in range(column_count):
        width = len(head[index])
        for line in body:
            if index < len(line):
                width = max(width, len(line[index]))
        widths.append(width)

    lines = [separator.join(head)]
    for line in body:
        cells = []
        for index in range(column_count):
            cell = line[index] if index < len(line) else ""
            cells.append(cell.ljust(widths[index]))
        lines.append(separator.join(cells).rstrip())
    return lines


def _print_lines(lines: Sequence[str], output=None) -> None:
    """Print the lines of a report."""
    writer = output or print
    for line in lines:
        writer(line)


# =============================================================================
# The selection of the records (SPEC 4.6)
# =============================================================================

def select_report_records(records: Dict[str, Dict[str, Any]],
                          status: Optional[str] = None,
                          criticality: Optional[str] = None,
                          kind: Optional[str] = None,
                          service: Optional[str] = None,
                          text: Optional[str] = None,
                          method_type: Optional[str] = None,
                          label: Optional[str] = None,
                          via: Optional[str] = None,
                          storage: Optional[str] = None
                          ) -> List[Tuple[str, Dict[str, Any]]]:
    """
    Select the records of a report (the reports that are not method-based):
    the record-level filters select the records, the method-level filters
    select the records that have at least one method satisfying all of them
    at once. Without a method-level filter every record is kept.
    The result is sorted by ID.
    """
    has_method_filter = any([method_type, label, via, storage])
    selected = []
    for record_id in sorted(records):
        record = records[record_id]
        if not record_matches(record, record_id, status=status,
                              criticality=criticality, kind=kind,
                              service=service, text=text):
            continue
        if has_method_filter:
            matched = any(True for _ in iter_matching_methods(
                record, method_type=method_type, label=label,
                via=via, storage=storage))
            if not matched:
                continue
        selected.append((record_id, record))
    return selected


# =============================================================================
# The selection of the methods of the method-based reports (SPEC 4.6)
# =============================================================================

def iter_report_methods(records: Dict[str, Dict[str, Any]],
                        required_type: Optional[str] = None,
                        **filters_kwargs) -> Iterator[Tuple[str, Dict[str, Any],
                                                            str, int,
                                                            Dict[str, Any]]]:
    """
    Yield the methods of the method-based reports (`vaults`, `sms`,
    `phones`): (the ID of the record, the record, the section, the index,
    the method).
    `required_type` is the type of the methods of the report itself (the
    type of `sms`, the type of `vaults`).
    The record-level filters select the records, the method-level filters
    select the methods (a method matches only if it satisfies all of them
    at once). Both sections are searched, `auth_methods` first.
    The result is sorted by ID, then by section, then by the position.
    """
    method_type = filters_kwargs.pop("method_type", None)
    label = filters_kwargs.pop("label", None)
    via = filters_kwargs.pop("via", None)
    storage = filters_kwargs.pop("storage", None)

    for record_id in sorted(records):
        record = records[record_id]
        if not record_matches(record, record_id, **filters_kwargs):
            continue
        for section in SECTION_ORDER:
            methods = record.get(section, [])
            if not isinstance(methods, list):
                continue
            for index, method in enumerate(methods):
                if not isinstance(method, dict):
                    continue
                if required_type is not None and method.get("type") != required_type:
                    continue
                if not method_matches(method, method_type=method_type,
                                      label=label, via=via, storage=storage):
                    continue
                yield record_id, record, section, index, method


# =============================================================================
# The reports
# =============================================================================

def _refuse_common_options(name: str, by: Optional[str],
                            created_before: Optional[str],
                            created_after: Optional[str],
                            order: Optional[str]) -> None:
    """
    Refuse the options of the other reports (the exit code is 2).
    """
    if by is not None:
        raise InvalidReportParameters(
            f"the report '{name}' has no --by option")
    if created_before is not None or created_after is not None:
        raise InvalidReportParameters(
            f"the report '{name}' has no date options")
    if order is not None:
        raise InvalidReportParameters(
            f"the report '{name}' has no --order option")


def _refuse_recovery_options(name: str, has_recovery: bool,
                              no_recovery: bool,
                              recovery_type: Optional[str]) -> None:
    """
    Refuse the options of the report `recovery` for the other reports
    (the exit code is 2).
    """
    if has_recovery or no_recovery or recovery_type is not None:
        raise InvalidReportParameters(
            f"the report '{name}' has no --has, --none or --type option")


def _validate_options(name: str, by: Optional[str],
                      created_before: Optional[str], created_after: Optional[str],
                      order: Optional[str],
                      has_recovery: bool = False,
                      no_recovery: bool = False,
                      recovery_type: Optional[str] = None,
                      method_type: Optional[str] = None) -> Dict[str, Any]:
    """
    Check the options of a report. The options of the other reports are
    refused, an invalid value gives the exit code 2.
    Returns the checked values.
    """
    checked: Dict[str, Any] = {}

    if name != "recovery":
        # The options of the report `recovery` belong to that report only.
        _refuse_recovery_options(name, has_recovery, no_recovery,
                                 recovery_type)

    if name == "count":
        if created_before is not None or created_after is not None:
            raise InvalidReportParameters(
                "the report 'count' has no date options")
        if order is not None:
            raise InvalidReportParameters(
                "the report 'count' has no --order option")
        if by is None:
            raise InvalidReportParameters(
                "the report 'count' needs --by " + "|".join(COUNT_BY_VALUES))
        if by not in COUNT_BY_VALUES:
            raise InvalidReportParameters(
                "the value of --by must be one of " + "|".join(COUNT_BY_VALUES))
        checked["by"] = by

    elif name == "created":
        if by is not None:
            raise InvalidReportParameters(
                "the report 'created' has no --by option")
        if order is not None and order not in CREATED_ORDERS:
            raise InvalidReportParameters(
                "the value of --order must be one of " + "|".join(CREATED_ORDERS))
        checked["order"] = order or CREATED_ORDERS[0]
        checked["created_before"] = _parse_report_date(created_before)
        checked["created_after"] = _parse_report_date(created_after)

    elif name == "auth-methods":
        if by is not None:
            raise InvalidReportParameters(
                "the report 'auth-methods' has no --by option")
        if created_before is not None or created_after is not None:
            raise InvalidReportParameters(
                "the report 'auth-methods' has no date options")
        if order is not None and order not in AUTH_METHOD_ORDERS:
            raise InvalidReportParameters(
                "the value of --order must be one of "
                + "|".join(AUTH_METHOD_ORDERS))
        checked["order"] = order or AUTH_METHOD_ORDERS[0]

    elif name == "recovery":
        _refuse_common_options(name, by, created_before, created_after, order)
        if has_recovery and no_recovery:
            raise InvalidReportParameters(
                "the options --has and --none cannot be used together")
        if not has_recovery and not no_recovery:
            raise InvalidReportParameters(
                "the report 'recovery' needs --has or --none")
        if recovery_type is not None and not has_recovery:
            raise InvalidReportParameters(
                "the option --type can be used only with --has")
        checked["has"] = has_recovery
        checked["none"] = no_recovery
        checked["type"] = recovery_type

    elif name == "vaults":
        _refuse_common_options(name, by, created_before, created_after, order)
        # The type of the methods of the report: the default is `password`.
        checked["method"] = method_type or DEFAULT_VAULT_METHOD
        if checked["method"] == NO_STORAGE_METHOD:
            raise InvalidReportParameters(
                f"the type '{NO_STORAGE_METHOD}' cannot have a storage, "
                "so it cannot be shown by the report 'vaults'")

    elif name in ("sms", "phones"):
        _refuse_common_options(name, by, created_before, created_after, order)
        if method_type is not None:
            raise InvalidReportParameters(
                f"the report '{name}' has no --method option")

    return checked


def _parse_report_date(value: Optional[str]) -> Optional[datetime.date]:
    """Parse an ISO date of a report (an invalid date is an error)."""
    if value is None:
        return None
    try:
        return datetime.date.fromisoformat(value.strip())
    except (ValueError, AttributeError) as error:
        raise InvalidReportParameters(
            f"the date must be in YYYY-MM-DD format: {value}") from error


def _record_created(record: Dict[str, Any]) -> Optional[datetime.date]:
    """The date of the record in the catalog (None when it is not usable)."""
    value = record.get("created")
    if value is None:
        return None
    try:
        return datetime.date.fromisoformat(normalize_date(value))
    except (ValueError, TypeError):
        return None


def _count_report(records: Dict[str, Dict[str, Any]], by: str,
                  **filters_kwargs) -> List[str]:
    """The report `count` (SPEC 4.7)."""
    counter: Dict[str, int] = {}

    if by in ("method-type", "storage"):
        # A method-based report: the method-level filters select the
        # methods, the record-level filters select the records.
        method_kwargs = {}
        record_kwargs = {}
        for key, value in filters_kwargs.items():
            if key in ("method_type", "label", "via", "storage"):
                method_kwargs[key] = value
            else:
                record_kwargs[key] = value
        for _record, _section, _index, method in select_methods(
                records, **method_kwargs, **record_kwargs):
            if by == "method-type":
                value = method.get("type") or "(no type)"
            else:
                value = method.get("storage")
                if not value:
                    continue
            counter[value] = counter.get(value, 0) + 1
    else:
        for _record_id, record in select_report_records(records,
                                                        **filters_kwargs):
            value = record.get(by) or f"(no {by})"
            counter[value] = counter.get(value, 0) + 1

    if not counter:
        return [NOTHING_FOUND]

    # The rows are sorted by COUNT descending, the ties by the value
    # ascending.
    rows = sorted(counter.items(), key=lambda item: (-item[1], item[0]))

    lines = []
    if by in ("service", "kind"):
        lines.append(SPELLING_NOTE)
    lines.extend(format_table(["VALUE", "COUNT"], rows))
    lines.append(f"total: {sum(counter.values())}")
    return lines


def _created_report(records: Dict[str, Dict[str, Any]], order: str,
                    created_before: Optional[datetime.date],
                    created_after: Optional[datetime.date],
                    **filters_kwargs) -> List[str]:
    """The report `created` (SPEC 4.7)."""
    today_date = today()
    rows = []
    for record_id, record in select_report_records(records, **filters_kwargs):
        created = _record_created(record)
        if created is None:
            continue
        # The bounds are strict.
        if created_before is not None and not created < created_before:
            continue
        if created_after is not None and not created > created_after:
            continue
        rows.append({
            "id": record_id,
            "created": created,
            "criticality": record.get("criticality", ""),
            "title": record.get("title", ""),
            "age": (today_date - created).days,
        })

    if not rows:
        return [NOTHING_FOUND]

    # The default order is oldest-first, the ties are by ID.
    if order == "newest-first":
        rows.sort(key=lambda row: (-row["created"].toordinal(), row["id"]))
    else:
        rows.sort(key=lambda row: (row["created"].toordinal(), row["id"]))

    return format_table(
        ["ID", "CRITICALITY", "CREATED", "AGE_DAYS", "TITLE"],
        [[row["id"], row["criticality"], row["created"].isoformat(),
          str(row["age"]), row["title"]] for row in rows],
    )


def _auth_methods_report(records: Dict[str, Dict[str, Any]], order: str,
                         **filters_kwargs) -> List[str]:
    """The report `auth-methods` (SPEC 4.7)."""
    rows = []
    for record_id, record in select_report_records(records, **filters_kwargs):
        methods = [method for method in record.get("auth_methods", [])
                   if isinstance(method, dict)]
        types = ",".join([str(method.get("type") or "") for method in methods])
        if not types:
            types = "(none)"
        rows.append({
            "id": record_id,
            "criticality": record.get("criticality", ""),
            "count": len(methods),
            "types": types,
        })

    if not rows:
        return [NOTHING_FOUND]

    # The default order is most-first, the ties are by ID.
    if order == "fewest-first":
        rows.sort(key=lambda row: (row["count"], row["id"]))
    else:
        rows.sort(key=lambda row: (-row["count"], row["id"]))

    return format_table(
        ["ID", "CRITICALITY", "COUNT", "TYPES"],
        [[row["id"], row["criticality"], str(row["count"]), row["types"]]
         for row in rows],
    )


def _recovery_methods(record: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The methods of the section `recovery` of a record (the valid ones)."""
    methods = record.get("recovery", [])
    if not isinstance(methods, list):
        return []
    return [method for method in methods if isinstance(method, dict)]


def _recovery_report(records: Dict[str, Dict[str, Any]],
                     want_has: bool,
                     want_none: bool,
                     recovery_type: Optional[str],
                     **filters_kwargs) -> List[str]:
    """
    The report `recovery` (SPEC 4.7).
    `--has`: the records with at least one recovery method;
    `--none`: the records whose `recovery` key is absent or whose list is
    empty. `--type` keeps the records that have a recovery method of that
    type. The rows are sorted by ID.
    """
    rows = []
    for record_id, record in select_report_records(records, **filters_kwargs):
        methods = _recovery_methods(record)
        if want_none:
            # The key is absent or the list is empty.
            if methods:
                continue
            types = "(none)"
        else:
            if not methods:
                continue
            if recovery_type is not None:
                matching = [method for method in methods
                            if method.get("type") == recovery_type]
                if not matching:
                    continue
            types = ",".join([str(method.get("type") or "") for method in methods])
        rows.append({
            "id": record_id,
            "criticality": record.get("criticality", ""),
            "types": types,
        })

    if not rows:
        return [NOTHING_FOUND]

    # The rows are sorted by ID.
    rows.sort(key=lambda row: row["id"])

    return format_table(
        ["ID", "CRITICALITY", "TYPES"],
        [[row["id"], row["criticality"], row["types"]] for row in rows],
    )


def _vault_report(records: Dict[str, Dict[str, Any]], method_type: str,
                  **filters_kwargs) -> List[str]:
    """
    The report `vaults` (SPEC 4.7).
    One row per method that has a `storage`, in both sections, of the type
    given by `--method`. The method-level filters select the methods (SPEC
    4.6). The rows are sorted by vault, then by ID, then by section
    (auth_methods first), then by the position in the section.
    """
    rows = []
    for record_id, record, section, index, method in iter_report_methods(
            records, required_type=method_type, **filters_kwargs):
        storage = method.get("storage")
        if not storage:
            continue
        rows.append({
            "id": record_id,
            "criticality": record.get("criticality", ""),
            "vault": storage,
            "type": method.get("type") or "",
            "label": method.get("label") or "",
            "rotated": method.get("rotated") or "",
            "rotation_days": method.get("rotation_days") or "",
            "section": section,
            "index": index,
        })

    if not rows:
        return [NOTHING_FOUND]

    # The rows are sorted by vault (vault1, vault2, vault3), then by ID,
    # then by section (auth_methods first), then by the position.
    def sort_key(row):
        vault = row["vault"]
        if vault in VAULT_ORDER:
            vault_rank = VAULT_ORDER.index(vault)
        else:
            vault_rank = len(VAULT_ORDER)
        section_rank = SECTION_ORDER.index(row["section"])
        return (vault_rank, row["id"], section_rank, row["index"])

    rows.sort(key=sort_key)

    return format_table(
        ["ID", "CRITICALITY", "VAULT", "TYPE", "LABEL", "ROTATED",
         "ROTATION_DAYS"],
        [[row["id"], row["criticality"], row["vault"], row["type"],
          row["label"], row["rotated"], row["rotation_days"]]
         for row in rows],
    )


def _sms_report(records: Dict[str, Dict[str, Any]],
                **filters_kwargs) -> List[str]:
    """
    The report `sms` (SPEC 4.7).
    One row per `sms` method, in both sections. `FACTOR` and `ROLE` are
    shown only for the methods of `auth_methods` (the effective values with
    the marks of 4.5); for the methods of `recovery` they are `-`.
    The rows are sorted by LABEL, then by ID, then by section (auth_methods
    first), then by the position in the section.
    """
    rows = []
    for record_id, record, section, index, method in iter_report_methods(
            records, required_type="sms", **filters_kwargs):
        if section == "auth_methods":
            factor = format_effective_value(*effective_factor(method))
            role = format_effective_value(*effective_role(method))
        else:
            # The recovery methods have no factor and no role.
            factor = ""
            role = ""
        rows.append({
            "label": method.get("label") or "",
            "id": record_id,
            "criticality": record.get("criticality", ""),
            "section": section,
            "factor": factor,
            "role": role,
            "index": index,
        })

    if not rows:
        return [NOTHING_FOUND]

    # The rows are sorted by LABEL, then by ID, then by section, then by
    # the position.
    def sort_key(row):
        section_rank = SECTION_ORDER.index(row["section"])
        return (row["label"], row["id"], section_rank, row["index"])

    rows.sort(key=sort_key)

    return format_table(
        ["LABEL", "ID", "CRITICALITY", "SECTION", "FACTOR", "ROLE"],
        [[row["label"], row["id"], row["criticality"], row["section"],
          row["factor"], row["role"]] for row in rows],
    )


def _phones_report(records: Dict[str, Dict[str, Any]],
                   **filters_kwargs) -> List[str]:
    """
    The report `phones` (SPEC 4.7).
    The `sms` methods are grouped by their label. `RECORDS` is the number
    of the distinct records (a record with `sms` in both sections counts
    once), the three other columns split the records by their criticality.
    The rows are sorted by RECORDS descending, the ties by the label.
    """
    # label -> {record id -> criticality}
    groups: Dict[str, Dict[str, str]] = {}
    for record_id, record, _section, _index, method in iter_report_methods(
            records, required_type="sms", **filters_kwargs):
        label = method.get("label") or ""
        # The same record in the two sections counts once.
        groups.setdefault(label, {})[record_id] = record.get("criticality", "")

    if not groups:
        return [NOTHING_FOUND]

    rows = []
    for label in sorted(groups):
        record_ids = groups[label]
        counts = {"critical": 0, "useful": 0, "trivial": 0}
        for criticality in record_ids.values():
            if criticality in counts:
                counts[criticality] += 1
        rows.append({
            "label": label,
            "records": len(record_ids),
            "critical": counts["critical"],
            "useful": counts["useful"],
            "trivial": counts["trivial"],
        })

    # The rows are sorted by RECORDS descending, the ties by the label.
    rows.sort(key=lambda row: (-row["records"], row["label"]))

    return format_table(
        ["LABEL", "RECORDS", "CRITICAL", "USEFUL", "TRIVIAL"],
        [[row["label"], str(row["records"]), str(row["critical"]),
          str(row["useful"]), str(row["trivial"])] for row in rows],
    )


def build_report(name: str, records: Dict[str, Dict[str, Any]],
                 checked: Dict[str, Any], **filters_kwargs) -> List[str]:
    """Build the lines of a report (the name is checked before)."""
    if name == "count":
        return _count_report(records, checked["by"], **filters_kwargs)
    if name == "created":
        return _created_report(records, checked["order"],
                               checked["created_before"],
                               checked["created_after"], **filters_kwargs)
    if name == "recovery":
        return _recovery_report(records, checked["has"], checked["none"],
                                checked["type"], **filters_kwargs)
    if name == "vaults":
        # The option `--method` of the report `vaults` is the type of the
        # methods it shows: it is not a filter of its own.
        filters_kwargs = dict(filters_kwargs)
        filters_kwargs.pop("method_type", None)
        return _vault_report(records, checked["method"], **filters_kwargs)
    if name == "sms":
        return _sms_report(records, **filters_kwargs)
    if name == "phones":
        return _phones_report(records, **filters_kwargs)
    return _auth_methods_report(records, checked["order"], **filters_kwargs)


# =============================================================================
# The arguments of the command (SPEC 4.7)
# =============================================================================

def add_report_arguments(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    """
    Add the arguments of the command `report` to an argument parser:
    the name of the report, the options of the reports and the shared
    filters of `filters.py`.
    """
    parser.add_argument(
        "name",
        help="The name of the report: " + ", ".join(REPORT_NAMES),
    )
    parser.add_argument(
        "--by",
        help="count: what to count (service, kind, status, criticality, "
             "method-type, storage)",
    )
    parser.add_argument(
        "--created-before", metavar="D",
        help="created: only the records created before the date D "
             "(the date of the record in the catalog, strict)",
    )
    parser.add_argument(
        "--created-after", metavar="D",
        help="created: only the records created after the date D "
             "(the date of the record in the catalog, strict)",
    )
    parser.add_argument(
        "--order",
        help="created: oldest-first or newest-first; "
             "auth-methods: most-first or fewest-first",
    )
    parser.add_argument(
        "--has",
        action="store_true",
        help="recovery: only the records that have a recovery method",
    )
    parser.add_argument(
        "--none",
        action="store_true",
        help="recovery: only the records without a recovery method",
    )
    parser.add_argument(
        "--type", metavar="TYPE",
        help="recovery: only the records that have a recovery method "
             "of this type (with --has)",
    )
    filters.add_filter_arguments(parser)
    _set_label_help(parser)
    return parser


def _set_label_help(parser: argparse.ArgumentParser) -> None:
    """
    The help text of the option `--label` of the command `report` (SPEC 4.7):
    the label identifies a phone, the catalog stores no phone numbers.
    The help text of the command `find` is not changed.
    """
    for action in parser._actions:
        if action.dest == "label":
            action.help = ("Label: the identifier of the phone "
                           "(the catalog stores no phone numbers)")
            return


def create_report_parser() -> argparse.ArgumentParser:
    """The parser of the command `report` (used by the shell session)."""
    parser = argparse.ArgumentParser(prog="catalog report", add_help=False)
    add_report_arguments(parser)
    return parser


def report_options(args) -> Dict[str, Any]:
    """The options of a report from the parsed arguments."""
    return {
        "by": getattr(args, "by", None),
        "created_before": getattr(args, "created_before", None),
        "created_after": getattr(args, "created_after", None),
        "order": getattr(args, "order", None),
        "has_recovery": getattr(args, "has", False),
        "no_recovery": getattr(args, "none", False),
        "recovery_type": getattr(args, "type", None),
        "status": getattr(args, "status", None),
        "criticality": getattr(args, "criticality", None),
        "kind": getattr(args, "kind", None),
        "service": getattr(args, "service", None),
        "text": getattr(args, "text", None),
        "method_type": getattr(args, "method", None),
        "label": getattr(args, "label", None),
        "via": getattr(args, "via", None),
        "storage": getattr(args, "storage", None),
    }


# =============================================================================
# The command
# =============================================================================

def report_command(store, name: str,
                   by: Optional[str] = None,
                   created_before: Optional[str] = None,
                   created_after: Optional[str] = None,
                   order: Optional[str] = None,
                   has_recovery: bool = False,
                   no_recovery: bool = False,
                   recovery_type: Optional[str] = None,
                   status: Optional[str] = None,
                   criticality: Optional[str] = None,
                   kind: Optional[str] = None,
                   service: Optional[str] = None,
                   text: Optional[str] = None,
                   method_type: Optional[str] = None,
                   label: Optional[str] = None,
                   via: Optional[str] = None,
                   storage: Optional[str] = None,
                   output=None,
                   error=None) -> int:
    """
    The command `report NAME` (SPEC 4.7).
    The command is read-only: it never writes and never calls commit().
    Returns the exit code: 0 success, 2 invalid parameters.
    """
    writer = output or print
    error_writer = error or (lambda message: print(message))

    if name not in REPORT_NAMES:
        error_writer(f"Unknown report: {name}. The reports are: "
                     + ", ".join(REPORT_NAMES) + ".")
        return 2

    try:
        checked = _validate_options(name, by, created_before,
                                    created_after, order,
                                    has_recovery=has_recovery,
                                    no_recovery=no_recovery,
                                    recovery_type=recovery_type,
                                    method_type=method_type)
    except InvalidReportParameters as exception:
        error_writer(f"Invalid parameters: {exception}")
        return 2

    records, unreadable = load_records(store)

    lines: List[str] = []
    if unreadable > 0:
        lines.append(UNREADABLE_NOTE.format(count=unreadable))

    filters_kwargs = {
        "status": status,
        "criticality": criticality,
        "kind": kind,
        "service": service,
        "text": text,
        "method_type": method_type,
        "label": label,
        "via": via,
        "storage": storage,
    }

    try:
        lines.extend(build_report(name, records, checked, **filters_kwargs))
    except InvalidReportParameters as exception:
        error_writer(f"Invalid parameters: {exception}")
        return 2

    _print_lines(lines, writer)
    return 0


def report_session_handler(session, args) -> int:
    """
    The handler of the command `report` in the shell session (SPEC 4.12).
    The arguments are the ones of the shared parser; when the command was
    parsed by the generic parser, they are parsed here.
    """
    if hasattr(args, "name"):
        parsed = args
    else:
        try:
            parsed = create_report_parser().parse_args(
                list(getattr(args, "arguments", []) or []))
        except SystemExit:
            session.error("Invalid parameters of the report.")
            return 2
    return report_command(session.store, parsed.name,
                           output=session.output,
                           error=session.error,
                           **report_options(parsed))


__all__ = [
    "REPORT_NAMES",
    "COUNT_BY_VALUES",
    "CREATED_ORDERS",
    "AUTH_METHOD_ORDERS",
    "DEFAULT_VAULT_METHOD",
    "NO_STORAGE_METHOD",
    "NOTHING_FOUND",
    "InvalidReportParameters",
    "today",
    "load_records",
    "format_table",
    "select_report_records",
    "iter_report_methods",
    "build_report",
    "add_report_arguments",
    "create_report_parser",
    "report_options",
    "report_command",
    "report_session_handler",
]
