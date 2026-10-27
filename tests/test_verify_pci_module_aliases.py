"""The PCI alias gate must reject a driver selection that lacks an ID claim."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/verify-pci-module-aliases.py"
AMD_ALIAS = "pci:v00001002d00007590sv00001EAEsd00008601bc03sc00i00"


class PciModuleAliasTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.aliases = Path(self.temp.name) / "modules.alias"
        self.aliases.write_text(
            "# candidate kernel aliases\n"
            "alias pci:v00001002d00007590sv*sd*bc*sc*i* amdgpu\n"
            "alias pci:v000010ECd00008168sv*sd*bc*sc*i* r8169\n"
        )

    def gate(self, *requests: str):
        command = [sys.executable, str(SCRIPT), "--alias-file", str(self.aliases)]
        for request in requests:
            command.extend(("--modalias", request))
        return subprocess.run(command, capture_output=True, text=True, check=False)

    def test_claimed_id_passes_and_wrong_driver_fails(self):
        self.assertEqual(self.gate(f"{AMD_ALIAS}=amdgpu").returncode, 0)
        wrong = self.gate(f"{AMD_ALIAS}=i915")
        self.assertEqual(wrong.returncode, 1)
        self.assertIn("no matching loadable-module alias", wrong.stdout)

    def test_duplicate_and_malformed_inventory_rejected(self):
        duplicate = self.gate(f"{AMD_ALIAS}=amdgpu", f"{AMD_ALIAS}=i915")
        self.assertEqual(duplicate.returncode, 1)
        self.assertIn("duplicate", duplicate.stderr)
        malformed = self.gate("pci:v00001002=amdgpu")
        self.assertEqual(malformed.returncode, 1)
        self.assertIn("invalid supplied PCI modalias", malformed.stderr)


if __name__ == "__main__":
    unittest.main()
