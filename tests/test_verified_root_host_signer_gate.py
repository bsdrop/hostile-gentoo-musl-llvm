"""The VM B signer must require a host root audit before reading export inputs."""

import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SIGNER = ROOT / "scripts/build-exported-uki.sh"


class VerifiedRootHostSignerGateTests(unittest.TestCase):
    def run_signer(self, *args):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "unsigned.efi"
            result = subprocess.run(
                ["bash", str(SIGNER), "--export-dir", str(Path(directory) / "missing"),
                 "--output", str(output), *args], capture_output=True, text=True)
            self.assertFalse(output.exists())
            return result

    def test_b_profile_requires_all_audit_inputs(self):
        base = ("--root-fs", "btrfs", "--root-subvol", "@restored",
                "--verified-root-service-v2-trial")
        complete = ("--root-audit-bundle", "/missing/bundle",
                    "--audit-fuse2fs", "/missing/fuse2fs",
                    "--audit-fsverity", "/missing/fsverity",
                    "--audit-fsverity-library", "/missing/libfsverity.so")
        for count in range(0, len(complete), 2):
            with self.subTest(count=count):
                result = self.run_signer(*base, *complete[:count])
                self.assertEqual(result.returncode, 2)
                self.assertIn("requires the complete sealed host root audit", result.stderr)

    def test_audit_options_are_rejected_for_other_profiles(self):
        for profile in ((), ("--root-fs", "btrfs", "--root-subvol", "@restored",
                             "--verified-root-service-trial")):
            with self.subTest(profile=profile):
                result = self.run_signer(*profile, "--root-audit-bundle", "/missing")
                self.assertEqual(result.returncode, 2)
                self.assertIn("only to a reviewed VM or physical service trial", result.stderr)


if __name__ == "__main__":
    unittest.main()
