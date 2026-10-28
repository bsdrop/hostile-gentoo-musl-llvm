"""The OVMF trust gate must bind each variable name to one exact UEFI GUID."""

import os
import re
import subprocess
import unittest
from pathlib import Path


SOURCE = Path(__file__).resolve().parents[1] / "scripts/verify-secureboot-vars.sh"
BLOCK = re.search(r"^inspection_block\(\) \{\n.*?^\}", SOURCE.read_text(),
                  re.MULTILINE | re.DOTALL)


class SecureBootVariableIdentityTests(unittest.TestCase):
    def check(self, name: str, guid: str, inspection: str) -> subprocess.CompletedProcess[str]:
        self.assertIsNotNone(BLOCK)
        script = ("set -euo pipefail\n" + BLOCK.group() + "\n"
                  f'inspection_block {name} {guid} "$INSPECTION" >/dev/null\n')
        return subprocess.run(["bash", "-c", script], text=True, capture_output=True,
                              env=os.environ | {"INSPECTION": inspection}, check=False)

    def test_exact_standard_variable_guid_passes(self):
        for name, guid in (("PK", "guid:EfiGlobalVariable"),
                           ("KEK", "guid:EfiGlobalVariable"),
                           ("db", "guid:EfiImageSecurityDatabase"),
                           ("dbx", "guid:EfiImageSecurityDatabase"),
                           ("SecureBootEnable", "guid:EfiSecureBootEnableDisable"),
                           ("CustomMode", "guid:EfiCustomModeEnable")):
            with self.subTest(name=name):
                self.assertEqual(self.check(name, guid,
                                 f"name={name} guid={guid} size=1\n  bool: off\n").returncode, 0)

    def test_wrong_guid_or_duplicate_name_fails(self):
        correct = "name=db guid=guid:EfiImageSecurityDatabase size=1\n  siglist type=x\n"
        for inspection in ("name=db guid=guid:EfiGlobalVariable size=1\n",
                           correct + "\nname=db guid=guid:EfiGlobalVariable size=1\n",
                           correct + "\nname=db guid=guid:EfiImageSecurityDatabase size=1\n"):
            with self.subTest(inspection=inspection):
                self.assertNotEqual(self.check("db", "guid:EfiImageSecurityDatabase",
                                               inspection).returncode, 0)


if __name__ == "__main__":
    unittest.main()
