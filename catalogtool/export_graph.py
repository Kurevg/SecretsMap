# SPDX-License-Identifier: GPL-3.0-only
"""
The commands `export-graph` and `export-graph --clean` (SPEC 4.10, 4.11).

The module has two layers:

- `build_graph_files` is a pure function: it takes the records (and the
  names of the unreadable record files) and returns the text of every
  file of the export. It touches no file of the disk and no record but
  the ones it is given.
- `export_graph_command` writes those files into
  `DST_DIR/<EXPORT_DIR_NAME>` (the name is in settings.py, 4.4), and
  `clean_export_command` removes that folder again.

The exported files hold the IDs, the tag of the criticality and the
links of the graph. They hold no title, no note, no label, no storage
and no secret (4.13). The catalog files are read through the store only
and the export writes below DST_DIR only (4.3). The clean command opens
no catalog and asks for no passphrase (4.11).
"""
import os
import sys
import uuid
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

# --- the clean command (SPEC 4.11) ------------------------------------------

# The prompt of the confirmation of the clean command
PROMPT_DELETE = "Delete? [y/N] "

# The warning of 4.11, step 2: the overwriting is best-effort
WARNING_CLEAN = (
    "Warning: the overwriting of the files is best-effort: it is not "
    "guaranteed on SSD and flash storage and on journaling or "
    "copy-on-write file systems. The traces in the cache of Obsidian and "
    "in the synchronization tools are not touched."
)

# The message of the refusal of a folder that is not an export folder
MESSAGE_NOT_EXPORT_FOLDER = (
    "This is not an export folder (the marker file "
    f"'{EXPORT_MARKER_NAME}' is missing). Delete it manually."
)

# The message of the refusal of a symbolic link
MESSAGE_SYMBOLIC_LINK = (
    "The path is a symbolic link: refusing to delete it. Delete it "
    "manually."
)

# The message of the cancelled clean
MESSAGE_CANCELLED_CLEAN = "Nothing was deleted."

# The size of the chunks of the random data (4.11, step 4)
SHRED_CHUNK_SIZE = 64 * 1024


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


# =============================================================================
# The removal of the export folder (SPEC 4.11)
# =============================================================================

def _random_name() -> str:
    """A random name for a file or a folder (the same folder)."""
    return uuid.uuid4().hex


def shred_file(path: Path) -> List[Tuple[str, str]]:
    """
    Overwrite, rename and delete one regular file (SPEC 4.11, step 4).

    The whole length of the file is overwritten with random bytes
    (`os.urandom`, in chunks), the file is flushed and `fsync`ed (when
    the file system does not support it, the step is skipped), then it is
    renamed to a random name in the same folder and deleted.

    The errors are not caught here: the caller collects them (an error on
    one file does not stop the rest).
    """
    size = os.path.getsize(path)
    with open(path, "r+b") as handle:
        remaining = size
        while remaining > 0:
            chunk = os.urandom(min(SHRED_CHUNK_SIZE, remaining))
            handle.write(chunk)
            remaining -= len(chunk)
        handle.flush()
        try:
            os.fsync(handle.fileno())
        except (OSError, ValueError, AttributeError):
            # The file system does not support fsync: the step is skipped
            pass
    renamed = path.parent / _random_name()
    os.rename(path, renamed)
    os.remove(renamed)
    return []


def _remove_link(path: Path) -> None:
    """
    Delete a symbolic link without following it (SPEC 4.11, step 4).

    On some systems a link to a folder cannot be removed with
    `os.remove`; then `os.rmdir` is tried.
    """
    try:
        os.remove(path)
    except OSError:
        os.rmdir(path)


def _shred_contents(folder: Path, failures: List[Tuple[str, str]]) -> None:
    """
    Wipe the content of one folder: the files are shredded, the symbolic
    links are deleted and the subfolders are wiped bottom-up.

    The errors are collected in `failures` and do not stop the rest.
    """
    try:
        with os.scandir(folder) as scanner:
            entries = sorted(scanner, key=lambda entry: entry.name)
    except OSError as error:
        failures.append((str(folder), str(error)))
        return

    subfolders: List[Path] = []
    for entry in entries:
        path = Path(entry.path)
        try:
            if entry.is_symlink():
                # A symbolic link is deleted without being followed.
                _remove_link(path)
            elif entry.is_dir(follow_symlinks=False):
                subfolders.append(path)
            else:
                shred_file(path)
        except Exception as error:  # noqa: BLE001 - one file does not stop the rest
            failures.append((str(path), str(error)))

    # The folders are removed bottom-up: the deepest ones go first.
    for subfolder in subfolders:
        _shred_contents(subfolder, failures)
        if not _folder_is_empty(subfolder):
            # A file of the folder could not be processed: the folder
            # stays, so that the file can be seen and removed by hand.
            failures.append((str(subfolder),
                             "the folder still holds files that could not "
                             "be processed"))
            continue
        renamed = subfolder.parent / _random_name()
        try:
            os.rename(subfolder, renamed)
        except Exception as error:  # noqa: BLE001
            failures.append((str(subfolder), str(error)))
            continue
        try:
            os.rmdir(renamed)
        except Exception as error:  # noqa: BLE001
            failures.append((str(renamed), str(error)))


def _folder_is_empty(folder: Path) -> bool:
    """True when the folder holds no entry at all."""
    try:
        return not os.listdir(folder)
    except OSError:
        return False


def shred_folder(folder: Path) -> List[Tuple[str, str]]:
    """
    Wipe and remove a folder tree (SPEC 4.11, step 4).

    Every regular file is overwritten, renamed and deleted, the symbolic
    links are deleted without being followed, the folders are renamed to
    random names and removed bottom-up and the target folder goes last.

    An error on one file does not stop the rest: the errors are collected
    and returned as a list of (path, message) pairs.
    """
    failures: List[Tuple[str, str]] = []
    _shred_contents(folder, failures)

    # The target folder goes last.
    if not _folder_is_empty(folder):
        # A file of the folder could not be processed: the folder stays.
        failures.append((str(folder),
                         "the folder still holds files that could not be "
                         "processed"))
        return failures
    renamed = folder.parent / _random_name()
    try:
        os.rename(folder, renamed)
    except Exception as error:  # noqa: BLE001
        failures.append((str(folder), str(error)))
        return failures
    try:
        os.rmdir(renamed)
    except Exception as error:  # noqa: BLE001
        failures.append((str(renamed), str(error)))
    return failures


def count_export_files(folder: Path) -> Tuple[int, int]:
    """
    Count the files of the export folder (SPEC 4.11, step 2).

    Returns the number of the `.md` files and the number of the other
    files. The marker file is not counted.
    """
    md_files = 0
    other_files = 0
    stack: List[Path] = [folder]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as scanner:
                entries = list(scanner)
        except OSError:
            continue
        for entry in entries:
            try:
                is_folder = entry.is_dir(follow_symlinks=False)
            except OSError:
                is_folder = False
            if is_folder:
                stack.append(Path(entry.path))
                continue
            if entry.name == EXPORT_MARKER_NAME:
                # The marker file is not counted.
                continue
            if entry.name.endswith(".md"):
                md_files += 1
            else:
                other_files += 1
    return md_files, other_files


def check_clean_target(dst_dir: Path) -> Optional[str]:
    """
    The cheap checks of 4.11, step 1.

    The folder `DST_DIR/<EXPORT_DIR_NAME>` must exist, must not be a
    symbolic link and must hold the marker file. Nothing else of
    `DST_DIR` is looked at.

    Returns the message of the refusal, or None when everything is fine.
    """
    target = dst_dir / EXPORT_DIR_NAME
    if target.is_symlink():
        return MESSAGE_SYMBOLIC_LINK
    if not target.exists():
        return f"The export folder does not exist: {target}"
    if not target.is_dir():
        return f"The export path is not a directory: {target}"
    if not (target / EXPORT_MARKER_NAME).is_file():
        return MESSAGE_NOT_EXPORT_FOLDER
    return None


def confirm_delete(input_func=None, writer=None) -> bool:
    """
    Ask the question "Delete? [y/N]" (SPEC 4.11, step 3).

    Only "y" and "yes" mean yes; everything else (an empty answer
    included) means no. Without a terminal the answer is no. The prompt
    is printed, so that the question is in the output of the command.
    """
    if input_func is None:
        if not _terminal_available():
            print("No terminal available for the confirmation.", file=sys.stderr)
            return False
        input_func = input
    if writer is not None:
        writer(PROMPT_DELETE)
    try:
        response = input_func(PROMPT_DELETE)
    except (EOFError, KeyboardInterrupt):
        print("No terminal available for the confirmation.", file=sys.stderr)
        return False
    if response is None:
        return False
    return response.strip().lower() in ("y", "yes")


def clean_export_command(
    dst_dir,
    no_input: bool = False,
    yes: bool = False,
    input_func=None,
    output=None,
    error=None,
) -> int:
    """
    The command `export-graph --clean DST_DIR` (SPEC 4.11).

    It removes the folder `DST_DIR/<EXPORT_DIR_NAME>` and nothing else.
    It opens no catalog and asks for no passphrase.

    The order is the one of 4.11: the cheap checks, the summary, the
    warning of the best-effort overwriting, the question "Delete? [y/N]"
    (under `--no-input` the flag `--yes` is required), then the removal
    of the folder.

    Returns the exit code: 0 when the folder is gone, 1 when it stays
    (a refusal, a cancellation or a file that could not be processed).
    """
    dst_dir = Path(dst_dir)
    writer = output or print
    error_writer = error or (lambda message: print(message, file=sys.stderr))

    # 1. The cheap checks.
    problem = check_clean_target(dst_dir)
    if problem is not None:
        error_writer(problem)
        return 1

    target = dst_dir / EXPORT_DIR_NAME

    # 2. The summary and the warning of the best-effort overwriting.
    md_files, other_files = count_export_files(target)
    writer(f"{md_files} md files, {other_files} other files")
    writer(WARNING_CLEAN)

    # 3. The question.
    if no_input:
        if not yes:
            error_writer("The flag --yes is required with --no-input.")
            return 1
        confirmed = True
    elif yes:
        # The flag --yes confirms the deletion without the question.
        confirmed = True
    else:
        confirmed = confirm_delete(input_func, writer)
    if not confirmed:
        error_writer(MESSAGE_CANCELLED_CLEAN)
        return 1

    # 4. The removal of the folder.
    failures = shred_folder(target)
    if failures:
        error_writer("The following files could not be processed:")
        for path, message in failures:
            error_writer(f"  {path}: {message}")
        error_writer(f"The folder was not removed completely: {target}")
        return 1

    writer(f"The export folder was removed: {target}")
    return 0


def export_graph_session_handler(session, args) -> int:
    """
    The handler of the command `export-graph` in the shell session
    (SPEC 4.12).

    The cheap checks come first. In the encrypted mode the repeated
    passphrase replaces the confirmation word (no word is asked); in the
    plain-folder mode there is no passphrase question and the word
    `export` is asked. The warning is printed in both cases.

    The form `--clean` opens no catalog and asks for no passphrase (the
    repeated passphrase is not asked either, 4.11).
    """
    dst_dir = Path(getattr(args, "dst_dir", ""))

    if getattr(args, "clean", False):
        return clean_export_command(
            dst_dir,
            no_input=getattr(args, "no_input", False),
            yes=getattr(args, "yes", False),
            input_func=lambda prompt: session.ask_line(""),
            output=session.output,
            error=session.error,
        )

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

    The option `--clean` (4.11) removes the export folder instead of
    writing it, and the option `--yes` confirms the removal under
    `--no-input`.
    """
    parser.add_argument("dst_dir", metavar="DST_DIR",
                        help="The existing folder to write the export into")
    parser.add_argument("--clean", action="store_true",
                        help="Remove the export folder instead of writing it")
    parser.add_argument("--yes", action="store_true",
                        help="Confirm the removal of the export folder "
                             "(required with --no-input)")


__all__ = [
    "WORD_EXPORT",
    "PROMPT_EXPORT",
    "WARNING_EXPORT",
    "MESSAGE_CANCELLED",
    "PROMPT_DELETE",
    "WARNING_CLEAN",
    "MESSAGE_NOT_EXPORT_FOLDER",
    "MESSAGE_SYMBOLIC_LINK",
    "MESSAGE_CANCELLED_CLEAN",
    "build_graph_files",
    "load_graph_records",
    "confirm_export",
    "check_export_target",
    "shred_file",
    "shred_folder",
    "count_export_files",
    "check_clean_target",
    "confirm_delete",
    "clean_export_command",
    "export_graph_command",
    "export_graph_session_handler",
    "add_export_arguments",
]
