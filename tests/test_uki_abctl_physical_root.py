"""Physical A/B boot mutation requires a live verified root and encrypted store."""

import re
import shlex
import subprocess
import unittest
from pathlib import Path


SOURCE = Path(__file__).resolve().parents[1] / "scripts/uki-abctl.sh"
PUBLISH_SOURCE = Path(__file__).resolve().parents[1] / "scripts/publish-uki-slot.sh"
PHYSICAL = [re.search(r"^physical_root_active\(\) \{\n.*?^\}", path.read_text(),
                      re.MULTILINE | re.DOTALL) for path in (SOURCE, PUBLISH_SOURCE)]
HASH = "e35b193c9e0ec37b100f2634da56b717a591057f159eff032628b116a4656e3c"
STATUS = ("type: VERITY\nstatus: verified\nmode: readonly\n"
          "hash name: sha256\nhash type: 1\ndata block: 4096\n"
          f"hash block: 4096\nhash offset: 0\nroot hash: {HASH}")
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
    def test_boot_control_and_publication_use_the_same_root_gate(self):
        self.assertTrue(all(function is not None for function in PHYSICAL))
        self.assertEqual(PHYSICAL[0].group(), PHYSICAL[1].group())

    def check(self, **overrides: str) -> list[subprocess.CompletedProcess[str]]:
        values = DEFAULTS | overrides
        setup = "\n".join(f"{key}={shlex.quote(value)}" for key, value in values.items())
        results = []
        for function in PHYSICAL:
            self.assertIsNotNone(function)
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
{function.group()}
physical_root_active {HASH}
"""
            results.append(subprocess.run(["bash", "-c", script], text=True,
                                          capture_output=True, check=False))
        return results

    def test_verified_root_and_encrypted_store_pass(self):
        for result in self.check():
            self.assertEqual(result.returncode, 0)

    def test_unverified_root_or_mismatched_hash_fails(self):
        for override in (
                {"TEST_ROOT_SOURCE": "/dev/mapper/cryptroot"},
                {"TEST_ROOT_FSTYPE": "btrfs"},
                {"TEST_ROOT_OPTIONS": "rw,norecovery"},
                {"TEST_ROOT_OPTIONS": "ro"},
                {"TEST_VERITY_STATUS": STATUS.replace(HASH, "0" * 64)},
                {"TEST_VERITY_STATUS": STATUS + f"\nroot hash: {HASH}"},
                {"TEST_VERITY_STATUS": STATUS.replace("verified", "corrupt")},
                {"TEST_VERITY_STATUS": STATUS.replace("hash name: sha256",
                                                      "hash name: sha1")},
                {"TEST_VERITY_STATUS": STATUS.replace("data block: 4096",
                                                      "data block: 1024")},
        ):
            with self.subTest(override=override):
                for result in self.check(**override):
                    self.assertNotEqual(result.returncode, 0)

    def test_untrusted_store_or_inactive_luks_fails(self):
        for override in (
                {"TEST_STORE_SOURCE": "/dev/other"},
                {"TEST_STORE_FSTYPE": "ext4"},
                {"TEST_STORE_OPTIONS": "rw,nosuid,nodev,noexec"},
                {"TEST_STORE_OPTIONS": "ro,nosuid,nodev"},
                {"TEST_CRYPT": "0"},
        ):
            with self.subTest(override=override):
                for result in self.check(**override):
                    self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
