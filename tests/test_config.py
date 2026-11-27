"""
Tests for config.py: .env parsing, catalog path resolution.
"""
import unittest
import tempfile
import os
from pathlib import Path

from catalogtool.config import parse_env_file, resolve_catalog_path, get_catalog_path, ConfigError


class TestParseEnvFile(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_parse_empty_file(self):
        env_path = Path(self.temp_dir) / ".env"
        env_path.write_text("")
        result = parse_env_file(env_path)
        self.assertEqual(result, {})

    def test_parse_basic(self):
        env_path = Path(self.temp_dir) / ".env"
        env_path.write_text("CATALOG_DIR=/path/to/catalog\n")
        result = parse_env_file(env_path)
        self.assertEqual(result, {"CATALOG_DIR": "/path/to/catalog"})

    def test_parse_with_quotes(self):
        env_path = Path(self.temp_dir) / ".env"
        env_path.write_text('CATALOG_DIR="/path/to/catalog"\n')
        result = parse_env_file(env_path)
        self.assertEqual(result, {"CATALOG_DIR": "/path/to/catalog"})

    def test_parse_with_single_quotes(self):
        env_path = Path(self.temp_dir) / ".env"
        env_path.write_text("CATALOG_DIR='/path/to/catalog'\n")
        result = parse_env_file(env_path)
        self.assertEqual(result, {"CATALOG_DIR": "/path/to/catalog"})

    def test_parse_with_spaces(self):
        env_path = Path(self.temp_dir) / ".env"
        env_path.write_text("CATALOG_DIR = /path/to/catalog\n")
        result = parse_env_file(env_path)
        self.assertEqual(result, {"CATALOG_DIR": "/path/to/catalog"})

    def test_parse_comments_and_empty_lines(self):
        env_path = Path(self.temp_dir) / ".env"
        env_path.write_text("# Comment\n\nCATALOG_DIR=/path\n# Another\n")
        result = parse_env_file(env_path)
        self.assertEqual(result, {"CATALOG_DIR": "/path"})

    def test_parse_multiple_vars(self):
        env_path = Path(self.temp_dir) / ".env"
        env_path.write_text("CATALOG_DIR=/path\nOTHER=value\n")
        result = parse_env_file(env_path)
        self.assertEqual(result, {"CATALOG_DIR": "/path", "OTHER": "value"})

    def test_parse_no_file(self):
        env_path = Path(self.temp_dir) / "nonexistent.env"
        result = parse_env_file(env_path)
        self.assertEqual(result, {})

    def test_parse_malformed_line(self):
        env_path = Path(self.temp_dir) / ".env"
        env_path.write_text("MALFORMED_LINE\nCATALOG_DIR=/path\n")
        result = parse_env_file(env_path)
        self.assertEqual(result, {"CATALOG_DIR": "/path"})


class TestResolveCatalogPath(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.catalog_dir = Path(self.temp_dir) / "catalog"
        self.catalog_dir.mkdir()
        self.script_dir = Path(self.temp_dir) / "scripts"
        self.script_dir.mkdir()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_priority_catalog_arg(self):
        # --catalog argument has highest priority
        other_dir = Path(self.temp_dir) / "other_catalog"
        other_dir.mkdir()
        result = resolve_catalog_path(catalog_arg=str(other_dir), script_dir=self.script_dir)
        self.assertEqual(result, other_dir.resolve())

    def test_priority_env_var_over_env_file(self):
        # CATALOG_DIR env var has priority over .env file
        env_file = self.script_dir / ".env"
        env_file.write_text(f"CATALOG_DIR={self.catalog_dir}\n")
        other_dir = Path(self.temp_dir) / "other_catalog"
        other_dir.mkdir()
        old_env = os.environ.get("CATALOG_DIR")
        os.environ["CATALOG_DIR"] = str(other_dir)
        try:
            result = resolve_catalog_path(script_dir=self.script_dir)
            self.assertEqual(result, other_dir.resolve())
        finally:
            if old_env is not None:
                os.environ["CATALOG_DIR"] = old_env
            else:
                del os.environ["CATALOG_DIR"]

    def test_priority_env_file(self):
        # .env file used when no arg or env var
        env_file = self.script_dir / ".env"
        env_file.write_text(f"CATALOG_DIR={self.catalog_dir}\n")
        result = resolve_catalog_path(script_dir=self.script_dir)
        self.assertEqual(result, self.catalog_dir.resolve())

    def test_nonexistent_directory_arg(self):
        with self.assertRaises(ConfigError) as cm:
            resolve_catalog_path(catalog_arg="/nonexistent/path", script_dir=self.script_dir)
        self.assertIn("does not exist", str(cm.exception))

    def test_nonexistent_directory_env_var(self):
        old_env = os.environ.get("CATALOG_DIR")
        os.environ["CATALOG_DIR"] = "/nonexistent/path"
        try:
            with self.assertRaises(ConfigError) as cm:
                resolve_catalog_path(script_dir=self.script_dir)
            self.assertIn("does not exist", str(cm.exception))
        finally:
            if old_env is not None:
                os.environ["CATALOG_DIR"] = old_env
            else:
                del os.environ["CATALOG_DIR"]

    def test_nonexistent_directory_env_file(self):
        env_file = self.script_dir / ".env"
        env_file.write_text("CATALOG_DIR=/nonexistent/path\n")
        with self.assertRaises(ConfigError) as cm:
            resolve_catalog_path(script_dir=self.script_dir)
        self.assertIn("does not exist", str(cm.exception))

    def test_a_file_path_is_accepted(self):
        """
        Stage 2 (3.4): the catalog path may be a folder (plain-folder mode)
        or a file (encrypted mode). A file is therefore not an error.
        """
        file_path = Path(self.temp_dir) / "catalog.age"
        file_path.write_text("test")
        result = resolve_catalog_path(catalog_arg=str(file_path), script_dir=self.script_dir)
        self.assertEqual(result, file_path.resolve())

    def test_a_nonexistent_file_path_is_an_error(self):
        """A path that does not exist is still an error."""
        with self.assertRaises(ConfigError) as cm:
            resolve_catalog_path(
                catalog_arg=str(Path(self.temp_dir) / "missing.age"),
                script_dir=self.script_dir)
        self.assertIn("does not exist", str(cm.exception))

    def test_no_source_raises_error(self):
        with self.assertRaises(ConfigError) as cm:
            resolve_catalog_path(script_dir=Path("/nonexistent/scripts"))
        self.assertIn("not specified", str(cm.exception))

    def test_expand_user(self):
        # Test that ~ is expanded - Path.expanduser() uses actual home dir
        # On Windows this may fail due to permissions, so use a try/except
        import os
        home = Path.home()
        test_name = "test_catalog_expand_user"
        test_path = home / test_name
        try:
            test_path.mkdir(exist_ok=True)
            result = resolve_catalog_path(catalog_arg=f"~/{test_name}", script_dir=self.script_dir)
            self.assertTrue(result.is_absolute())
            self.assertEqual(result.name, test_name)
        except PermissionError:
            # Skip test if no permission in home dir
            self.skipTest("No permission to create directory in home")
        finally:
            import shutil
            shutil.rmtree(test_path, ignore_errors=True)


class TestGetCatalogPath(unittest.TestCase):
    def test_get_catalog_path_wrapper(self):
        temp_dir = tempfile.mkdtemp()
        catalog_dir = Path(temp_dir) / "catalog"
        catalog_dir.mkdir()
        try:
            result = get_catalog_path(catalog_arg=str(catalog_dir))
            self.assertEqual(result, catalog_dir.resolve())
        finally:
            import shutil
            shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()