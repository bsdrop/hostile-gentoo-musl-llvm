"""WHENCE/license binding must fail on drift, duplicate files and wrong drivers."""

import hashlib
import importlib.util
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location(
    "verify_firmware_license", ROOT / "scripts/verify-firmware-license.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class LicenseGateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.whence = root / "WHENCE"
        self.manifest = root / "paths"
        self.license = root / "LICENSE.amdgpu"
        self.license.write_bytes(b"reviewed license text\n")
        self.digest = hashlib.sha256(self.license.read_bytes()).hexdigest()
        self.manifest.write_text("# reviewed GPU\namdgpu/a.bin\namdgpu/b.bin\n")
        self.whence.write_text(
            "----------\nDriver: amdgpu - AMD Radeon\n"
            "File: amdgpu/a.bin\nFile: amdgpu/b.bin\n"
            "Licence: Redistributable. See LICENSE.amdgpu for details.\n"
            "SPDX-License-Identifier: LicenseRef-LICENSE.amdgpu\n"
            "----------\nDriver: other - unrelated\nFile: other/c.bin\n")

    def check(self):
        return module.verify(self.whence, self.manifest, self.license,
                             "amdgpu", "LICENSE.amdgpu", self.digest)

    def test_valid_exact_mapping(self):
        self.assertEqual(self.check(), 2)

    def test_missing_or_duplicate_file_is_rejected(self):
        original = self.whence.read_text()
        self.whence.write_text(original.replace(
            "File: amdgpu/b.bin\n", ""))
        with self.assertRaisesRegex(ValueError, "amdgpu/b.bin"):
            self.check()
        self.whence.write_text(original.replace(
            "File: amdgpu/a.bin\n", "File: amdgpu/a.bin\nFile: amdgpu/a.bin\n"))
        with self.assertRaisesRegex(ValueError, "amdgpu/a.bin"):
            self.check()

    def test_wrong_driver_or_license_is_rejected(self):
        original = self.whence.read_text()
        self.whence.write_text(original.replace(
            "Driver: amdgpu", "Driver: other"))
        with self.assertRaisesRegex(ValueError, "amdgpu/a.bin"):
            self.check()
        self.whence.write_text(original.replace(
            "LICENSE.amdgpu", "LICENSE.changed"))
        with self.assertRaisesRegex(ValueError, "license markers changed"):
            self.check()

    def test_changed_license_bytes_are_rejected(self):
        self.license.write_bytes(b"new license text\n")
        with self.assertRaisesRegex(ValueError, "SHA-256 changed"):
            self.check()

    def test_unsafe_manifest_is_rejected(self):
        self.manifest.write_text("amdgpu/a.bin\n../escape.bin\n")
        with self.assertRaisesRegex(ValueError, "unsafe firmware path"):
            self.check()
        self.manifest.write_text("amdgpu//a.bin\n")
        with self.assertRaisesRegex(ValueError, "unsafe firmware path"):
            self.check()


if __name__ == "__main__":
    unittest.main()
