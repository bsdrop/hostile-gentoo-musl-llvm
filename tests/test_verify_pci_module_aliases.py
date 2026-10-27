"""The PCI alias gate must reject a driver selection that lacks an ID claim."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/verify-pci-module-aliases.py"
AMD_ALIAS = "pci:v00001002d00007590sv00001EAEsd00008601bc03sc00i00"
NVME_ALIAS = "pci:v00008086d0000F1A5sv00008086sd00003900bc01sc08i02"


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
        self.builtin = Path(self.temp.name) / "modules.builtin.modinfo"
        self.builtin.write_bytes(
            b"nvme.description=Non-Volatile Memory Express\0"
            b"nvme.alias=pci:v*d*sv*sd*bc01sc08i02*\0"
            b"xhci_pci.alias=pci:v*d*sv*sd*bc0Csc03i30*\0"
        )

    def gate(self, *requests: str):
        command = [sys.executable, str(SCRIPT), "--alias-file", str(self.aliases)]
        for request in requests:
            command.extend(("--modalias", request))
        return subprocess.run(command, capture_output=True, text=True, check=False)

    def test_claimed_id_passes_and_wrong_driver_fails(self):
        claimed = self.gate(f"{AMD_ALIAS}=amdgpu")
        self.assertEqual(claimed.returncode, 0)
        self.assertIn("claim=exact-device-id", claimed.stdout)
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

    def test_wildcard_device_claim_is_visible(self):
        self.aliases.write_text("alias pci:v00001002d*sv*sd*bc03sc00i00* amdgpu\n")
        result = self.gate(f"{AMD_ALIAS}=amdgpu")
        self.assertEqual(result.returncode, 0)
        self.assertIn("claim=wildcard-device-id", result.stdout)

    def test_built_in_storage_claim_and_mixed_requests(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--alias-file", str(self.aliases),
             "--builtin-modinfo", str(self.builtin),
             "--modalias", f"{AMD_ALIAS}=amdgpu",
             "--builtin-modalias", f"{NVME_ALIAS}=nvme"],
            capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("matching loadable-module PCI alias", result.stdout)
        self.assertIn("matching built-in-driver PCI alias", result.stdout)
        self.assertIn("claim=wildcard-device-id", result.stdout)

    def test_built_in_wrong_driver_and_malformed_metadata_fail(self):
        command = [sys.executable, str(SCRIPT), "--builtin-modinfo", str(self.builtin),
                   "--builtin-modalias", f"{NVME_ALIAS}=ahci"]
        wrong = subprocess.run(command, capture_output=True, text=True, check=False)
        self.assertEqual(wrong.returncode, 1)
        self.assertIn("no matching built-in-driver alias", wrong.stdout)
        self.builtin.write_bytes(b"nvme.alias=pci:v*d*sv*sd*bc01sc08i02*")
        malformed = subprocess.run(command, capture_output=True, text=True, check=False)
        self.assertEqual(malformed.returncode, 1)
        self.assertIn("NUL-terminated", malformed.stderr)

    def test_built_in_request_requires_candidate_metadata(self):
        missing = subprocess.run(
            [sys.executable, str(SCRIPT), "--builtin-modalias", f"{NVME_ALIAS}=nvme"],
            capture_output=True, text=True, check=False)
        self.assertEqual(missing.returncode, 2)
        self.assertIn("--builtin-modinfo is required", missing.stderr)

    def test_mixed_alias_files_must_share_candidate_directory(self):
        other = Path(self.temp.name) / "other-release"
        other.mkdir()
        relocated = other / "modules.builtin.modinfo"
        relocated.write_bytes(self.builtin.read_bytes())
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--alias-file", str(self.aliases),
             "--builtin-modinfo", str(relocated),
             "--modalias", f"{AMD_ALIAS}=amdgpu",
             "--builtin-modalias", f"{NVME_ALIAS}=nvme"],
            capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 2)
        self.assertIn("same kernel directory", result.stderr)

    def test_malformed_built_in_pci_field_fails_closed(self):
        with self.builtin.open("ab") as output:
            output.write(b"bad.alias=pci:BROKEN:FIELD\0")
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--builtin-modinfo", str(self.builtin),
             "--builtin-modalias", f"{NVME_ALIAS}=nvme"],
            capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 1)
        self.assertIn("malformed PCI alias", result.stderr)


if __name__ == "__main__":
    unittest.main()
