# SPDX-License-Identifier: GPL-3.0-only
"""
The command-line parser of the tool.

The parser is shared by the entry point (catalog.py) and by the shell
session (protect/session.py), so that the session reads the commands in the
command-line syntax of 2.7 (3.10).
"""
import argparse

from .analytics import add_report_arguments
from .audit import add_audit_arguments
from .export_graph import add_export_arguments


def create_parser() -> argparse.ArgumentParser:
    """Create the argument parser of the tool."""
    parser = argparse.ArgumentParser(
        prog="catalog",
        description="Account Catalog - account record management",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--catalog", "-c",
        help="Path to the data catalog (a folder or an encrypted file)",
        metavar="PATH"
    )
    parser.add_argument(
        "--no-input", "-n",
        action="store_true",
        help="Disable interactive input"
    )
    
    subparsers = parser.add_subparsers(dest="command", help="Commands")
    
    # validate
    validate_parser = subparsers.add_parser("validate", help="Validate the catalog")
    validate_parser.add_argument(
        "--strict", action="store_true",
        help="Treat warnings as errors"
    )
    
    # find
    find_parser = subparsers.add_parser("find", help="Find records by filters")
    find_parser.add_argument("--status", choices=["active", "archived"])
    find_parser.add_argument("--criticality", choices=["critical", "useful", "trivial"])
    find_parser.add_argument("--method", help="Method type (password, totp, ...)")
    find_parser.add_argument("--label", help="Label (label)")
    find_parser.add_argument("--via", help="ID of the record in via")
    find_parser.add_argument("--storage", choices=["vault1", "vault2", "vault3"])
    find_parser.add_argument("--kind", help="Service type (kind)")
    find_parser.add_argument("--service", help="Service name (service)")
    find_parser.add_argument("--text", help="Substring in fields (id, title, service, kind, notes)")
    
    # children
    children_parser = subparsers.add_parser("children", help="Show records that reference this one")
    children_parser.add_argument("id", help="Record ID")
    
    # new
    new_parser = subparsers.add_parser("new", help="Create a new record")
    new_parser.add_argument("--service", help="Service name (required with --no-input)")
    new_parser.add_argument("--title", help="Record title")
    new_parser.add_argument("--criticality", choices=["critical", "useful", "trivial"])
    new_parser.add_argument("--kind", help="Service type")
    new_parser.add_argument("--method", action="append", help="Sign-in method (format: type:key=value,...)")
    new_parser.add_argument("--recovery", action="append", help="Recovery method (format: type:key=value,...)")
    
    # show
    show_parser = subparsers.add_parser("show", help="Show a record")
    show_parser.add_argument("id", help="Record ID")
    
    # edit
    edit_parser = subparsers.add_parser("edit", help="Edit a record")
    edit_parser.add_argument("id", help="Record ID")
    edit_parser.add_argument("--title", help="Record title")
    edit_parser.add_argument("--service", help="Service name")
    edit_parser.add_argument("--kind", help="Service type (an empty string clears the field)")
    edit_parser.add_argument("--criticality", choices=["critical", "useful", "trivial"])
    edit_parser.add_argument("--notes", help="Free-form text (an empty string clears the field)")
    edit_parser.add_argument("--add-method", action="append", metavar="SPEC",
                             help="Add a sign-in method (format: type:key=value,...)")
    edit_parser.add_argument("--add-recovery", action="append", metavar="SPEC",
                             help="Add a recovery method (format: type:key=value,...)")
    edit_parser.add_argument("--replace-method", action="append", nargs=2,
                             metavar=("N", "SPEC"),
                             help="Replace the sign-in method with the zero-based index N")
    edit_parser.add_argument("--replace-recovery", action="append", nargs=2,
                             metavar=("N", "SPEC"),
                             help="Replace the recovery method with the zero-based index N")
    edit_parser.add_argument("--remove-method", action="append", metavar="N", type=int,
                             help="Remove the sign-in method with the zero-based index N")
    edit_parser.add_argument("--remove-recovery", action="append", metavar="N", type=int,
                             help="Remove the recovery method with the zero-based index N")
    
    # archive
    archive_parser = subparsers.add_parser("archive", help="Archive a record")
    archive_parser.add_argument("id", help="Record ID")
    archive_parser.add_argument("--reason", help="Reason for archiving")
    archive_parser.add_argument("--neutralized", action="store_true", help="Secrets moved to vault3")
    
    # delete
    delete_parser = subparsers.add_parser("delete", help="Delete a record")
    delete_parser.add_argument("id", help="Record ID")
    delete_parser.add_argument("--confirm", help="Confirmation ID (required with --no-input)")
    
    # encrypt-catalog (SPEC 3.9)
    encrypt_parser = subparsers.add_parser(
        "encrypt-catalog",
        help="Encrypt a plain-folder catalog into one encrypted file")
    encrypt_parser.add_argument("src_dir", metavar="SRC_DIR",
                                help="The plain-folder catalog to encrypt")
    encrypt_parser.add_argument("dst_file", metavar="DST_FILE",
                                help="The encrypted file to create")
    
    # decrypt-catalog (SPEC 3.9)
    decrypt_parser = subparsers.add_parser(
        "decrypt-catalog",
        help="Decrypt an encrypted catalog into a plain folder")
    decrypt_parser.add_argument("src_file", metavar="SRC_FILE",
                                help="The encrypted file to read")
    decrypt_parser.add_argument("dst_dir", metavar="DST_DIR",
                                help="The empty folder to write the records to")
    
    # change-passphrase (SPEC 3.9)
    change_parser = subparsers.add_parser(
        "change-passphrase",
        help="Change the passphrase of the encrypted catalog")
    
    # shell (SPEC 3.10)
    shell_parser = subparsers.add_parser(
        "shell",
        help="Open a session with the catalog (7-minute inactivity timeout)")
    
    # report (SPEC 4.7)
    report_parser = subparsers.add_parser(
        "report",
        help="Show a report about the catalog (read-only)")
    add_report_arguments(report_parser)
    
    # audit (SPEC 4.8)
    audit_parser = subparsers.add_parser(
        "audit",
        help="Audit the catalog against the security checks (read-only)")
    add_audit_arguments(audit_parser)
    
    # export-graph (SPEC 4.10)
    export_parser = subparsers.add_parser(
        "export-graph",
        help="Export the dependency graph as Markdown files for Obsidian")
    add_export_arguments(export_parser)
    
    return parser


__all__ = [
    "create_parser",
]
