"""The root bundle must name the exact signed home generation."""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parent.parent / "scripts/verify-recovery-pair.py"


class RecoveryPairTests(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.base = Path(self.work.name)
        self.root = self.base / "root"
        self.home = self.base / "home"
        self.root.mkdir()
        self.home.mkdir()
        self.key = self.base / "signer.pem"
        self.public = self.base / "trusted.pub.pem"
        self.root_profile = self.base / "root.files"
        self.home_profile = self.base / "home.files"
        self.root_profile.write_text("root.bin\nROOT-METADATA.txt\n")
        self.home_profile.write_text("home.bin\n")
        subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519",
                        "-out", str(self.key)], check=True, capture_output=True)
        subprocess.run(["openssl", "pkey", "-in", str(self.key), "-pubout",
                        "-out", str(self.public)], check=True, capture_output=True)
        (self.home / "home.bin").write_bytes(b"home generation A\n")
        self.sign(self.home, ["home.bin"])
        self.home_manifest_digest = hashlib.sha256((self.home / "SHA256SUMS").read_bytes()).hexdigest()
        (self.root / "root.bin").write_bytes(b"root generation A\n")
        self.write_root_metadata(self.home_manifest_digest)
        self.sign(self.root, ["root.bin", "ROOT-METADATA.txt"])

    def write_root_metadata(self, digest, duplicate=False):
        line = f"Paired separately signed home SHA256SUMS: {digest}\n"
        (self.root / "ROOT-METADATA.txt").write_text(line * (2 if duplicate else 1))

    def sign(self, directory, names):
        manifest = "".join(
            f"{hashlib.sha256((directory / name).read_bytes()).hexdigest()}  {name}\n"
            for name in names)
        (directory / "SHA256SUMS").write_text(manifest)
        subprocess.run(["openssl", "pkeyutl", "-sign", "-rawin",
                        "-inkey", str(self.key), "-in", str(directory / "SHA256SUMS"),
                        "-out", str(directory / "SHA256SUMS.ed25519")],
                       check=True, capture_output=True)

    def verify(self, *, json_output=False):
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(self.root), str(self.home),
             "--trusted-key", str(self.public),
             "--trusted-key-sha256", hashlib.sha256(self.public.read_bytes()).hexdigest(),
             "--root-profile", str(self.root_profile),
             "--home-profile", str(self.home_profile),
             *(["--json"] if json_output else [])],
            capture_output=True, text=True)

    def test_matching_signed_generations_pass(self):
        result = self.verify()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(self.home_manifest_digest, result.stdout)

    def test_json_reports_only_authenticated_pair(self):
        result = self.verify(json_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["paired_home_manifest_sha256"], self.home_manifest_digest)
        self.assertEqual(report["root"]["entries"]["root.bin"],
                         hashlib.sha256((self.root / "root.bin").read_bytes()).hexdigest())
        self.assertEqual(report["home"]["manifest_sha256"], self.home_manifest_digest)

    def test_individually_valid_bundles_from_different_generations_fail(self):
        (self.home / "home.bin").write_bytes(b"home generation B\n")
        self.sign(self.home, ["home.bin"])
        result = self.verify()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("different home manifest", result.stderr)

    def test_duplicate_pair_record_fails_even_when_signed(self):
        self.write_root_metadata(self.home_manifest_digest, duplicate=True)
        self.sign(self.root, ["root.bin", "ROOT-METADATA.txt"])
        result = self.verify()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("one canonical paired home digest", result.stderr)

    def test_unlisted_file_fails_exact_directory_check(self):
        (self.home / "unlisted.txt").write_text("unsigned extra\n")
        result = self.verify()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("bundle directory mismatch", result.stderr)


if __name__ == "__main__":
    unittest.main()
