# SPDX-License-Identifier: GPL-3.0-only
"""
The shell session and the inactivity timer (SPEC 3.10).

The session opens the catalog once (one passphrase) and then reads the
commands in the command-line syntax of 2.7 (without --catalog), executing
them in the same process.
"""
import io
import shlex
import sys
import threading
import time
from contextlib import redirect_stderr
from pathlib import Path
from typing import Callable, List, Optional

from .encrypted_store import EncryptedStore
from .ops import change_passphrase
from .passphrase import get_existing_passphrase, get_new_passphrase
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


# The plain-folder warning line (SPEC 3.4)
PLAINTEXT_WARNING = ("Warning: the catalog is stored in plaintext. "
                     "Use this mode with test data only.")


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

    # The commands of 2.7 plus change-passphrase
    ALLOWED_COMMANDS = (
        "validate", "find", "children", "new", "show", "edit",
        "archive", "delete", "change-passphrase",
    )
    # The commands that the session refuses
    REJECTED_COMMANDS = ("encrypt-catalog", "decrypt-catalog", "shell")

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
    ):
        self._catalog_path = Path(catalog_path)
        self._cipher = cipher
        self._passphrase_source = passphrase_source or get_existing_passphrase
        self._new_passphrase_source = new_passphrase_source or get_new_passphrase
        self._timer_factory = timer_factory or default_timer_factory
        self._input_func = input_func or input
        self._output_func = output_func or print
        self._error_func = error_func or (lambda msg: print(msg, file=sys.stderr))

        self._store = None
        self._timer = None
        self._passphrase: Optional[str] = None
        self._new_passphrase: Optional[str] = None
        self._warning_printed = False
        self._parser = create_parser()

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
                          + ", ".join(self.ALLOWED_COMMANDS))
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
            if command not in self.ALLOWED_COMMANDS:
                self._error_func(f"Unknown command: {command}")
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
            argv = shlex.split(line)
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
        try:
            with redirect_stderr(buffer):
                args = self._parser.parse_args(rest)
        except SystemExit:
            message = buffer.getvalue().strip()
            self._error_func(message or "Invalid parameters.")
            return None
        if not args.command:
            self._error_func("Invalid parameters: no command.")
            return None
        args.no_input = no_input
        return args

    def _dispatch(self, args) -> int:
        """Dispatch one parsed command to the command functions."""
        store = self._store
        command = args.command
        no_input = bool(getattr(args, "no_input", False))

        if command == "validate":
            return validate_command(store, strict=args.strict)

        if command == "find":
            return find_command(
                store,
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

        if command == "children":
            return children_command(store, args.id)

        if command == "new":
            return new_command(
                store,
                service=args.service,
                title=args.title,
                criticality=args.criticality,
                kind=args.kind,
                method=args.method,
                recovery=args.recovery,
                no_input=no_input,
            )

        if command == "show":
            return show_command(store, args.id)

        if command == "edit":
            return edit_command(
                store,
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
                no_input=no_input,
            )

        if command == "archive":
            return archive_command(
                store,
                args.id,
                reason=args.reason,
                neutralized=args.neutralized,
                no_input=no_input,
            )

        if command == "delete":
            return delete_command(
                store,
                args.id,
                confirm_id=args.confirm,
                no_input=no_input,
            )

        if command == "change-passphrase":
            return self._change_passphrase()

        self._error_func(f"Unknown command: {command}")
        return 2

    def _change_passphrase(self) -> int:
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
    "ShellSession",
    "SessionTimer",
    "default_timer_factory",
    "run_shell",
]
