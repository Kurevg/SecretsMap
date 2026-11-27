# SPDX-License-Identifier: GPL-3.0-only
"""
Helpers for running the command tests in both modes (SPEC 3.13, test set 7).

The plain-folder mode and the encrypted mode (with the fast substitute cipher)
run the same test bodies. The mode is chosen by the MODE attribute of the
test class; the encrypted variants are created by encrypted_variant().
"""
import shutil
import tempfile
import unittest
from pathlib import Path
from typing import List

from catalogtool.protect.cipher import SubstituteCipher
from catalogtool.protect.container import encode_container
from catalogtool.protect.encrypted_store import EncryptedStore
from catalogtool.store import FolderStore


# The passphrase of the tests (fictional): long enough for the rules of 3.5
PASSPHRASE = "correct horse battery staple and more words"


def make_encrypted_file(path: Path, files=None, passphrase: str = PASSPHRASE) -> Path:
    """Create an encrypted catalog file with the given files."""
    cipher = SubstituteCipher()
    data = cipher.encrypt(encode_container(files or {}), passphrase)
    path.write_bytes(data)
    return path


def open_encrypted(path: Path, passphrase: str = PASSPHRASE) -> EncryptedStore:
    """Open an encrypted catalog file with the substitute cipher."""
    return EncryptedStore(
        path,
        cipher=SubstituteCipher(),
        passphrase_source=lambda: passphrase,
    )


class StoreModeTestCase(unittest.TestCase):
    """
    Base class of the tests that run in both modes.

    The tests use self.store (the store object) for the catalog and the
    helper methods of this class for the files of the catalog.
    """

    # "folder" (the plain-folder mode) or "encrypted"
    MODE = "folder"

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.catalog_dir = Path(self.temp_dir) / "catalog"
        self.catalog_dir.mkdir()
        self.store = self.create_store()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    # --- the store --------------------------------------------------------

    def create_store(self):
        """Create the store of the mode of the test class."""
        if self.MODE == "encrypted":
            self.catalog_path = Path(self.temp_dir) / "catalog.age"
            make_encrypted_file(self.catalog_path, {})
            return open_encrypted(self.catalog_path)
        self.catalog_path = self.catalog_dir
        return FolderStore(self.catalog_dir)

    def record_path(self, filename: str) -> Path:
        """
        The path of a record file on disk.
        In the plain-folder mode the record is a file of the catalog folder;
        in the encrypted mode every record lives inside the one catalog file.
        """
        if self.MODE == "encrypted":
            return self.catalog_path
        return self.catalog_dir / filename

    # --- helpers used by the tests ----------------------------------------

    def write_text(self, filename: str, content: str) -> None:
        """Write a file of the catalog (through the store) and commit."""
        self.store.write(filename, content)
        self.store.commit()

    def read_text(self, filename: str) -> str:
        """Read a file of the catalog."""
        return self.store.read(filename)

    def exists(self, filename: str) -> bool:
        """Check whether a file of the catalog exists."""
        return filename in self.store.names()

    def file_names(self) -> List[str]:
        """The sorted names of the record files of the catalog."""
        return sorted(self.store.names())

    def temp_files(self) -> List[str]:
        """The sorted names of the temporary files of the catalog directory."""
        directory = self.catalog_path.parent
        return sorted(p.name for p in directory.iterdir() if p.name.endswith(".tmp"))

    def catalog_files(self) -> List[str]:
        """The sorted names of the files of the catalog directory."""
        directory = self.catalog_path.parent
        return sorted(p.name for p in directory.iterdir())

    def record_names(self) -> List[str]:
        """The sorted names of the record files of the catalog."""
        return sorted(self.store.names())


def encrypted_variant(test_class):
    """Create the encrypted-mode variant of a test class."""
    new_class = type(
        test_class.__name__ + "Encrypted",
        (test_class,),
        {"MODE": "encrypted"},
    )
    # Register it in the test module (the caller's module)
    import sys
    frame = sys._getframe(1)
    caller_module = frame.f_globals.get("__name__")
    if caller_module:
        module = sys.modules.get(caller_module)
        if module:
            setattr(module, new_class.__name__, new_class)
    return new_class
