# SPDX-License-Identifier: GPL-3.0-only
"""
The shell session and the inactivity timer (SPEC 3.10, amended by 4.12).

The session opens the catalog once (one passphrase) and then reads the
commands in the command-line syntax of 2.7 (without --catalog), executing
them in the same process.

The commands accepted by the session are data: they live in the registry
of the commands (COMMAND_REGISTRY), so that a later command is registered
with one line (SPEC 4.12).
"""
import argparse
import io
import shlex
import sys
import threading
import time
from contextlib import redirect_stderr
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .encrypted_store import EncryptedStore
from .ops import (
    change_passphrase,
    decrypt_catalog_in_session,
)
from .passphrase import (
    PROMPT_REENTRY,
    confirm_passphrase,
    get_existing_passphrase,
    get_new_passphrase,
)
from ..cli import create_parser
from ..commands import (
    archive_command,
    children_command,
    delete_command,
    edit_command,
    find_command,
    new_command,
    show_command,
    validate_command,
)
from .. import settings
from ..settings import SESSION_TIMEOUT_SECONDS
from ..store import FolderStore, StoreError
from ..analytics import report_session_handler
from ..audit import audit_session_handler
from ..export_graph import export_graph_session_handler


# The plain-folder warning line (SPEC 3.4)
PLAINTEXT_WARNING = ("Warning: the catalog is stored in plaintext. "
                     "Use this mode with test data only.")


# --- the registry of the commands of the session -----------------------------
#
# The commands accepted by the shell are data, not a list in the code
# (SPEC 4.12). A handler takes the session and the parsed arguments and
# returns the exit code. A later step registers a new command with one
# line:
#
#     register_command("report", report_handler)

CommandHandler = Callable[["ShellSession", Any], int]

COMMAND_REGISTRY: Dict[str, CommandHandler] = {}

# The commands of the registry that are refused in the plain-folder mode
# (SPEC 4.12: decrypt-catalog refuses, the catalog is not encrypted)
PLAIN_FOLDER_REFUSED: Dict[str, str] = {
    "decrypt-catalog": (
        "The command 'decrypt-catalog' is not available in a shell session "
        "of the plain-folder mode: the catalog is not encrypted."
    ),
}


def register_command(name: str, handler: CommandHandler) -> None:
    """Register a command of the shell session (the whole session)."""
    COMMAND_REGISTRY[name] = handler


def _handle_validate(session: "ShellSession", args) -> int:
    """validate"""
    return validate_command(session.store, strict=args.strict)


def _handle_find(session: "ShellSession", args) -> int:
    """find"""
    return find_command(
        session.store,
        status=args.status,
        criticality=args.criticality,
        method_type=args.method,
        label=args.label,
        via=args.via,
        storage=args.storage,
        kind=args.kind,
        service=args.service,
        text=args.text,
    )


def _handle_children(session: "ShellSession", args) -> int:
    """children"""
    return children_command(session.store, args.id)


def _handle_new(session: "ShellSession", args) -> int:
    """new"""
    return new_command(
        session.store,
        service=args.service,
        title=args.title,
        criticality=args.criticality,
        kind=args.kind,
        method=args.method,
        recovery=args.recovery,
        no_input=bool(getattr(args, "no_input", False)),
    )


def _handle_show(session: "ShellSession", args) -> int:
    """show"""
    return show_command(session.store, args.id)


def _handle_edit(session: "ShellSession", args) -> int:
    """edit"""
    return edit_command(
        session.store,
        args.id,
        title=args.title,
        service=args.service,
        kind=args.kind,
        criticality=args.criticality,
        notes=args.notes,
        add_method=args.add_method,
        add_recovery=args.add_recovery,
        replace_method=args.replace_method,
        replace_recovery=args.replace_recovery,
        remove_method=args.remove_method,
        remove_recovery=args.remove_recovery,
        no_input=bool(getattr(args, "no_input", False)),
    )


def _handle_archive(session: "ShellSession", args) -> int:
    """archive"""
    return archive_command(
        session.store,
        args.id,
        reason=args.reason,
        neutralized=args.neutralized,
        no_input=bool(getattr(args, "no_input", False)),
    )


def _handle_delete(session: "ShellSession", args) -> int:
    """delete"""
    return delete_command(
        session.store,
        args.id,
        confirm_id=args.confirm,
        no_input=bool(getattr(args, "no_input", False)),
    )


def _handle_change_passphrase(session: "ShellSession", args) -> int:
    """change-passphrase"""
    return session.change_passphrase()


def _handle_decrypt_catalog(session: "ShellSession", args) -> int:
    """
    The shell form of decrypt-catalog (SPEC 4.12): decrypt-catalog DST_DIR.

    The source is the open catalog. The repeated passphrase is asked (no
    confirmation word), the plaintext warning is printed and the record
    files are written into DST_DIR/<DECRYPT_DIR_NAME>.
    """
    if not session.is_encrypted:
        session.error(
            "decrypt-catalog is not available in the plain-folder mode: "
            "the catalog is not encrypted.")
        return 1
    return decrypt_catalog_in_session(
        session.store,
        Path(args.dst_dir),
        confirm=session.confirm_passphrase,
    )


# The commands of 2.7 plus change-passphrase and the shell form of
# decrypt-catalog (SPEC 4.12)
register_command("validate", _handle_validate)
register_command("find", _handle_find)
register_command("children", _handle_children)
register_command("new", _handle_new)
register_command("show", _handle_show)
register_command("edit", _handle_edit)
register_command("archive", _handle_archive)
register_command("delete", _handle_delete)
register_command("change-passphrase", _handle_change_passphrase)
register_command("decrypt-catalog", _handle_decrypt_catalog)
register_command("report", report_session_handler)
register_command("audit", audit_session_handler)
register_command("export-graph", export_graph_session_handler)


class SessionTimer:
    """
    The timer of the session, built on threading.Timer (standard library,
    the same on Windows, Linux and Termux).

    The clock is injectable for the tests.
    """

    def __init__(
        self,
        timeout: float,
        callback: Callable[[], None],
        clock: Callable[[], float] = time.monotonic,
    ):
        self._timeout = timeout
        self._callback = callback
        self._clock = clock
        self._timer: Optional[threading.Timer] = None
        self._deadline: Optional[float] = None
        self._cancelled = False

    def start(self) -> None:
        """Start the timer."""
        self._cancelled = False
        self._deadline = self._clock() + self._timeout
        self._timer = threading.Timer(self._timeout, self._fire)
        self._timer.daemon = True
        self._timer.start()

    def _fire(self) -> None:
        """The timeout expired."""
        if not self._cancelled:
            self._callback()

    def cancel(self) -> None:
        """Stop the timer (it is held while a command runs)."""
        self._cancelled = True
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def reset(self) -> None:
        """Restart the timer (after a command has run)."""
        self.cancel()
        self.start()

    def remaining(self) -> float:
        """The remaining time in seconds (negative when expired)."""
        if self._deadline is None:
            return self._timeout
        return self._deadline - self._clock()


def default_timer_factory(timeout: float, callback: Callable[[], None]) -> SessionTimer:
    """Create the default session timer."""
    return SessionTimer(timeout, callback)


def split_command_line(line: str) -> List[str]:
    """
    Split a command line of the session into its arguments.

    The quotes of the arguments are removed, but the backslashes of the
    paths are kept: on Windows the posix mode of shlex would eat them
    (C:\\Users\\... would become C:Users...).
    """
    try:
        tokens = shlex.split(line, posix=False)
    except ValueError as error:
        raise ValueError(str(error)) from error
    result = []
    for token in tokens:
        if len(token) >= 2 and token[0] == token[-1] and token[0] in ("'", '"'):
            token = token[1:-1]
        result.append(token)
    return result


def create_shell_decrypt_parser() -> argparse.ArgumentParser:
    """
    The parser of the shell form of decrypt-catalog (SPEC 4.12):
    decrypt-catalog DST_DIR (no SRC_FILE: the source is the open catalog).
    """
    parser = argparse.ArgumentParser(prog="catalog", add_help=False)
    parser.add_argument("command", help="decrypt-catalog")
    parser.add_argument("dst_dir", metavar="DST_DIR",
                        help="The existing folder to write the records into")
    return parser


def create_generic_parser() -> argparse.ArgumentParser:
    """
    The parser of a command that was registered later and is not in the
    shared parser: the arguments are passed to the handler as they were
    typed.
    """
    parser = argparse.ArgumentParser(prog="catalog", add_help=False)
    parser.add_argument("command", help="The name of the command")
    parser.add_argument("arguments", nargs="*",
                        help="The arguments of the command")
    return parser


# The names of the commands of the shared parser (the commands of 2.7 and
# of 3.9 outside the session). It is read from the parser itself, so that
# a command added to the parser is known to the session.
def _shared_parser_commands() -> set:
    """The names of the subcommands of the shared parser."""
    parser = create_parser()
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return set(action.choices)
    return set()


_SHARED_PARSER_COMMANDS = _shared_parser_commands()


class SessionEncryptedStore(EncryptedStore):
    """
    The encrypted store of a session.

    It remembers that a write failed, so that the session can discard the
    in-memory state and read the catalog from disk again (3.10).
    """

    def __init__(self, *args, **kwargs):
        self.write_failed = False
        super().__init__(*args, **kwargs)

    def commit(self, passphrase=None):
        try:
            super().commit(passphrase)
        except StoreError:
            self.write_failed = True
            raise


class ShellSession:
    """
    The shell session of SPEC 3.10.

    The cipher, the source of the passphrase and the timer factory are
    passed in from outside (they are substitutable in the tests).
    """

    # The commands that the session refuses
    REJECTED_COMMANDS = ("encrypt-catalog", "shell")

    @classmethod
    def allowed_commands(cls) -> List[str]:
        """The names of the commands of the registry (in the order of the registry)."""
        return list(COMMAND_REGISTRY)

    def __init__(
        self,
        catalog_path: Path,
        cipher=None,
        passphrase_source: Optional[Callable[[], str]] = None,
        new_passphrase_source: Optional[Callable[[], str]] = None,
        timer_factory: Optional[Callable[[float, Callable[[], None]], object]] = None,
        input_func: Optional[Callable[[str], str]] = None,
        output_func: Optional[Callable[[str], None]] = None,
        error_func: Optional[Callable[[str], None]] = None,
        reentry_prompt_source: Optional[Callable[[str], str]] = None,
    ):
        self._catalog_path = Path(catalog_path)
        self._cipher = cipher
        self._passphrase_source = passphrase_source or get_existing_passphrase
        self._new_passphrase_source = new_passphrase_source or get_new_passphrase
        self._timer_factory = timer_factory or default_timer_factory
        self._input_func = input_func or input
        self._output_func = output_func or print
        self._error_func = error_func or (lambda msg: print(msg, file=sys.stderr))
        self._reentry_prompt_source = reentry_prompt_source

        self._store = None
        self._timer = None
        self._passphrase: Optional[str] = None
        self._new_passphrase: Optional[str] = None
        self._warning_printed = False
        self._parser = create_parser()
        self._shell_decrypt_parser = create_shell_decrypt_parser()
        self._generic_parser = create_generic_parser()

    # --- the catalog --------------------------------------------------------

    @property
    def is_encrypted(self) -> bool:
        """True when the catalog is an encrypted file."""
        return not self._catalog_path.is_dir()

    @property
    def store(self):
        """The open store of the session (None after a timeout)."""
        return self._store

    def _open_catalog(self, passphrase: Optional[str] = None) -> None:
        """
        Open the catalog. In the encrypted mode the passphrase is asked
        (once per session).
        """
        if not self._catalog_path.exists():
            raise StoreError(f"Path does not exist: {self._catalog_path}")
        if self._catalog_path.is_dir():
            self._store = FolderStore(self._catalog_path)
            self._print_plaintext_warning()
            return
        if passphrase is None:
            source = self._ask_passphrase
        else:
            # The passphrase is known (a new session after a timeout or
            # after change-passphrase): it is kept in memory too, so that
            # the re-entry of the passphrase can compare it (4.12).
            self._passphrase = passphrase
            source = lambda: passphrase
        self._store = SessionEncryptedStore(
            self._catalog_path,
            cipher=self._cipher,
            passphrase_source=source,
        )

    def _ask_passphrase(self) -> str:
        """Ask for the passphrase and keep it in memory for the session."""
        passphrase = self._passphrase_source()
        self._passphrase = passphrase
        return passphrase

    def _ask_new_passphrase(self) -> str:
        """Ask for the new passphrase of change-passphrase."""
        passphrase = self._new_passphrase_source()
        self._new_passphrase = passphrase
        return passphrase

    def _close_catalog(self) -> None:
        """Close the catalog and drop the passphrase from memory."""
        if self._store is not None:
            try:
                self._store.close()
            except Exception:
                pass
            self._store = None
        self._passphrase = None

    def _print_plaintext_warning(self) -> None:
        """The warning of the plain-folder mode (once per run)."""
        if not self._warning_printed:
            self._output_func(PLAINTEXT_WARNING)
            self._warning_printed = True

    # --- the timer ----------------------------------------------------------

    def _start_timer(self) -> None:
        """Start the inactivity timer."""
        if self._timer is not None:
            self._timer.cancel()
        self._timer = self._timer_factory(settings.SESSION_TIMEOUT_SECONDS,
                                         self._on_timeout)
        self._timer.start()

    def _on_timeout(self) -> None:
        """
        The session expired: the catalog and the passphrase are dropped from
        memory. The next command asks for the passphrase again and opens the
        catalog again (a new session).
        """
        self._error_func("The session expired after "
                         f"{settings.SESSION_TIMEOUT_SECONDS} seconds of inactivity. "
                         "The catalog and the passphrase were dropped from memory.")
        self._close_catalog()
        if self._timer is not None:
            self._timer.cancel()

    # --- the loop -----------------------------------------------------------

    def run(self) -> int:
        """Run the session. Returns the exit code."""
        try:
            self._open_catalog()
        except StoreError as error:
            self._error_func(str(error))
            return 1
        except Exception as error:
            self._error_func(str(error))
            return 1

        self._start_timer()
        self._output_func("Shell session. Commands: "
                          + ", ".join(self.allowed_commands()))
        self._output_func("Exit with 'exit', 'quit' or Ctrl+D.")

        while True:
            try:
                line = self._input_func("catalog> ")
            except EOFError:
                break
            except KeyboardInterrupt:
                self._output_func("")
                continue

            if line is None:
                break
            line = line.strip()
            if not line:
                continue

            if line in ("exit", "quit"):
                break

            command = line.split()[0]
            if command.startswith("-"):
                # An option of the command line: the parser gives the error
                self._execute(line)
                continue
            if command in self.REJECTED_COMMANDS:
                self._error_func(f"The command '{command}' is not available "
                                 "in a shell session.")
                continue
            if command not in COMMAND_REGISTRY:
                self._error_func(f"Unknown command: {command}")
                continue
            if not self.is_encrypted and command in PLAIN_FOLDER_REFUSED:
                # The check happens before the command line is parsed.
                self._error_func(PLAIN_FOLDER_REFUSED[command])
                continue

            # The session may have expired while the command line was read.
            if self._store is None:
                if not self._reopen():
                    return 1

            self._execute(line)

        self._close_catalog()
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        self._output_func("The session is closed.")
        return 0

    def _reopen(self) -> bool:
        """Open the catalog again after a timeout (a new session)."""
        try:
            self._open_catalog()
        except StoreError as error:
            self._error_func(str(error))
            return False
        except Exception as error:
            self._error_func(str(error))
            return False
        self._start_timer()
        return True

    def _execute(self, line: str) -> None:
        """
        Execute one command of the session.
        The timer is held while the command runs and restarted after it.
        """
        if self._timer is not None:
            self._timer.cancel()
        try:
            args = self._parse(line)
            if args is None:
                return
            exit_code = self._dispatch(args)
            if exit_code not in (0, None):
                self._error_func(f"The command '{args.command}' finished with "
                                 f"the exit code {exit_code}.")
            if getattr(self._store, "write_failed", False):
                # A failed write: the in-memory state is discarded and the
                # catalog is read from disk again (3.10).
                self._reload_after_failure()
        except StoreError as error:
            self._error_func(f"Store error: {error}")
            self._reload_after_failure()
        except Exception as error:
            self._error_func(f"Error: {error}")
            self._reload_after_failure()
        finally:
            # The timer is restarted after the command
            if self._timer is not None:
                self._timer.reset()

    def _reload_after_failure(self) -> None:
        """
        After a failed write: the in-memory state is discarded and the
        catalog is read from disk again.
        """
        store = self._store
        if store is None:
            return
        reload_func = getattr(store, "reload", None)
        if reload_func is None:
            self._close_catalog()
            return
        try:
            reload_func()
            if hasattr(store, "write_failed"):
                store.write_failed = False
        except Exception as error:
            self._error_func(f"The catalog could not be read again: {error}")
            self._close_catalog()

    # --- the commands --------------------------------------------------------

    def _parse(self, line: str):
        """Parse the command line of the session (the syntax of 2.7)."""
        try:
            argv = split_command_line(line)
        except ValueError as error:
            self._error_func(f"Invalid command line: {error}")
            return None
        if not argv:
            return None
        if argv[0] == "--catalog":
            self._error_func("The catalog path cannot be changed in a "
                             "shell session.")
            return None
        # --no-input may be given before or after the command
        no_input = False
        rest = []
        for argument in argv:
            if argument in ("--no-input", "-n"):
                no_input = True
            else:
                rest.append(argument)
        if not rest:
            self._error_func("Invalid command line: no command.")
            return None
        # The error of argparse is printed by the session, not by argparse.
        buffer = io.StringIO()
        parser = self._parser_for(rest[0])
        try:
            with redirect_stderr(buffer):
                args = parser.parse_args(rest)
        except SystemExit:
            message = buffer.getvalue().strip()
            self._error_func(message or "Invalid parameters.")
            return None
        if not args.command:
            self._error_func("Invalid parameters: no command.")
            return None
        args.no_input = no_input
        return args

    def _parser_for(self, command: str) -> argparse.ArgumentParser:
        """
        The parser of a command of the session.

        The commands of the shared parser (the commands of 2.7 and 3.9) are
        parsed by it. The shell form of decrypt-catalog has its own parser
        (one argument). A command that was registered later and is not in
        the shared parser is parsed by a generic parser: its arguments are
        passed to the handler as they were typed.
        """
        if command == "decrypt-catalog":
            return self._shell_decrypt_parser
        if command in self._known_parser_commands():
            return self._parser
        return self._generic_parser

    @staticmethod
    def _known_parser_commands() -> set:
        """The names of the commands of the shared parser."""
        # The subparsers of the shared parser are not exposed by argparse;
        # the names are collected from the choices of the command action.
        return _SHARED_PARSER_COMMANDS

    def _dispatch(self, args) -> int:
        """Dispatch one parsed command through the registry of the commands."""
        handler = COMMAND_REGISTRY.get(args.command)
        if handler is None:
            self._error_func(f"Unknown command: {args.command}")
            return 2
        if not self.is_encrypted and args.command in PLAIN_FOLDER_REFUSED:
            self._error_func(PLAIN_FOLDER_REFUSED[args.command])
            return 1
        return handler(self, args)

    # --- the helpers of the handlers ----------------------------------------

    def error(self, message: str) -> None:
        """Print an error of the session."""
        self._error_func(message)

    def output(self, message: str) -> None:
        """Print a line of the session."""
        self._output_func(message)

    def ask_line(self, prompt: str) -> str:
        """
        Ask a line of the session (the source of the input of the session).
        The command `export-graph` asks the word `export` this way in the
        plain-folder mode (4.12).
        """
        return self._input_func(prompt)

    def confirm_passphrase(self) -> bool:
        """
        Ask for the passphrase again and compare it in constant time with
        the one held in memory (SPEC 4.12). The catalog is not decrypted
        again. The passphrase is never printed.
        """
        source = self._reentry_prompt_source
        if source is None:
            return confirm_passphrase(self._passphrase, PROMPT_REENTRY)
        return confirm_passphrase(self._passphrase, PROMPT_REENTRY, source)

    def change_passphrase(self) -> int:
        """
        change-passphrase inside the session. The catalog is written with the
        new passphrase and opened again with it.
        """
        if self._store is None or not hasattr(self._store, "path"):
            self._error_func("The passphrase can be changed only in the "
                             "encrypted mode.")
            return 1
        exit_code = change_passphrase(
            self._store.path,
            cipher=self._cipher,
            current_passphrase=self._passphrase,
            new_passphrase_source=self._ask_new_passphrase,
        )
        if exit_code != 0:
            return exit_code
        # The file is encrypted with the new passphrase now: the session
        # opens it again with it.
        self._close_catalog()
        try:
            self._open_catalog(passphrase=self._new_passphrase)
        except StoreError as error:
            self._error_func(str(error))
            return 1
        return 0


def run_shell(catalog_path: Path, **kwargs) -> int:
    """Run a shell session (convenience function)."""
    session = ShellSession(catalog_path, **kwargs)
    return session.run()


__all__ = [
    "SESSION_TIMEOUT_SECONDS",
    "PLAINTEXT_WARNING",
    "COMMAND_REGISTRY",
    "CommandHandler",
    "register_command",
    "ShellSession",
    "SessionTimer",
    "default_timer_factory",
    "create_shell_decrypt_parser",
    "create_generic_parser",
    "split_command_line",
    "run_shell",
]
