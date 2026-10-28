"""A/B mutations must read the standard UEFI Secure Boot variables exactly."""

import re
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCES = [ROOT / "scripts/uki-abctl.sh", ROOT / "scripts/publish-uki-slot.sh"]
FUNCTIONS = [re.search(r"^efi_flag\(\) \{\n.*?^\}", path.read_text(),
                       re.MULTILINE | re.DOTALL) for path in SOURCES]
ENFORCED = [re.search(r"^efi_enforced\(\) \{\n.*?^\}", path.read_text(),
                      re.MULTILINE | re.DOTALL) for path in SOURCES]
GLOBAL_GUID = "8be4df61-93ca-11d2-aa0d-00e098032b8c"


class ExactEfiFlagTests(unittest.TestCase):
    def check(self, root: Path, name: str, expected: str) -> list[int]:
        results = []
        for function in FUNCTIONS:
            self.assertIsNotNone(function)
            command = ("set -euo pipefail\n" + function.group() + "\n"
                       f"efi_flag {shlex.quote(name)} {shlex.quote(expected)} "
                       f"{shlex.quote(str(root))}\n")
            results.append(subprocess.run(["bash", "-c", command],
                                          capture_output=True, text=True,
                                          check=False).returncode)
        return results

    def check_enforced(self, root: Path) -> list[int]:
        results = []
        for flag, gate in zip(FUNCTIONS, ENFORCED):
            self.assertIsNotNone(flag)
            self.assertIsNotNone(gate)
            command = ("set -euo pipefail\n" + flag.group() + "\n" + gate.group() + "\n"
                       f"efi_enforced {shlex.quote(str(root))}\n")
            results.append(subprocess.run(["bash", "-c", command],
                                          capture_output=True, text=True,
                                          check=False).returncode)
        return results

    def test_both_mutators_use_same_exact_variable_gate(self):
        self.assertTrue(all(function is not None for function in FUNCTIONS))
        self.assertEqual(FUNCTIONS[0].group(), FUNCTIONS[1].group())
        self.assertTrue(all(function is not None for function in ENFORCED))
        self.assertEqual(ENFORCED[0].group(), ENFORCED[1].group())

    def test_standard_secureboot_and_setupmode_values_are_accepted(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / f"SecureBoot-{GLOBAL_GUID}").write_bytes(b"\x06\0\0\0\x01")
            (root / f"SetupMode-{GLOBAL_GUID}").write_bytes(b"\x06\0\0\0\0")
            (root / "SecureBoot-aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa").write_bytes(
                b"\x06\0\0\0\0")
            self.assertEqual(self.check(root, "SecureBoot", "1"), [0, 0])
            self.assertEqual(self.check(root, "SetupMode", "0"), [0, 0])
            self.assertEqual(self.check_enforced(root), [0, 0])
            audit = root / f"AuditMode-{GLOBAL_GUID}"
            audit.write_bytes(b"\x06\0\0\0\0")
            self.assertEqual(self.check_enforced(root), [0, 0])
            audit.write_bytes(b"\x06\0\0\0\x01")
            self.assertEqual(self.check_enforced(root), [1, 1])
            audit.write_bytes(b"\x07\0\0\0\0")
            self.assertEqual(self.check_enforced(root), [1, 1])

    def test_spoofed_guid_or_malformed_variable_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            standard = root / f"SecureBoot-{GLOBAL_GUID}"
            impostor = root / "SecureBoot-aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
            impostor.write_bytes(b"\x06\0\0\0\x01")
            self.assertEqual(self.check(root, "SecureBoot", "1"), [1, 1])
            for bad in (b"\x06\0\0\0\0", b"\x07\0\0\0\x01",
                        b"\x06\0\0\0", b"\x06\0\0\0\x01\0"):
                with self.subTest(bad=bad):
                    standard.write_bytes(bad)
                    self.assertEqual(self.check(root, "SecureBoot", "1"), [1, 1])
            standard.unlink()
            standard.symlink_to(impostor)
            self.assertEqual(self.check(root, "SecureBoot", "1"), [1, 1])
            self.assertEqual(self.check(root, "AuditMode", "1"), [1, 1])
            self.assertEqual(self.check(root, "SecureBoot", "2"), [1, 1])


if __name__ == "__main__":
    unittest.main()
