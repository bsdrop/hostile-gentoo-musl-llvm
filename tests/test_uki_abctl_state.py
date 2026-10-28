"""UEFI entry ambiguity must never reach the A/B BootNext mutation."""

import re
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path


SOURCE = Path(__file__).resolve().parents[1] / "scripts/uki-abctl.sh"
PUBLISH_SOURCE = Path(__file__).resolve().parents[1] / "scripts/publish-uki-slot.sh"
FUNCTION = re.search(r"^entry_matches\(\) \{\n.*?^\}", SOURCE.read_text(),
                     re.MULTILINE | re.DOTALL)
ORDER_FUNCTION = re.search(r"^parse_unique_order\(\) \{\n.*?^\}",
                           SOURCE.read_text(), re.MULTILINE | re.DOTALL)
PUBLISH_ORDER_FUNCTION = re.search(r"^parse_unique_order\(\) \{\n.*?^\}",
                                   PUBLISH_SOURCE.read_text(), re.MULTILINE | re.DOTALL)
PUBLISH_FUNCTION = re.search(r"^entry_matches\(\) \{\n.*?^\}",
                             PUBLISH_SOURCE.read_text(), re.MULTILINE | re.DOTALL)
FALLBACK = re.search(r"^trial_fallback_ok\(\) \{\n.*?^\}", SOURCE.read_text(),
                     re.MULTILINE | re.DOTALL)
UNIQUE = re.search(r"^unique_esp_partuuid\(\) \{\n.*?^\}", SOURCE.read_text(),
                   re.MULTILINE | re.DOTALL)
PUBLISH_UNIQUE = re.search(r"^unique_esp_partuuid\(\) \{\n.*?^\}",
                           PUBLISH_SOURCE.read_text(), re.MULTILINE | re.DOTALL)
GUID = "12345678-1234-1234-1234-123456789abc"
ENTRY = f"Boot0007* Gentoo A HD(1,GPT,{GUID},0x800,0x100000)/\\EFI\\Gentoo\\A.efi"


class UkiAbStateTests(unittest.TestCase):
    def test_boot_order_ids_are_complete_and_unique(self):
        self.assertIsNotNone(ORDER_FUNCTION)
        self.assertIsNotNone(PUBLISH_ORDER_FUNCTION)
        self.assertEqual(ORDER_FUNCTION.group(), PUBLISH_ORDER_FUNCTION.group())

        def check(value: str, function: re.Match[str]) -> subprocess.CompletedProcess[str]:
            command = ("set -euo pipefail\n" + function.group() + "\n"
                       f"parse_unique_order {shlex.quote(value)}\n"
                       "printf '%s ' \"${ids[@]}\"\n")
            return subprocess.run(["bash", "-c", command], capture_output=True,
                                  text=True, check=False)

        for function in (ORDER_FUNCTION, PUBLISH_ORDER_FUNCTION):
            self.assertEqual(check("0004,0005,0006", function).stdout, "0004 0005 0006 ")
            for malformed in ("", "0004,0005,0004", "0004,0005,", "0004,,0005",
                              "0004,ZZZZ", "0004,0005\nBootOrder: 0006"):
                with self.subTest(malformed=malformed):
                    self.assertNotEqual(check(malformed, function).returncode, 0)

    def test_esp_partuuid_must_be_unique_and_mounted_device(self):
        self.assertIsNotNone(UNIQUE)
        self.assertIsNotNone(PUBLISH_UNIQUE)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            blocks = root / "class/block"
            blocks.mkdir(parents=True)
            first = blocks / "disk1p1"
            first.mkdir()
            (first / "uevent").write_text(f"DEVTYPE=partition\nPARTUUID={GUID}\n")
            (first / "dev").write_text("259:1\n")

            def check(device: str, function: re.Match[str]) -> int:
                command = ("set -euo pipefail\n" + function.group() + "\n"
                           f"unique_esp_partuuid {shlex.quote(str(root))} "
                           f"{shlex.quote(GUID)} {shlex.quote(device)}\n")
                return subprocess.run(["bash", "-c", command], capture_output=True,
                                      text=True, check=False).returncode

            for function in (UNIQUE, PUBLISH_UNIQUE):
                self.assertEqual(check("259:1", function), 0)
                self.assertNotEqual(check("259:2", function), 0)
            second = blocks / "disk2p1"
            second.mkdir()
            (second / "uevent").write_text(f"DEVTYPE=partition\nPARTUUID={GUID.upper()}\n")
            (second / "dev").write_text("259:2\n")
            for function in (UNIQUE, PUBLISH_UNIQUE):
                self.assertNotEqual(check("259:1", function), 0)

    def test_trial_requires_known_good_fallback(self):
        self.assertIsNotNone(FALLBACK)
        for action, fallback, known, expected in (
                ("trial", "candidate", "known", 1),
                ("trial", "known", "known", 0),
                ("rollback", "candidate", "known", 0)):
            with self.subTest(action=action, fallback=fallback):
                script = ("set -euo pipefail\n" + FALLBACK.group() + "\n"
                          f"trial_fallback_ok {action} {fallback} {known}\n")
                result = subprocess.run(["bash", "-c", script], capture_output=True,
                                        text=True, check=False)
                self.assertEqual(result.returncode, expected)

    def check_entry(self, state: str, function: re.Match[str]) -> subprocess.CompletedProcess[str]:
        self.assertIsNotNone(function, "entry_matches function is unavailable")
        command = (f"set -euo pipefail\nstate={shlex.quote(state)}\n"
                   f"esp_guid={shlex.quote(GUID)}\n"
                   "esp_part_no=1\nesp_start_lba=2048\nesp_size_lba=1048576\n"
                   "esp_start_hex=0x800\nesp_size_hex=0x100000\n"
                   f"{function.group()}\n"
                   "entry_matches 0007 A\n")
        return subprocess.run(["bash", "-c", command], capture_output=True,
                              text=True, check=False)

    def test_one_active_entry_for_reviewed_esp_is_accepted(self):
        for function in (FUNCTION, PUBLISH_FUNCTION):
            self.assertEqual(self.check_entry(ENTRY, function).returncode, 0)

    def test_file_wrapped_path_for_reviewed_esp_is_accepted(self):
        wrapped = ENTRY.replace("/\\EFI\\Gentoo\\A.efi",
                                "/File(\\EFI\\Gentoo\\A.efi)")
        for function in (FUNCTION, PUBLISH_FUNCTION):
            self.assertEqual(self.check_entry(wrapped, function).returncode, 0)
            self.assertNotEqual(self.check_entry(wrapped + "junk", function).returncode, 0)
            self.assertNotEqual(self.check_entry(wrapped.replace("0x800", "0x900"),
                                                 function).returncode, 0)

    def test_duplicate_boot_id_is_rejected_even_if_one_path_is_correct(self):
        state = ENTRY + "\n" + ENTRY.replace("Gentoo A", "Duplicate Gentoo A")
        for function in (FUNCTION, PUBLISH_FUNCTION):
            result = self.check_entry(state, function)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("missing or duplicated", result.stderr)

    def test_two_gpt_device_paths_are_rejected(self):
        state = ENTRY.replace("/\\EFI", f"/HD(1,GPT,{GUID},0x800,0x100000)/\\EFI")
        for function in (FUNCTION, PUBLISH_FUNCTION):
            result = self.check_entry(state, function)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("ambiguous device path", result.stderr)

    def test_wrong_gpt_partition_geometry_is_rejected(self):
        for altered in (ENTRY.replace("0x800", "0x900"),
                        ENTRY.replace("0x100000", "0x200000"),
                        ENTRY.replace("HD(1,", "HD(2,")):
            with self.subTest(altered=altered):
                for function in (FUNCTION, PUBLISH_FUNCTION):
                    self.assertNotEqual(self.check_entry(altered, function).returncode, 0)


if __name__ == "__main__":
    unittest.main()
