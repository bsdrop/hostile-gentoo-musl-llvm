"""Reject unsafe files before using a signed off-device recovery set."""

import importlib.util
import os
import tarfile
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "verify_offdevice_keyed_set", ROOT / "scripts/verify-offdevice-keyed-set.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class OffdeviceSetSafetyTests(unittest.TestCase):
    def test_catalog_generation_requires_an_independent_pin(self):
        with tempfile.TemporaryDirectory() as temporary:
            original = MODULE.CATALOG_PIN
            MODULE.CATALOG_PIN = Path(temporary) / "catalog.pin"
            try:
                with self.assertRaises(MODULE.SetError):
                    MODULE.catalog_pin(None)
                MODULE.CATALOG_PIN.write_text("a" * 64 + "\n")
                self.assertEqual(MODULE.catalog_pin(None), "a" * 64)
                with self.assertRaises(MODULE.SetError):
                    MODULE.catalog_pin("b" * 64)
                MODULE.CATALOG_PIN.unlink()
                (Path(temporary) / "target").write_text("a" * 64 + "\n")
                MODULE.CATALOG_PIN.symlink_to(Path(temporary) / "target")
                with self.assertRaises(MODULE.SetError):
                    MODULE.catalog_pin(None)
            finally:
                MODULE.CATALOG_PIN = original

    def test_signed_source_archive_rejects_link_even_with_expected_name(self):
        names = MODULE.SOURCE_LIST.read_text().splitlines()
        with tempfile.TemporaryDirectory() as temporary:
            archive_path = Path(temporary) / "SOURCE.tar"
            with tarfile.open(archive_path, "w", format=tarfile.USTAR_FORMAT) as archive:
                for index, name in enumerate(names):
                    member = tarfile.TarInfo(name)
                    member.mode = 0o644
                    member.uid = member.gid = member.mtime = 0
                    if index == 0:
                        member.type = tarfile.SYMTYPE
                        member.linkname = "../../outside"
                    archive.addfile(member)
            os.chmod(archive_path, 0o600)
            with self.assertRaises(MODULE.SetError):
                MODULE.check_source_archive(archive_path)

    def test_catalog_file_read_rejects_symlink(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            payload = directory / "real"
            payload.write_bytes(b"signed bytes")
            payload.chmod(0o600)
            (directory / "CATALOG.json").symlink_to(payload)
            with self.assertRaises(OSError):
                MODULE.bounded_file(directory, "CATALOG.json", 1024)


if __name__ == "__main__":
    unittest.main()
