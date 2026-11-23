#!/usr/bin/env python3
"""
Account Catalog - Stage 1
CLI utility for managing account records.
"""
import sys
import argparse
from pathlib import Path

# Add catalog-scripts to path for imports
sys.path.insert(0, str(Path(__file__).parent))

from catalogtool.config import get_catalog_path, ConfigError
from catalogtool.commands import (
    find_command, children_command, validate_command,
    new_command, show_command, edit_command, archive_command, delete_command
)
from catalogtool.validate import validate_catalog, format_validation_report


def create_parser() -> argparse.ArgumentParser:
    """Create argument parser."""
    parser = argparse.ArgumentParser(
        prog="catalog",
        description="Account Catalog - account record management",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--catalog", "-c",
        help="Path to the data catalog",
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
    
    return parser


def main() -> int:
    """Main entry point."""
    parser = create_parser()
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        return 2
    
    # Resolve catalog path
    try:
        catalog_dir = get_catalog_path(args.catalog, Path(__file__).parent)
    except ConfigError as e:
        print(f"Configuration error: {e}", file=sys.stderr)
        return 2
    
    # Configure stdout for Windows encoding
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    
    # Dispatch commands
    try:
        if args.command == "validate":
            return validate_command(catalog_dir, strict=args.strict)
        
        elif args.command == "find":
            return find_command(
                catalog_dir,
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
        
        elif args.command == "children":
            return children_command(catalog_dir, args.id)
        
        elif args.command == "new":
            return new_command(
                catalog_dir,
                service=args.service,
                title=args.title,
                criticality=args.criticality,
                kind=args.kind,
                method=args.method,
                recovery=args.recovery,
                no_input=args.no_input,
            )
        
        elif args.command == "show":
            return show_command(catalog_dir, args.id)
        
        elif args.command == "edit":
            return edit_command(
                catalog_dir,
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
                no_input=args.no_input,
            )
        
        elif args.command == "archive":
            return archive_command(
                catalog_dir,
                args.id,
                reason=args.reason,
                neutralized=args.neutralized,
                no_input=args.no_input,
            )
        
        elif args.command == "delete":
            return delete_command(
                catalog_dir,
                args.id,
                confirm_id=args.confirm,
                no_input=args.no_input,
            )
        
        else:
            print(f"Unknown command: {args.command}", file=sys.stderr)
            return 2
    
    except KeyboardInterrupt:
        print("\nInterrupted by user", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"Internal error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())