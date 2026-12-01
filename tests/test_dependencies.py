"""
Test set 10 (2.10): the sources import only the standard library and yaml;
pyrage is imported only in catalogtool/protect/age_cipher.py (3.7).
"""
import ast
import unittest
from pathlib import Path


SCRIPTS_DIR = Path(__file__).resolve().parent.parent
CATALOGTOOL_DIR = SCRIPTS_DIR / "catalogtool"
PROTECT_DIR = CATALOGTOOL_DIR / "protect"

# The modules of the project (the entry point and the package)
SOURCE_FILES = ([SCRIPTS_DIR / "catalog.py"]
                + sorted(CATALOGTOOL_DIR.glob("*.py"))
                + sorted(PROTECT_DIR.glob("*.py")))

# The only external dependency apart from pyrage
ALLOWED_THIRD_PARTY = {"yaml"}

# The file that may import pyrage (3.7)
PYRAGE_FILE = PROTECT_DIR / "age_cipher.py"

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

    def test_the_protect_package_is_part_of_the_sources(self):
        """The files of protect/ are checked too."""
        names = {path.name for path in SOURCE_FILES}
        for name in ("container.py", "cipher.py", "age_cipher.py",
                     "passphrase.py", "encrypted_store.py", "session.py",
                     "ops.py"):
            self.assertIn(name, names)

    def test_only_the_standard_library_and_yaml_are_imported(self):
        """Every file but age_cipher.py imports only the standard library and yaml."""
        import sys
        stdlib = set(getattr(sys, "stdlib_module_names", ()))
        allowed = set(stdlib) | ALLOWED_THIRD_PARTY | {LOCAL_PACKAGE}
        for path in SOURCE_FILES:
            if path == PYRAGE_FILE:
                continue
            for name in _collect_imports(path):
                top = _top_level_module(name)
                with self.subTest(file=path.name, module=name):
                    self.assertIn(top, allowed)

    def test_no_third_party_module_other_than_yaml(self):
        import sys
        stdlib = set(getattr(sys, "stdlib_module_names", ()))
        for path in SOURCE_FILES:
            if path == PYRAGE_FILE:
                continue
            for name in _collect_imports(path):
                top = _top_level_module(name)
                if top in (LOCAL_PACKAGE,) or top in stdlib:
                    continue
                with self.subTest(file=path.name, module=name):
                    self.assertIn(top, ALLOWED_THIRD_PARTY)

    def test_pyrage_is_imported_only_in_age_cipher(self):
        """pyrage is imported in exactly one file: protect/age_cipher.py."""
        for path in SOURCE_FILES:
            names = _collect_imports(path)
            has_pyrage = any(_top_level_module(name) == "pyrage" for name in names)
            with self.subTest(file=path.name):
                self.assertEqual(has_pyrage, path == PYRAGE_FILE)

    def test_the_import_of_pyrage_is_lazy(self):
        """The import of pyrage is inside a function, not at the module level."""
        tree = ast.parse(PYRAGE_FILE.read_text(encoding="utf-8"),
                         filename=str(PYRAGE_FILE))
        top_level_imports = []
        for node in tree.body:
            if isinstance(node, ast.Import):
                top_level_imports.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    top_level_imports.append(node.module)
        for name in top_level_imports:
            with self.subTest(name=name):
                self.assertNotEqual(_top_level_module(name), "pyrage")

    def test_the_requirements_list_pyyaml_and_pyrage(self):
        requirements = (SCRIPTS_DIR / "requirements.txt").read_text(encoding="utf-8")
        lines = [line.strip() for line in requirements.split("\n")
                 if line.strip() and not line.strip().startswith("#")]
        self.assertEqual(len(lines), 2)
        self.assertTrue(any("yaml" in line.lower() for line in lines))
        self.assertTrue(any(line.lower().startswith("pyrage") for line in lines))
        # No version pin for pyrage
        pyrage_line = [line for line in lines
                       if line.lower().startswith("pyrage")][0]
        self.assertEqual(pyrage_line, "pyrage")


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

    def test_only_store_and_protect_write_or_delete_the_files_of_the_catalog(self):
        """
        Only store.py and the package protect/ write, replace or delete the
        files of the catalog (3.7: the difference between the modes lies
        entirely inside the storage layer).
        The exception is export_graph.py: it writes only below DST_DIR,
        never a file of the catalog (4.3).
        """
        write_calls = {"replace", "unlink", "write_text", "write_bytes",
                       "remove", "rename", "mkdir", "makedirs"}
        allowed = {"store.py", "encrypted_store.py", "ops.py", "export_graph.py"}
        for path in SOURCE_FILES:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                    if node.func.attr in write_calls:
                        with self.subTest(file=path.name, call=node.func.attr):
                            self.assertIn(path.name, allowed)

    def test_the_files_of_the_catalog_are_read_only_through_store(self):
        """
        Only store.py and the package protect/ open the files of the catalog.
        The exceptions are the .env file of the configuration (config.py, not
        a file of the catalog) and the scan of the directory for the warning
        W03 (validate.py and delete_command of commands.py, both pre-existing).
        The file export_graph.py is also an exception: it opens the files it
        writes below DST_DIR, but it reads the catalog only through the
        store (4.3).
        """
        readers = {"scandir", "listdir", "iterdir"}
        allowed_readers = ("store.py", "validate.py", "commands.py",
                           "encrypted_store.py", "ops.py", "export_graph.py")
        for path in SOURCE_FILES:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                    if node.func.id == "open":
                        with self.subTest(file=path.name):
                            self.assertIn(path.name, ("store.py", "config.py",
                                                      "encrypted_store.py",
                                                      "ops.py", "export_graph.py"))
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                    if node.func.attr in readers:
                        with self.subTest(file=path.name, call=node.func.attr):
                            self.assertIn(path.name, allowed_readers)


if __name__ == "__main__":
    unittest.main()
