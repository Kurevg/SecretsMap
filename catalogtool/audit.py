# SPDX-License-Identifier: GPL-3.0-only
"""
The command `audit` (SPEC 4.8): the findings and the checks A01 to A08.

The module is read-only (SPEC 4.9): it never writes a file, never calls
commit() and imports no cryptography. The records are read through the
store (the rule of 4.3).

The public parts:
  - Finding: a finding (the code of the check, its status, its text)
  - CHECKS: the registry of the checks; a later step adds a check with one
    function (register_check)
  - load_scope(store): the scope of the audit (the active readable
    records, the number of the archived and of the unreadable records)
  - evaluate(scope): the result of every check (its status and its findings)
  - audit_command(store, ...): the command itself
"""
import argparse
import datetime
import sys
from typing import (Any, Callable, Dict, List, NamedTuple, Optional,
                    Sequence, Tuple)

from . import analytics
from . import settings
from .analytics import format_table
from .graph import build_edges, cycle_groups, dependents
from .model import (CRITICALITY_RANK, VAULT_RANK, effective_factor,
                    effective_role, normalize_date,
                    required_vault_for_criticality, vault_above_required,
                    vault_below_required)
from .records import load_yaml
from .store import extract_id_from_filename, list_record_files


# =============================================================================
# The statuses and their order (SPEC 4.2)
# =============================================================================

STATUS_OK = "OK"
STATUS_WARNING = "WARNING"
STATUS_ALERT = "ALERT"

# In all the outputs the statuses are sorted OK, WARNING, ALERT, so that
# the ALERT is at the bottom and survives the truncation of the console.
STATUS_ORDER = (STATUS_OK, STATUS_WARNING, STATUS_ALERT)

STATUS_RANK = {STATUS_OK: 0, STATUS_WARNING: 1, STATUS_ALERT: 2}


# The two lines that are printed at every run (SPEC 4.8)
ARCHIVED_NOTE = "archived not checked: {count}"
UNREADABLE_NOTE = "unreadable records skipped: {count}"

# The sections in the order of the output (auth_methods first)
SECTION_ORDER = ("auth_methods", "recovery")

# The value of the option --details that means every check
ALL_CODES = "all"

# The groups of the findings inside a block: the suspicious block of A02
# (group 0) is shown before the other findings (group 1).
GROUP_SUSPICIOUS = 0
GROUP_OTHER = 1


# =============================================================================
# The findings and the registry of the checks
# =============================================================================

class Finding(NamedTuple):
    """
    One finding of a check: the code of the check, the status of the
    finding and its text (SPEC 4.8).
    The group orders the findings inside a block (the suspicious block of
    A02 comes first).
    """
    code: str
    status: str
    text: str
    group: int = GROUP_OTHER


class Check(NamedTuple):
    """One check of the registry: its code, its name and its function."""
    code: str
    name: str
    function: Callable[["AuditScope"], List[Finding]]


# The registry of the checks. A later step adds a check with one function:
#
#     register_check("A05", "Password label shared between records", check_a05)
#
CHECKS: Dict[str, Check] = {}


def register_check(code: str, name: str,
                   function: Callable[["AuditScope"], List[Finding]]) -> None:
    """Register a check of the audit."""
    CHECKS[code] = Check(code, name, function)


def unregister_check(code: str) -> None:
    """Remove a check from the registry (used by the tests)."""
    CHECKS.pop(code, None)


def worst_status(findings: Sequence[Finding]) -> str:
    """
    The status of a check: the worst status of its findings, OK when it has
    no findings (SPEC 4.8).
    """
    status = STATUS_OK
    for finding in findings:
        if STATUS_RANK.get(finding.status, 0) > STATUS_RANK[status]:
            status = finding.status
    return status


# =============================================================================
# The scope of the audit (SPEC 4.8)
# =============================================================================

class AuditScope:
    """
    The scope of an audit: the active readable records (the ones that are
    checked), all the readable records (an archived parent is compared by
    its stored criticality in A04), the number of the archived records and
    the number of the unreadable records.
    """

    def __init__(self) -> None:
        self.active: Dict[str, Dict[str, Any]] = {}
        self.readable: Dict[str, Dict[str, Any]] = {}
        self.archived = 0
        self.unreadable = 0


def load_scope(store) -> AuditScope:
    """
    Read the records of the store and build the scope of the audit.
    A record file that cannot be read or parsed is unreadable (E01) and is
    counted, but it is not checked.
    The file name gives the status of a record (the archived files are the
    ones with the suffix `.archived.yaml`); a record whose `status` field
    says `archived` is treated as archived too.
    """
    scope = AuditScope()
    archived_records: Dict[str, Dict[str, Any]] = {}

    for filename, status in list_record_files(store):
        file_id = extract_id_from_filename(filename)
        if file_id is None:
            # Not a record file: it is neither a record nor an unreadable
            # record.
            continue
        try:
            record = load_yaml(store.read(filename))
        except Exception:
            scope.unreadable += 1
            continue
        if not isinstance(record, dict):
            scope.unreadable += 1
            continue
        # The record is known by the ID it declares; the name of the file
        # is the fallback (as in `find` and in the reports).
        record_id = record.get("id")
        if not isinstance(record_id, str) or not record_id:
            record_id = file_id
        if status == "archived" or record.get("status") == "archived":
            scope.archived += 1
            archived_records.setdefault(record_id, record)
        else:
            scope.active[record_id] = record

    # The active record wins over the archived one of the same ID.
    for record_id, record in archived_records.items():
        scope.readable[record_id] = record
    for record_id, record in scope.active.items():
        scope.readable[record_id] = record

    return scope


def methods_of(record: Dict[str, Any],
               section: str) -> List[Dict[str, Any]]:
    """The methods of a section of a record (the valid ones, in file order)."""
    methods = record.get(section)
    if not isinstance(methods, list):
        return []
    return [method for method in methods if isinstance(method, dict)]


def criticality_of(record: Dict[str, Any]) -> Optional[str]:
    """The criticality of a record when it is a known one."""
    criticality = record.get("criticality")
    if criticality in CRITICALITY_RANK:
        return criticality
    return None


# =============================================================================
# A01: critical record without `recovery`
# =============================================================================

def check_a01(scope: AuditScope) -> List[Finding]:
    """
    A01 (SPEC 4.8): the active critical records whose `recovery` is absent
    or empty. The status of the finding is WARNING.
    """
    findings: List[Finding] = []
    for record_id in sorted(scope.active):
        record = scope.active[record_id]
        if record.get("criticality") != "critical":
            continue
        if methods_of(record, "recovery"):
            continue
        findings.append(Finding("A01", STATUS_WARNING,
                                f"{record_id}: critical record without recovery"))
    return findings


# =============================================================================
# A02: critical record without a main second factor
# =============================================================================

def check_a02(scope: AuditScope) -> List[Finding]:
    """
    A02 (SPEC 4.8): the active critical records.

    The record is exempt when it has at least one first-factor method and
    all of them are `sso` (the second factor is then the job of the
    provider). A `passkey` alone is not enough.

    - ALERT when the record is not exempt and has no method with the
      effective factor `second` and the effective role `main`;
    - otherwise WARNING when any method, of any factor, has the effective
      role `alternative`;
    - independently: the methods of `auth_methods` whose `factor` or `role`
      is absent in the file form the suspicious block. Such a record gets
      at least a WARNING, never an ALERT from this alone.
    """
    findings: List[Finding] = []

    for record_id in sorted(scope.active):
        record = scope.active[record_id]
        if record.get("criticality") != "critical":
            continue

        first_factor_methods: List[Dict[str, Any]] = []
        first_factor_indexes: List[int] = []
        alternative_indexes: List[int] = []
        has_main_second = False
        suspicious_indexes: List[int] = []

        for index, method in enumerate(methods_of(record, "auth_methods")):
            factor, _factor_source = effective_factor(method)
            role, _role_source = effective_role(method)
            if factor == "first":
                first_factor_methods.append(method)
                first_factor_indexes.append(index)
            if factor == "second" and role == "main":
                has_main_second = True
            if "factor" not in method or "role" not in method:
                suspicious_indexes.append(index)

        # An alternative way in: a method of any factor and any section
        # with the effective role `alternative`.
        for section in SECTION_ORDER:
            for index, method in enumerate(methods_of(record, section)):
                role, _role_source = effective_role(method)
                if role == "alternative":
                    alternative_indexes.append(f"{section}[{index}]")

        exempt = (bool(first_factor_methods)
                  and all(method.get("type") == "sso"
                          for method in first_factor_methods))

        # The suspicious block comes first (SPEC 4.8).
        if suspicious_indexes:
            indexes = ", ".join(f"auth_methods[{index}]"
                                for index in suspicious_indexes)
            findings.append(Finding(
                "A02", STATUS_WARNING,
                f"{record_id}: {indexes} have no factor or no "
                f"role in the file; add factor and role with 'edit'",
                GROUP_SUSPICIOUS))

        if not exempt and not has_main_second:
            indexes = ", ".join(f"auth_methods[{index}]"
                                for index in first_factor_indexes)
            findings.append(Finding(
                "A02", STATUS_ALERT,
                f"{record_id}: no main second factor "
                f"(the first factor is {indexes}); "
                f"the record is not an sso-only record",
                GROUP_OTHER))
        elif alternative_indexes:
            indexes = ", ".join(alternative_indexes)
            findings.append(Finding(
                "A02", STATUS_WARNING,
                f"{record_id}: an alternative way in ({indexes})",
                GROUP_OTHER))

    return findings


# =============================================================================
# A03: criticality against `storage`
# =============================================================================

def check_a03(scope: AuditScope) -> List[Finding]:
    """
    A03 (SPEC 4.8): every method that has a `storage`, in both sections, of
    the active records. With the ranks of 4.5: a `storage` rank below the
    criticality rank gives an ALERT (a higher criticality kept in a lower
    vault), a rank above gives a WARNING (a lower criticality kept in a
    higher vault).
    """
    findings: List[Finding] = []

    for record_id in sorted(scope.active):
        record = scope.active[record_id]
        criticality = criticality_of(record)
        if criticality is None:
            continue
        required = required_vault_for_criticality(criticality)
        for section in SECTION_ORDER:
            for index, method in enumerate(methods_of(record, section)):
                storage = method.get("storage")
                if not isinstance(storage, str) or storage not in VAULT_RANK:
                    continue
                if vault_below_required(criticality, storage):
                    status = STATUS_ALERT
                elif vault_above_required(criticality, storage):
                    status = STATUS_WARNING
                else:
                    continue
                findings.append(Finding(
                    "A03", status,
                    f"{record_id}: {section}[{index}] {method.get('type') or ''} "
                    f"criticality={criticality} storage={storage} "
                    f"required vault={required}"))

    return findings


# =============================================================================
# A04: criticality against the `via` parents
# =============================================================================

def check_a04(scope: AuditScope) -> List[Finding]:
    """
    A04 (SPEC 4.8): for every active record C and every method of C (both
    sections) with a `via` P, where P exists and is readable: a rank of P
    lower than the rank of C gives an ALERT, a higher rank gives a
    WARNING, equal ranks give no finding. An archived P is compared by its
    stored criticality. An archived C is not checked. A `via` to a missing
    or unreadable record is skipped.
    """
    findings: List[Finding] = []

    for record_id in sorted(scope.active):
        record = scope.active[record_id]
        criticality = criticality_of(record)
        if criticality is None:
            continue
        for section in SECTION_ORDER:
            for index, method in enumerate(methods_of(record, section)):
                via = method.get("via")
                if not isinstance(via, str) or not via:
                    continue
                parent = scope.readable.get(via)
                if parent is None:
                    # A missing or unreadable parent is skipped.
                    continue
                parent_criticality = criticality_of(parent)
                if parent_criticality is None:
                    continue
                difference = (CRITICALITY_RANK[criticality]
                              - CRITICALITY_RANK[parent_criticality])
                if difference > 0:
                    status = STATUS_ALERT
                elif difference < 0:
                    status = STATUS_WARNING
                else:
                    continue
                findings.append(Finding(
                    "A04", status,
                    f"{record_id} ({criticality}) -> {via} "
                    f"({parent_criticality}) via "
                    f"{method.get('type') or ''} in {section}[{index}]: "
                    f"rank difference {difference}"))

    return findings


# =============================================================================
# A05: a password label shared between records
# =============================================================================

def check_a05(scope: AuditScope) -> List[Finding]:
    """
    A05 (SPEC 4.8): the groups of `password` methods that have a `label`,
    over the active records, by the value of the label.

    A group with two or more distinct records is a finding: ALERT when any
    record of the group is `critical`, otherwise WARNING. The labels of the
    `sms` and `hardware_key` methods are not considered (a shared phone or
    a shared key is expected).
    """
    groups: Dict[str, List[str]] = {}

    for record_id in sorted(scope.active):
        record = scope.active[record_id]
        for section in SECTION_ORDER:
            for method in methods_of(record, section):
                if method.get("type") != "password":
                    # Only the labels of the `password` methods count.
                    continue
                label = method.get("label")
                if not isinstance(label, str) or not label:
                    continue
                record_ids = groups.setdefault(label, [])
                if record_id not in record_ids:
                    record_ids.append(record_id)

    findings: List[Finding] = []
    for label in sorted(groups):
        record_ids = groups[label]
        if len(record_ids) < 2:
            # A label used by one record only is not shared.
            continue
        criticalities = [criticality_of(scope.active[record_id])
                         for record_id in record_ids]
        status = (STATUS_ALERT
                  if "critical" in criticalities
                  else STATUS_WARNING)
        details = ", ".join(
            f"{record_id} ({criticality or 'unknown'})"
            for record_id, criticality in zip(record_ids, criticalities)
        )
        findings.append(Finding(
            "A05", status,
            f"label {label}: the same password is used by "
            f"{len(record_ids)} records: {details}"))

    return findings


# =============================================================================
# A06: an overdue rotation
# =============================================================================

def today() -> datetime.date:
    """
    The local date of today (SPEC 4.6). The clock helper of `analytics.py`
    is used, so that it is replaceable in the tests.
    """
    return analytics.today()


def _parse_rotation_date(value: Any) -> Optional[datetime.date]:
    """
    The date of a `rotated` field (None when it is not usable).
    A date written without quotes comes from the YAML loader as a
    `datetime.date`; a string is normalized first.
    """
    if isinstance(value, datetime.datetime):
        if value.time() != datetime.time.min:
            return None
        return value.date()
    if isinstance(value, datetime.date):
        return value
    if not isinstance(value, str):
        return None
    try:
        return datetime.date.fromisoformat(normalize_date(value.strip()))
    except ValueError:
        return None


def check_a06(scope: AuditScope) -> List[Finding]:
    """
    A06 (SPEC 4.8): the methods that have a `storage`, a `rotation_days` and
    a `rotated`, in the active records. `due = rotated + rotation_days days`;
    the method is overdue when `due < today` (strict). The status of the
    finding is WARNING. The methods without the rotation data are not
    reported.
    """
    findings: List[Finding] = []
    today_date = today()

    for record_id in sorted(scope.active):
        record = scope.active[record_id]
        for section in SECTION_ORDER:
            for index, method in enumerate(methods_of(record, section)):
                if not isinstance(method.get("storage"), str):
                    continue
                rotation_days = method.get("rotation_days")
                if isinstance(rotation_days, bool) or not isinstance(
                        rotation_days, int) or rotation_days <= 0:
                    continue
                rotated = _parse_rotation_date(method.get("rotated"))
                if rotated is None:
                    continue
                due = rotated + datetime.timedelta(days=rotation_days)
                if not due < today_date:
                    # The due day itself is not overdue (the comparison is
                    # strict).
                    continue
                days_overdue = (today_date - due).days
                findings.append(Finding(
                    "A06", STATUS_WARNING,
                    f"{record_id}: {section}[{index}] "
                    f"{method.get('type') or ''} rotated "
                    f"{rotated.isoformat()}, rotation_days "
                    f"{rotation_days}, due {due.isoformat()}, "
                    f"{days_overdue} days overdue"))

    return findings


# =============================================================================
# A07: the cycles of the `via` graph
# =============================================================================

def _active_edges(scope: AuditScope) -> List[Tuple[str, str, int, str, str]]:
    """
    The edges of the `via` graph over the active readable records (SPEC 4.5).
    The edges with an archived or unreadable end are ignored: they do not
    have both ends in the node set.
    """
    return build_edges(scope.active)


def check_a07(scope: AuditScope) -> List[Finding]:
    """
    A07 (SPEC 4.8): the cycles of the `via` graph over the active readable
    records (`cycle_groups`, 4.5). Each group is one finding: ALERT when any
    member is `critical`, otherwise WARNING.
    """
    nodes = sorted(scope.active)
    edges = _active_edges(scope)
    groups = cycle_groups(edges, nodes)

    findings: List[Finding] = []
    for group in groups:
        members = set(group)
        criticalities = [criticality_of(scope.active[member])
                         for member in group]
        status = (STATUS_ALERT
                  if "critical" in criticalities
                  else STATUS_WARNING)
        # The edges inside the group (child, parent, method type, section).
        inside = []
        for child_id, section, index, method_type, parent_id in edges:
            if child_id in members and parent_id in members:
                inside.append(f"{child_id} -> {parent_id} "
                              f"({method_type} in {section}[{index}])")
        details = ", ".join(
            f"{member} ({criticality or 'unknown'})"
            for member, criticality in zip(group, criticalities)
        )
        text = (f"cycle of {len(group)} records: {details}")
        if inside:
            text += "; edges: " + ", ".join(inside)
        findings.append(Finding("A07", status, text))

    return findings


# =============================================================================
# A08: too many dependents
# =============================================================================

def check_a08(scope: AuditScope) -> List[Finding]:
    """
    A08 (SPEC 4.8): for every active record whose criticality has a limit
    in `A08_MAX_DEPENDENTS` (4.4), the number of the active records that
    depend on it directly or transitively (`dependents`, 4.5). A count
    **greater than** the limit gives a WARNING.
    """
    nodes = sorted(scope.active)
    edges = _active_edges(scope)
    all_dependents = dependents(edges, nodes)

    findings: List[Finding] = []
    for record_id in nodes:
        record = scope.active[record_id]
        criticality = criticality_of(record)
        if criticality is None:
            continue
        limit = settings.A08_MAX_DEPENDENTS.get(criticality)
        if limit is None:
            # No limit for this criticality.
            continue
        dependent_ids = all_dependents.get(record_id, [])
        count = len(dependent_ids)
        if count <= limit:
            continue
        breakdown = {"critical": 0, "useful": 0, "trivial": 0}
        for dependent_id in dependent_ids:
            dependent_criticality = criticality_of(scope.active[dependent_id])
            if dependent_criticality in breakdown:
                breakdown[dependent_criticality] += 1
        findings.append(Finding(
            "A08", STATUS_WARNING,
            f"{record_id} ({criticality}): {count} dependents "
            f"(limit {limit}): {breakdown['critical']} critical, "
            f"{breakdown['useful']} useful, {breakdown['trivial']} trivial"))

    return findings


# The checks of this step.
register_check("A01", "Critical record without recovery", check_a01)
register_check("A02", "Critical record without a main second factor",
               check_a02)
register_check("A03", "Criticality against storage", check_a03)
register_check("A04", "Criticality against the via parents", check_a04)
register_check("A05", "Password label shared between records", check_a05)
register_check("A06", "Overdue rotation", check_a06)
register_check("A07", "Dependency cycles", check_a07)
register_check("A08", "Too many dependents", check_a08)


# =============================================================================
# The output (SPEC 4.8)
# =============================================================================

def evaluate(scope: AuditScope) -> Dict[str, Dict[str, Any]]:
    """
    Run every registered check and return the result of each of them:
    the code, the name, the status and the findings.
    """
    results: Dict[str, Dict[str, Any]] = {}
    for code in sorted(CHECKS):
        check = CHECKS[code]
        findings = list(check.function(scope))
        results[code] = {
            "code": code,
            "name": check.name,
            "status": worst_status(findings),
            "findings": findings,
        }
    return results


def _sorted_codes(results: Dict[str, Dict[str, Any]],
                  codes: Sequence[str]) -> List[str]:
    """
    The order of the output: by status (OK, WARNING, ALERT), the ties by
    code (SPEC 4.8).
    """
    return sorted(codes, key=lambda code: (STATUS_RANK[results[code]["status"]],
                                           code))


def summary_line(results: Dict[str, Dict[str, Any]]) -> str:
    """The last line of the output: the number of the checks per status."""
    counts = {status: 0 for status in STATUS_ORDER}
    for result in results.values():
        counts[result["status"]] += 1
    return ("OK {ok}, WARNING {warning}, ALERT {alert}".format(
        ok=counts[STATUS_OK],
        warning=counts[STATUS_WARNING],
        alert=counts[STATUS_ALERT]))


def build_table_lines(results: Dict[str, Dict[str, Any]]) -> List[str]:
    """The table of the audit (the mode without --details)."""
    rows = []
    for code in _sorted_codes(results, sorted(results)):
        result = results[code]
        rows.append([code, result["name"], result["status"],
                     str(len(result["findings"]))])
    return format_table(["CODE", "CHECK", "STATUS", "FINDINGS"], rows)


def _sorted_findings(findings: Sequence[Finding]) -> List[Finding]:
    """
    The order of the findings inside a block: the WARNING findings first
    and the ALERT findings last. Inside the WARNING findings the
    suspicious block of A02 comes first (SPEC 4.8).
    """
    return sorted(findings, key=lambda finding: (STATUS_RANK.get(finding.status, 0),
                                                 finding.group))


def build_details_lines(results: Dict[str, Dict[str, Any]],
                         codes: Sequence[str]) -> List[str]:
    """The blocks of the details (the mode with --details)."""
    lines: List[str] = []
    for code in _sorted_codes(results, codes):
        result = results[code]
        lines.append(f"{code} {result['name']} {result['status']}")
        for finding in _sorted_findings(result["findings"]):
            lines.append(f"  {finding.text}")
    return lines


# =============================================================================
# The arguments of the command (SPEC 4.8)
# =============================================================================

def add_audit_arguments(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    """
    Add the arguments of the command `audit` to an argument parser:
    the codes of the details and the flag --strict.
    """
    parser.add_argument(
        "--details", nargs="+", metavar="CODE",
        help="Show the findings of the given checks (A01, A02, ... or all)",
    )
    parser.add_argument(
        "--strict", action="store_true",
        help="Treat the warnings as alerts (the exit code is 1)",
    )
    return parser


def create_audit_parser() -> argparse.ArgumentParser:
    """The parser of the command `audit` (used by the shell session)."""
    parser = argparse.ArgumentParser(prog="catalog audit", add_help=False)
    add_audit_arguments(parser)
    return parser


# =============================================================================
# The command
# =============================================================================

def audit_command(store, details: Optional[Sequence[str]] = None,
                  strict: bool = False, output=None, error=None) -> int:
    """
    The command `audit` (SPEC 4.8).

    The command is read-only: it never writes and never calls commit().
    Returns the exit code: 0 success, 1 when a check is an ALERT (or, with
    --strict, when a check is a WARNING), 2 invalid parameters.
    """
    writer = output or print
    error_writer = error or (lambda message: print(message, file=sys.stderr))

    requested: Optional[List[str]] = None
    if details:
        requested = []
        for code in details:
            code = str(code).strip()
            if code.lower() == ALL_CODES:
                # `all` means every code; the other codes are checked too.
                requested = sorted(CHECKS)
                continue
            if code not in CHECKS:
                error_writer(
                    f"Unknown check code: {code}. The checks are: "
                    + ", ".join(sorted(CHECKS)) + ".")
                return 2
            if code not in requested:
                requested.append(code)

    scope = load_scope(store)
    results = evaluate(scope)

    lines: List[str] = [
        ARCHIVED_NOTE.format(count=scope.archived),
        UNREADABLE_NOTE.format(count=scope.unreadable),
    ]
    if requested is None:
        lines.extend(build_table_lines(results))
    else:
        lines.extend(build_details_lines(results, requested))
    lines.append(summary_line(results))

    for line in lines:
        writer(line)

    statuses = [result["status"] for result in results.values()]
    if STATUS_ALERT in statuses:
        return 1
    if strict and STATUS_WARNING in statuses:
        return 1
    return 0


def audit_session_handler(session, args) -> int:
    """
    The handler of the command `audit` in the shell session (SPEC 4.12).
    """
    return audit_command(
        session.store,
        details=getattr(args, "details", None),
        strict=bool(getattr(args, "strict", False)),
        output=session.output,
        error=session.error,
    )


__all__ = [
    "STATUS_OK",
    "STATUS_WARNING",
    "STATUS_ALERT",
    "STATUS_ORDER",
    "STATUS_RANK",
    "ARCHIVED_NOTE",
    "UNREADABLE_NOTE",
    "ALL_CODES",
    "Finding",
    "Check",
    "CHECKS",
    "register_check",
    "unregister_check",
    "worst_status",
    "AuditScope",
    "load_scope",
    "methods_of",
    "criticality_of",
    "check_a01",
    "check_a02",
    "check_a03",
    "check_a04",
    "check_a05",
    "check_a06",
    "check_a07",
    "check_a08",
    "today",
    "evaluate",
    "summary_line",
    "build_table_lines",
    "build_details_lines",
    "add_audit_arguments",
    "create_audit_parser",
    "audit_command",
    "audit_session_handler",
]
