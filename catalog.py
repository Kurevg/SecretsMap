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
    new_command, archive_command, delete_command
)
from catalogtool.validate import validate_catalog, format_validation_report


def create_parser() -> argparse.ArgumentParser:
    """Create argument parser."""
    parser = argparse.ArgumentParser(
        prog="catalog",
        description="Account Catalog - управление записями об аккаунтах",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--catalog", "-c",
        help="Путь к каталогу данных",
        metavar="PATH"
    )
    parser.add_argument(
        "--no-input", "-n",
        action="store_true",
        help="Отключить интерактивный ввод"
    )
    
    subparsers = parser.add_subparsers(dest="command", help="Команды")
    
    # validate
    validate_parser = subparsers.add_parser("validate", help="Валидировать каталог")
    validate_parser.add_argument(
        "--strict", action="store_true",
        help="Считать предупреждения ошибками"
    )
    
    # find
    find_parser = subparsers.add_parser("find", help="Найти записи по фильтрам")
    find_parser.add_argument("--status", choices=["active", "archived"])
    find_parser.add_argument("--criticality", choices=["critical", "useful", "trivial"])
    find_parser.add_argument("--method", help="Тип метода (password, totp, ...)")
    find_parser.add_argument("--label", help="Метка (label)")
    find_parser.add_argument("--via", help="ID записи в via")
    find_parser.add_argument("--storage", choices=["vault1", "vault2", "vault3"])
    find_parser.add_argument("--kind", help="Тип сервиса (kind)")
    find_parser.add_argument("--service", help="Название сервиса (service)")
    find_parser.add_argument("--text", help="Подстрока в полях (id, title, service, kind, description, notes)")
    
    # children
    children_parser = subparsers.add_parser("children", help="Показать записи, ссылающиеся на данную")
    children_parser.add_argument("id", help="ID записи")
    
    # new
    new_parser = subparsers.add_parser("new", help="Создать новую запись")
    new_parser.add_argument("--service", help="Название сервиса (обязательно при --no-input)")
    new_parser.add_argument("--title", help="Название записи")
    new_parser.add_argument("--criticality", choices=["critical", "useful", "trivial"])
    new_parser.add_argument("--kind", help="Тип сервиса")
    new_parser.add_argument("--description", help="Описание")
    new_parser.add_argument("--method", action="append", help="Метод входа (формат: type:key=value,...)")
    new_parser.add_argument("--recovery", action="append", help="Метод восстановления (формат: type:key=value,...)")
    
    # archive
    archive_parser = subparsers.add_parser("archive", help="Архивировать запись")
    archive_parser.add_argument("id", help="ID записи")
    archive_parser.add_argument("--reason", help="Причина архивирования")
    archive_parser.add_argument("--neutralized", action="store_true", help="Секреты перенесены в vault3")
    
    # delete
    delete_parser = subparsers.add_parser("delete", help="Удалить запись")
    delete_parser.add_argument("id", help="ID записи")
    delete_parser.add_argument("--confirm", help="Подтверждение ID (обязательно при --no-input)")
    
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
        print(f"Ошибка конфигурации: {e}", file=sys.stderr)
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
                description=args.description,
                method=args.method,
                recovery=args.recovery,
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
            print(f"Неизвестная команда: {args.command}", file=sys.stderr)
            return 2
    
    except KeyboardInterrupt:
        print("\nПрервано пользователем", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"Внутренняя ошибка: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())