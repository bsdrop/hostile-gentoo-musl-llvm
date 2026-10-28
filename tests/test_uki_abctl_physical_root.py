"""Physical A/B boot mutation requires a live verified root and encrypted store."""

import re
import shlex
import subprocess
import unittest
from pathlib import Path


SOURCE = Path(__file__).resolve().parents[1] / "scripts/uki-abctl.sh"
PHYSICAL = re.search(r"^physical_root_active\(\) \{\n.*?^\}", SOURCE.read_text(),
                     re.MULTILINE | re.DOTALL)
HASH = "e35b193c9e0ec37b100f2634da56b717a591057f159eff032628b116a4656e3c"
STATUS = f"type: VERITY\nstatus: verified\nmode: readonly\nroot hash: {HASH}"
DEFAULTS = {
    "TEST_ROOT_SOURCE": "/dev/mapper/gentooshit-physical-verified-root",
    "TEST_ROOT_FSTYPE": "ext4",
    "TEST_ROOT_OPTIONS": "ro,norecovery,relatime",
    "TEST_STORE_SOURCE": "/dev/mapper/cryptroot",
    "TEST_STORE_FSTYPE": "btrfs",
    "TEST_STORE_OPTIONS": "ro,nosuid,nodev,noexec,relatime",
    "TEST_VERITY_STATUS": STATUS,
    "TEST_CRYPT": "1",
}


class PhysicalRootGateTests(unittest.TestCase):
    def check(self, **overrides: str) -> subprocess.CompletedProcess[str]:
        self.assertIsNotNone(PHYSICAL)
        values = DEFAULTS | overrides
        setup = "\n".join(f"{key}={shlex.quote(value)}" for key, value in values.items())
        script = f"""set -euo pipefail
{setup}
findmnt() {{
  case "$2:$3" in
    SOURCE:/) printf '%s\\n' "$TEST_ROOT_SOURCE" ;;
    FSTYPE:/) printf '%s\\n' "$TEST_ROOT_FSTYPE" ;;
    OPTIONS:/) printf '%s\\n' "$TEST_ROOT_OPTIONS" ;;
    SOURCE:/run/gentooshit-physical-verity-store) printf '%s\\n' "$TEST_STORE_SOURCE" ;;
    FSTYPE:/run/gentooshit-physical-verity-store) printf '%s\\n' "$TEST_STORE_FSTYPE" ;;
    OPTIONS:/run/gentooshit-physical-verity-store) printf '%s\\n' "$TEST_STORE_OPTIONS" ;;
    *) return 1 ;;
  esac
}}
readlink() {{ [[ $1 == -f ]] && printf '%s\\n' "$2"; }}
veritysetup() {{ [[ $1 == status ]] && printf '%s\\n' "$TEST_VERITY_STATUS"; }}
cryptsetup() {{ [[ $1 == status && $2 == cryptroot && $TEST_CRYPT == 1 ]]; }}
{PHYSICAL.group()}
physical_root_active {HASH}
"""
        return subprocess.run(["bash", "-c", script], text=True, capture_output=True,
                              check=False)

    def test_verified_root_and_encrypted_store_pass(self):
        self.assertEqual(self.check().returncode, 0)

    def test_unverified_root_or_mismatched_hash_fails(self):
        for override in (
                {"TEST_ROOT_SOURCE": "/dev/mapper/cryptroot"},
                {"TEST_ROOT_FSTYPE": "btrfs"},
                {"TEST_ROOT_OPTIONS": "rw,norecovery"},
                {"TEST_ROOT_OPTIONS": "ro"},
                {"TEST_VERITY_STATUS": STATUS.replace(HASH, "0" * 64)},
                {"TEST_VERITY_STATUS": STATUS + f"\nroot hash: {HASH}"},
                {"TEST_VERITY_STATUS": STATUS.replace("verified", "corrupt")},
        ):
            with self.subTest(override=override):
                self.assertNotEqual(self.check(**override).returncode, 0)

    def test_untrusted_store_or_inactive_luks_fails(self):
        for override in (
                {"TEST_STORE_SOURCE": "/dev/other"},
                {"TEST_STORE_FSTYPE": "ext4"},
                {"TEST_STORE_OPTIONS": "rw,nosuid,nodev,noexec"},
                {"TEST_STORE_OPTIONS": "ro,nosuid,nodev"},
                {"TEST_CRYPT": "0"},
        ):
            with self.subTest(override=override):
                self.assertNotEqual(self.check(**override).returncode, 0)


if __name__ == "__main__":
    unittest.main()
