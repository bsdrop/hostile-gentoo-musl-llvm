"""A recovery bundle is published only after exact payload and signer checks."""

import hashlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parent.parent
PUBLISH = REPO / "scripts/publish-recovery-bundle.py"
VERIFY = REPO / "scripts/verify-recovery-bundle.py"


class PublishRecoveryBundleTests(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.base = Path(self.work.name)
        self.bundle = self.base / "bundle"
        self.bundle.mkdir(mode=0o700)
        self.payload = self.bundle / "payload.bin"
        self.payload.write_bytes(b"reviewed backup bytes\n")
        self.payload.chmod(0o600)
        self.profile = self.base / "profile.files"
        self.profile.write_text("payload.bin\n")
        self.private = self.base / "signer.pem"
        self.public = self.base / "trusted.pub.pem"
        self.generate_key(self.private, self.public)

    @staticmethod
    def generate_key(private, public):
        subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519",
                        "-out", str(private)], check=True, capture_output=True)
        private.chmod(0o600)
        subprocess.run(["openssl", "pkey", "-in", str(private), "-pubout",
                        "-out", str(public)], check=True, capture_output=True)

    def publish(self, private=None):
        return subprocess.run(
            [sys.executable, str(PUBLISH), str(self.bundle),
             "--profile", str(self.profile),
             "--signing-key", str(private or self.private),
             "--trusted-key", str(self.public),
             "--trusted-key-sha256", hashlib.sha256(self.public.read_bytes()).hexdigest()],
            capture_output=True, text=True)

    def test_publishes_exact_signed_bundle(self):
        result = self.publish()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual({path.name for path in self.bundle.iterdir()},
                         {"payload.bin", "SHA256SUMS", "SHA256SUMS.ed25519"})
        self.assertEqual((self.bundle / "SHA256SUMS").read_text(),
                         f"{hashlib.sha256(self.payload.read_bytes()).hexdigest()}  payload.bin\n")
        self.assertEqual((self.bundle / "SHA256SUMS.ed25519").stat().st_size, 64)
        self.assertIn(hashlib.sha256((self.bundle / "SHA256SUMS").read_bytes()).hexdigest(),
                      result.stdout)
        independently_verified = subprocess.run(
            [sys.executable, str(VERIFY), str(self.bundle),
             "--trusted-key", str(self.public),
             "--trusted-key-sha256", hashlib.sha256(self.public.read_bytes()).hexdigest(),
             "--profile", str(self.profile), "--exact-directory"],
            capture_output=True, text=True)
        self.assertEqual(independently_verified.returncode, 0,
                         independently_verified.stderr)
        second = self.publish()
        self.assertNotEqual(second.returncode, 0)
        self.assertIn("payload directory differs from profile", second.stderr)

    def test_unlisted_file_prevents_publication(self):
        (self.bundle / "extra.txt").write_text("not reviewed\n")
        result = self.publish()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("payload directory differs from profile", result.stderr)
        self.assertFalse((self.bundle / "SHA256SUMS").exists())

    def test_symlink_payload_prevents_publication(self):
        outside = self.base / "outside.bin"
        outside.write_bytes(self.payload.read_bytes())
        self.payload.unlink()
        self.payload.symlink_to(outside)
        result = self.publish()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.bundle / "SHA256SUMS").exists())

    def test_wrong_private_key_leaves_payload_only(self):
        other = self.base / "other.pem"
        other_public = self.base / "other.pub.pem"
        self.generate_key(other, other_public)
        result = self.publish(other)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("does not match the pinned recovery public key", result.stderr)
        self.assertEqual({path.name for path in self.bundle.iterdir()}, {"payload.bin"})

    def test_nonprivate_signing_key_is_rejected(self):
        self.private.chmod(0o644)
        result = self.publish()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.bundle / "SHA256SUMS").exists())

    def test_hardlinked_payload_is_rejected(self):
        (self.base / "other-link.bin").hardlink_to(self.payload)
        result = self.publish()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("payload must be one private regular file", result.stderr)

    def test_existing_manifest_is_not_overwritten(self):
        existing = self.bundle / "SHA256SUMS"
        existing.write_bytes(b"existing signed generation\n")
        existing.chmod(0o600)
        result = self.publish()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(existing.read_bytes(), b"existing signed generation\n")

    def test_public_payload_permissions_are_rejected(self):
        self.payload.chmod(0o644)
        result = self.publish()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("payload must be one private regular file", result.stderr)


if __name__ == "__main__":
    unittest.main()
