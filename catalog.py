#!/usr/bin/env python3
"""
Account Catalog - Stage 2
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
from catalogtool.cli import create_parser
from catalogtool.analytics import report_command
from catalogtool.audit import audit_command
from catalogtool.export_graph import (
    clean_export_command,
    export_graph_command,
)
from catalogtool.store import open_store, StoreError
from catalogtool.protect.session import run_shell, PLAINTEXT_WARNING
from catalogtool.protect.ops import (
    encrypt_catalog, decrypt_catalog, change_passphrase,
)


def main() -> int:
    """Main entry point."""
    parser = create_parser()
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        return 2
    
    # Configure stdout for Windows encoding
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    
    # The commands that take their own paths do not use the catalog path
    if args.command in ("encrypt-catalog", "decrypt-catalog"):
        return _run_protect_command(args)

    # export-graph --clean opens no catalog and asks for no passphrase
    # (4.11): it does not need the catalog path at all, so it goes before
    # the resolution of the catalog path.
    if args.command == "export-graph" and getattr(args, "clean", False):
        return clean_export_command(
            Path(args.dst_dir),
            no_input=args.no_input,
            yes=getattr(args, "yes", False),
        )

    # Resolve catalog path
    try:
        catalog_path = get_catalog_path(args.catalog, Path(__file__).parent)
    except ConfigError as e:
        print(f"Configuration error: {e}", file=sys.stderr)
        return 2
    
    # The session and the passphrase change open the catalog themselves
    if args.command == "shell":
        return run_shell(catalog_path)
    
    if args.command == "change-passphrase":
        if catalog_path.is_dir():
            print("The passphrase can be changed only in the encrypted mode.",
                  file=sys.stderr)
            return 1
        return change_passphrase(catalog_path, no_input=args.no_input)
    
    # The plain-folder mode prints one warning line at every run (SPEC 3.4)
    if catalog_path.is_dir():
        print(PLAINTEXT_WARNING)
    
    # export-graph opens the catalog itself: the cheap checks of 4.10 come
    # before the passphrase is asked.
    if args.command == "export-graph":
        return export_graph_command(
            Path(args.dst_dir),
            catalog_path=catalog_path,
            no_input=args.no_input,
        )
    
    # Open the store (the mode is chosen by the type of the path, SPEC 3.4)
    try:
        store = open_store(catalog_path)
    except StoreError as e:
        print(str(e), file=sys.stderr)
        return 1
    
    try:
        return _dispatch(args, store)
    finally:
        store.close()


def _run_protect_command(args) -> int:
    """Run encrypt-catalog or decrypt-catalog (they take their own paths)."""
    try:
        if args.command == "encrypt-catalog":
            return encrypt_catalog(
                Path(args.src_dir),
                Path(args.dst_file),
                no_input=args.no_input,
            )
        return decrypt_catalog(
            Path(args.src_file),
            Path(args.dst_dir),
            no_input=args.no_input,
        )
    except KeyboardInterrupt:
        print("\nInterrupted by user", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"Internal error: {e}", file=sys.stderr)
        return 1


def _dispatch(args, store) -> int:
    """Dispatch the commands of 2.7 and the new commands of 3.9/3.10."""
    try:
        if args.command == "validate":
            return validate_command(store, strict=args.strict)
        
        elif args.command == "find":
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
        
        elif args.command == "children":
            return children_command(store, args.id)
        
        elif args.command == "new":
            return new_command(
                store,
                service=args.service,
                title=args.title,
                criticality=args.criticality,
                kind=args.kind,
                method=args.method,
                recovery=args.recovery,
                no_input=args.no_input,
            )
        
        elif args.command == "show":
            return show_command(store, args.id)
        
        elif args.command == "edit":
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
                no_input=args.no_input,
            )
        
        elif args.command == "archive":
            return archive_command(
                store,
                args.id,
                reason=args.reason,
                neutralized=args.neutralized,
                no_input=args.no_input,
            )
        
        elif args.command == "delete":
            return delete_command(
                store,
                args.id,
                confirm_id=args.confirm,
                no_input=args.no_input,
            )
        
        elif args.command == "shell":
            return run_shell(store.path)
        
        elif args.command == "report":
            return report_command(
                store,
                args.name,
                by=args.by,
                created_before=args.created_before,
                created_after=args.created_after,
                order=args.order,
                has_recovery=args.has,
                no_recovery=args.none,
                recovery_type=args.type,
                status=args.status,
                criticality=args.criticality,
                kind=args.kind,
                service=args.service,
                text=args.text,
                method_type=args.method,
                label=args.label,
                via=args.via,
                storage=args.storage,
            )
        
        elif args.command == "audit":
            return audit_command(
                store,
                details=args.details,
                strict=args.strict,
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
