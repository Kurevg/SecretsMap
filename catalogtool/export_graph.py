# SPDX-License-Identifier: GPL-3.0-only
"""
The command `export-graph` (SPEC 4.10).

The module has two layers:

- `build_graph_files` is a pure function: it takes the records (and the
  names of the unreadable record files) and returns the text of every
  file of the export. It touches no file of the disk and no record but
  the ones it is given.
- `export_graph_command` writes those files into
  `DST_DIR/<EXPORT_DIR_NAME>` (the name is in settings.py, 4.4).

The exported files hold the IDs, the tag of the criticality and the
links of the graph. They hold no title, no note, no label, no storage
and no secret (4.13). The catalog files are read through the store only
and the export writes below DST_DIR only (4.3).
"""
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from .graph import build_edges
from .records import load_yaml
from .settings import EXPORT_DIR_NAME, EXPORT_MARKER_NAME
from .store import (
    StoreError,
    extract_id_from_filename,
    list_record_files,
    open_store,
)


# The word of the confirmation (lower case, 4.10)
WORD_EXPORT = "export"

# The prompt of the confirmation word
PROMPT_EXPORT = "Type 'export' to confirm: "

# The warning of 4.10, step 3: the files are plaintext, they are a map
# of all the accounts, a synchronized folder is a risk and the deletion
# does not erase the data on SSD and flash storage.
WARNING_EXPORT = (
    "Warning: the exported files are written in plaintext and they are a "
    "map of all your accounts. Do not put them into a synchronized folder "
    "unless that is what you want. Deleting them does not erase the data "
    "on SSD and flash storage."
)

# The message of the cancelled export
MESSAGE_CANCELLED = "The export was cancelled: nothing was written."

# The criticalities that have a tag of their own (4.10)
TAGGED_CRITICALITIES = ("critical", "useful", "trivial")


# =============================================================================
# The pure layer: the text of the files (SPEC 4.10)
# =============================================================================

def build_graph_files(
    records: Dict[str, Dict[str, Any]],
    unreadable_files: Iterable[str] = (),
    archived_ids: Optional[Iterable[str]] = None,
) -> Dict[str, str]:
    """
    Build the text of every file of the export (SPEC 4.10).

    The function is pure: it reads no file and writes no file.

    `records` are the readable records, keyed by the ID of the record (the
    key is the name of the node). `unreadable_files` are the names of the
    record files that could not be read (E01): the name of such a file
    gives the ID of the node, and the node is written with the tag
    `#unreadable`.

    `archived_ids` are the IDs of the archived records. When it is None
    the records whose `status` field says `archived` are used.

    The result maps the name of a file (`<id>.md`) to its text:
    - the first line holds the tags: `#critical`, `#useful` or `#trivial`
      by the criticality, `#archived` for an archived record, and
      `#unreadable` alone for an unreadable one;
    - a parent holds an empty line and one line `- [[child-id]]` for
      every record that references it via `via` (in either section), each
      child once, sorted by ID;
    - nothing else is written: no title, no note, no label, no storage.

    A `via` that points to a missing record is ignored (there is no file
    to write the link into). When several files give one ID (E05) only
    one node is written: the readable record wins over the unreadable
    file.
    """
    nodes: Dict[str, Dict[str, Any]] = {}
    for record_id, record in records.items():
        if isinstance(record, dict):
            nodes[record_id] = record

    # The nodes of the unreadable records (the file name gives the ID).
    unreadable_nodes: List[str] = []
    for filename in unreadable_files:
        file_id = extract_id_from_filename(filename)
        if file_id is None:
            # The name of the file gives no valid ID: no node is written.
            continue
        if file_id in nodes:
            # The readable record of the same ID wins (the duplicate-ID
            # rule of 4.10).
            continue
        if file_id not in unreadable_nodes:
            unreadable_nodes.append(file_id)

    if archived_ids is None:
        archived = {record_id for record_id, record in nodes.items()
                    if record.get("status") == "archived"}
    else:
        archived = set(archived_ids)

    # The children of every node: the `via` is stored in the child, the
    # link is written in the parent (4.10).
    node_ids: Set[str] = set(nodes) | set(unreadable_nodes)
    children: Dict[str, Set[str]] = {}
    for child_id, _section, _index, _method_type, parent_id in build_edges(nodes):
        if parent_id not in node_ids:
            # A `via` that points to a missing record is ignored.
            continue
        children.setdefault(parent_id, set()).add(child_id)

    files: Dict[str, str] = {}
    for node_id in sorted(node_ids):
        if node_id in nodes:
            record = nodes[node_id]
            tags: List[str] = []
            criticality = record.get("criticality")
            if criticality in TAGGED_CRITICALITIES:
                tags.append("#" + criticality)
            if node_id in archived:
                tags.append("#archived")
            tag_line = " ".join(tags)
        else:
            # The record is unreadable: the tag is alone.
            tag_line = "#unreadable"

        lines = [tag_line]
        kids = sorted(children.get(node_id, ()))
        if kids:
            lines.append("")
            lines.extend(f"- [[{child}]]" for child in kids)
        files[f"{node_id}.md"] = "\n".join(lines) + "\n"

    return files


# =============================================================================
# Reading the catalog
# =============================================================================

def load_graph_records(store) -> Tuple[Dict[str, Dict[str, Any]],
                                      List[str],
                                      List[str]]:
    """
    Read the records of the store for the export.

    Returns the readable records (keyed by the ID of the record), the
    sorted names of the record files that could not be read or parsed
    (E01) and the sorted IDs of the archived records. A record file that
    cannot be read is an unreadable record: its node is still written
    (4.10), with the tag `#unreadable`.

    When two files give one ID (E05) only one record is kept: the active
    file wins over the archived one.
    """
    by_id: Dict[str, Tuple[str, Dict[str, Any]]] = {}
    unreadable_files: List[str] = []

    for filename, status in list_record_files(store):
        file_id = extract_id_from_filename(filename)
        if file_id is None:
            # Not a record file: it is neither a record nor an unreadable
            # record.
            continue
        try:
            record = load_yaml(store.read(filename))
        except Exception:
            unreadable_files.append(filename)
            continue
        if not isinstance(record, dict):
            unreadable_files.append(filename)
            continue
        record_id = record.get("id")
        if not isinstance(record_id, str) or not record_id:
            record_id = file_id
        if record_id in by_id and by_id[record_id][0] == "active":
            # The active file is already loaded.
            continue
        by_id[record_id] = (status, record)

    records: Dict[str, Dict[str, Any]] = {}
    archived_ids: List[str] = []
    for record_id in sorted(by_id):
        status, record = by_id[record_id]
        records[record_id] = record
        if status == "archived" or record.get("status") == "archived":
            archived_ids.append(record_id)

    return records, sorted(unreadable_files), sorted(archived_ids)


# =============================================================================
# The command
# =============================================================================

def _terminal_available() -> bool:
    """True when the standard input is a terminal."""
    try:
        return bool(sys.stdin) and sys.stdin.isatty()
    except (AttributeError, ValueError):
        return False


def confirm_export(input_func=None) -> bool:
    """
    Ask the user to type the word `export` (SPEC 4.10, step 4).

    The word is always asked: `--no-input` does not bypass it. Without a
    terminal the confirmation is refused. The word is compared after the
    spaces around it are removed; anything else aborts the export.
    """
    if input_func is None:
        if not _terminal_available():
            print("No terminal available for the confirmation.", file=sys.stderr)
            return False
        input_func = input
    try:
        response = input_func(PROMPT_EXPORT)
    except (EOFError, KeyboardInterrupt):
        print("No terminal available for the confirmation.", file=sys.stderr)
        return False
    if response is None:
        return False
    return response.strip() == WORD_EXPORT


def check_export_target(dst_dir: Path) -> Optional[str]:
    """
    The cheap checks of 4.10, step 1.

    `DST_DIR` must exist and be a directory, and the target folder
    `DST_DIR/<EXPORT_DIR_NAME>` must not exist yet. The checks come
    before the passphrase is asked.

    Returns the message of the refusal, or None when everything is fine.
    """
    if not dst_dir.exists():
        return f"The destination directory does not exist: {dst_dir}"
    if not dst_dir.is_dir():
        return f"The destination path is not a directory: {dst_dir}"
    target = dst_dir / EXPORT_DIR_NAME
    if target.exists():
        return (f"The folder already exists: {target}. Use "
                f"'export-graph --clean' to remove it before exporting again.")
    return None


def export_graph_command(
    dst_dir: Path,
    catalog_path=None,
    store=None,
    passphrase_source=None,
    cipher=None,
    input_func=None,
    no_input: bool = False,
    confirm=None,
    output=None,
    error=None,
) -> int:
    """
    The command `export-graph DST_DIR` (SPEC 4.10).

    The order is the one of 4.10: the cheap checks come first (before
    the passphrase is asked), then the passphrase of the encrypted mode,
    then the warning, then the confirmation word `export` (which
    `--no-input` does not bypass), then the folder, the marker file and
    the files of the graph. The count of the files and the path are
    printed at the end.

    `store` is an open store (the shell session passes the open
    catalog). When it is None the store is opened from `catalog_path`: in
    the encrypted mode the passphrase is asked then (3.5), in the
    plain-folder mode no passphrase is asked.

    `confirm` is the confirmation of the command: when it is given it is
    called instead of asking the word `export` (the shell session passes
    the repeated passphrase there, 4.12).

    Returns the exit code: 0 success, 1 refusal or error.
    """
    dst_dir = Path(dst_dir)
    writer = output or print
    error_writer = error or (lambda message: print(message, file=sys.stderr))

    # 1. The cheap checks come before the passphrase.
    problem = check_export_target(dst_dir)
    if problem is not None:
        error_writer(problem)
        return 1

    # 2. The catalog. In the encrypted mode the passphrase is asked here.
    opened = None
    if store is None:
        if catalog_path is None:
            error_writer("There is no catalog to export.")
            return 1
        try:
            store = open_store(Path(catalog_path), cipher=cipher,
                               passphrase_source=passphrase_source)
        except StoreError as exception:
            error_writer(str(exception))
            return 1
        opened = store

    try:
        # 3. The warning.
        writer(WARNING_EXPORT)

        # 4. The confirmation: the word `export` (always interactive).
        if confirm is not None:
            confirmed = confirm()
        else:
            confirmed = confirm_export(input_func)
        if not confirmed:
            error_writer(MESSAGE_CANCELLED)
            return 1

        # 5. The folder, the marker file and the files of the graph.
        target = dst_dir / EXPORT_DIR_NAME
        try:
            target.mkdir(parents=False, exist_ok=False)
        except OSError as exception:
            error_writer(f"Failed to create the folder {target}: {exception}")
            return 1
        try:
            with open(target / EXPORT_MARKER_NAME, "w", encoding="utf-8",
                      newline="\n"):
                pass
        except OSError as exception:
            error_writer(f"Failed to create the marker file in {target}: "
                         f"{exception}")
            return 1

        records, unreadable_files, archived_ids = load_graph_records(store)
        files = build_graph_files(records, unreadable_files, archived_ids)
        for name in sorted(files):
            try:
                with open(target / name, "w", encoding="utf-8",
                          newline="\n") as handle:
                    handle.write(files[name])
            except OSError as exception:
                error_writer(f"Failed to write the file {name}: {exception}")
                return 1

        # 6. The count of the files and the path.
        writer(f"Exported {len(files)} files to: {target}")
        return 0
    finally:
        if opened is not None:
            opened.close()


def export_graph_session_handler(session, args) -> int:
    """
    The handler of the command `export-graph` in the shell session
    (SPEC 4.12).

    The cheap checks come first. In the encrypted mode the repeated
    passphrase replaces the confirmation word (no word is asked); in the
    plain-folder mode there is no passphrase question and the word
    `export` is asked. The warning is printed in both cases.
    """
    dst_dir = Path(getattr(args, "dst_dir", ""))

    problem = check_export_target(dst_dir)
    if problem is not None:
        session.error(problem)
        return 1

    if session.is_encrypted:
        # The repeated passphrase replaces the word (4.12).
        confirm = session.confirm_passphrase
    else:
        # The plain-folder mode: the word is asked, no passphrase is.
        confirm = lambda: confirm_export(session.ask_line)

    return export_graph_command(
        dst_dir,
        store=session.store,
        confirm=confirm,
        output=session.output,
        error=session.error,
    )


def add_export_arguments(parser) -> None:
    """
    Add the arguments of the command `export-graph` to the parser
    (SPEC 4.10): `export-graph DST_DIR`. There is no default path.
    """
    parser.add_argument("dst_dir", metavar="DST_DIR",
                        help="The existing folder to write the export into")


__all__ = [
    "WORD_EXPORT",
    "PROMPT_EXPORT",
    "WARNING_EXPORT",
    "MESSAGE_CANCELLED",
    "build_graph_files",
    "load_graph_records",
    "confirm_export",
    "check_export_target",
    "export_graph_command",
    "export_graph_session_handler",
    "add_export_arguments",
]
