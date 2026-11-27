"""
Configuration: .env parsing, catalog path resolution.
Priority: --catalog > CATALOG_DIR env var > .env file next to catalog.py
"""
import os
import re
from pathlib import Path
from typing import Optional


class ConfigError(Exception):
    """Configuration error."""
    pass


def parse_env_file(env_path: Path) -> dict:
    """
    Parse a .env file.
    Format: KEY=VALUE lines; empty lines and lines starting with # are skipped.
    Value may be in single or double quotes; no substitutions.
    """
    result = {}
    if not env_path.exists():
        return result

    with open(env_path, "r", encoding="utf-8") as f:
        for line_num, line in enumerate(f, 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            # Split on first =
            if "=" not in line:
                continue  # Silently skip malformed lines
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip()
            # Strip quotes if present
            if (value.startswith('"') and value.endswith('"')) or \
               (value.startswith("'") and value.endswith("'")):
                value = value[1:-1]
            result[key] = value
    return result


def resolve_catalog_path(
    catalog_arg: Optional[str] = None,
    script_dir: Optional[Path] = None
) -> Path:
    """
    Resolve the catalog path with priority:
    1. --catalog argument
    2. CATALOG_DIR environment variable
    3. .env file next to catalog.py (script_dir)
    The path may be a folder (plain-folder mode) or a file (encrypted mode),
    see SPEC 3.4. Raises ConfigError if not found or the path does not exist.
    """
    # 1. --catalog argument
    if catalog_arg:
        path = Path(catalog_arg).expanduser().resolve()
        if not path.exists():
            raise ConfigError(f"Catalog path does not exist: {path}")
        if not (path.is_dir() or path.is_file()):
            raise ConfigError(f"Catalog path is not a file or a directory: {path}")
        return path

    # 2. CATALOG_DIR environment variable
    env_catalog = os.environ.get("CATALOG_DIR")
    if env_catalog:
        path = Path(env_catalog).expanduser().resolve()
        if not path.exists():
            raise ConfigError(f"Catalog path from CATALOG_DIR does not exist: {path}")
        if not (path.is_dir() or path.is_file()):
            raise ConfigError(f"Catalog path from CATALOG_DIR is not a file or a "
                              f"directory: {path}")
        return path

    # 3. .env file next to catalog.py
    if script_dir is None:
        script_dir = Path(__file__).parent.parent  # catalogtool/ -> catalog-scripts/
    env_path = script_dir / ".env"
    env_vars = parse_env_file(env_path)
    env_catalog = env_vars.get("CATALOG_DIR")
    if env_catalog:
        path = Path(env_catalog).expanduser().resolve()
        if not path.exists():
            raise ConfigError(f"Catalog path from .env does not exist: {path}")
        if not (path.is_dir() or path.is_file()):
            raise ConfigError(f"Catalog path from .env is not a file or a "
                              f"directory: {path}")
        return path

    raise ConfigError(
        "Catalog path not specified. Use --catalog, set CATALOG_DIR environment "
        "variable, or create .env file with CATALOG_DIR=path"
    )


def get_catalog_path(
    catalog_arg: Optional[str] = None,
    script_dir: Optional[Path] = None
) -> Path:
    """
    Public function to get catalog path.
    """
    return resolve_catalog_path(catalog_arg, script_dir)