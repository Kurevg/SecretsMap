"""
Test set 10 (2.10): the sources import only the standard library and yaml.
"""
import ast
import unittest
from pathlib import Path


SCRIPTS_DIR = Path(__file__).resolve().parent.parent
CATALOGTOOL_DIR = SCRIPTS_DIR / "catalogtool"

# The modules of the project (the entry point and the package)
SOURCE_FILES = [SCRIPTS_DIR / "catalog.py"] + sorted(CATALOGTOOL_DIR.glob("*.py"))

# The only external dependency
ALLOWED_THIRD_PARTY = {"yaml"}

# The local package: its modules import each other with a relative import
LOCAL_PACKAGE = "catalogtool"


def _top_level_module(name: str) -> str:
    """Return the top-level package of an import name."""
    return name.split(".")[0]


def _collect_imports(path: Path):
    """Collect the imported module names of a source file."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                # A relative import: the local package
                names.append(LOCAL_PACKAGE)
            elif node.module:
                names.append(node.module)
    return names


class TestDependencies(unittest.TestCase):
    """The sources import only the standard library and yaml."""

    def test_the_source_files_exist(self):
        self.assertTrue(SOURCE_FILES[0].exists())
        self.assertGreater(len(SOURCE_FILES), 1)

    def test_only_the_standard_library_and_yaml_are_imported(self):
        import sys
        stdlib = set(getattr(sys, "stdlib_module_names", ()))
        allowed = set(stdlib) | ALLOWED_THIRD_PARTY | {LOCAL_PACKAGE}
        for path in SOURCE_FILES:
            for name in _collect_imports(path):
                top = _top_level_module(name)
                with self.subTest(file=path.name, module=name):
                    self.assertIn(top, allowed)

    def test_no_third_party_module_other_than_yaml(self):
        import sys
        stdlib = set(getattr(sys, "stdlib_module_names", ()))
        for path in SOURCE_FILES:
            for name in _collect_imports(path):
                top = _top_level_module(name)
                if top in (LOCAL_PACKAGE,) or top in stdlib:
                    continue
                with self.subTest(file=path.name, module=name):
                    self.assertIn(top, ALLOWED_THIRD_PARTY)

    def test_the_requirements_list_only_pyyaml(self):
        requirements = (SCRIPTS_DIR / "requirements.txt").read_text(encoding="utf-8")
        lines = [line.strip() for line in requirements.split("\n")
                 if line.strip() and not line.strip().startswith("#")]
        self.assertEqual(len(lines), 1)
        self.assertIn("yaml", lines[0].lower())


class TestShowAndEditUseStoreOnly(unittest.TestCase):
    """show and edit touch no files except through store.py."""

    def _function(self, path: Path, name: str):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == name:
                return node
        raise AssertionError(f"the function {name} was not found in {path.name}")

    def _direct_filesystem_calls(self, node):
        """The names of the direct filesystem calls of a function."""
        found = set()
        for child in ast.walk(node):
            if isinstance(child, ast.Call):
                func = child.func
                if isinstance(func, ast.Name):
                    found.add(func.id)
                elif isinstance(func, ast.Attribute):
                    found.add(func.attr)
        return found

    def test_show_and_edit_do_not_call_the_filesystem_directly(self):
        """The functions show_command and edit_command use no direct file access."""
        path = CATALOGTOOL_DIR / "commands.py"
        forbidden = {
            "open", "scandir", "listdir", "mkdir", "makedirs", "remove",
            "unlink", "rename", "replace", "write_text", "write_bytes",
            "read_text", "read_bytes", "iterdir", "is_file", "exists",
            "touch", "rmdir",
        }
        for name in ("show_command", "edit_command"):
            node = self._function(path, name)
            calls = self._direct_filesystem_calls(node)
            with self.subTest(function=name):
                self.assertEqual(calls & forbidden, set())

    def test_show_and_edit_use_the_store_module(self):
        """The file access of show and edit goes through store.py."""
        path = CATALOGTOOL_DIR / "commands.py"
        modules = set()
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level and node.module:
                modules.add(f"{LOCAL_PACKAGE}.{node.module}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules.add(node.module)
        self.assertIn("catalogtool.store", modules)

    def test_only_store_writes_or_deletes_the_files_of_the_catalog(self):
        """Only store.py writes, replaces or deletes the files of the catalog."""
        write_calls = {"replace", "unlink", "write_text", "write_bytes",
                       "remove", "rename", "mkdir", "makedirs"}
        for path in SOURCE_FILES:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                    if node.func.attr in write_calls:
                        with self.subTest(file=path.name, call=node.func.attr):
                            self.assertEqual(path.name, "store.py")

    def test_the_files_of_the_catalog_are_read_only_through_store(self):
        """
        Only store.py opens the files of the catalog. The exceptions are the
        .env file of the configuration (config.py, not a file of the catalog)
        and the scan of the directory for the warning W03 (validate.py and
        delete_command of commands.py, both pre-existing).
        """
        readers = {"scandir", "listdir", "iterdir"}
        for path in SOURCE_FILES:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                    if node.func.id == "open":
                        with self.subTest(file=path.name):
                            self.assertIn(path.name, ("store.py", "config.py"))
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                    if node.func.attr in readers:
                        with self.subTest(file=path.name, call=node.func.attr):
                            self.assertIn(path.name, ("store.py", "validate.py",
                                                     "commands.py"))


if __name__ == "__main__":
    unittest.main()
