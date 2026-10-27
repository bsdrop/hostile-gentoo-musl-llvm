"""Security properties of the signed off-device recovery manifest."""

import hashlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parent.parent / "scripts/verify-recovery-bundle.py"


class RecoveryBundleTests(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.root = Path(self.work.name)
        self.bundle = self.root / "bundle"
        self.bundle.mkdir()
        self.key = self.root / "signer.pem"
        self.public = self.root / "trusted.pub.pem"
        self.profile = self.root / "profile.files"
        subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519",
                        "-out", str(self.key)], check=True, capture_output=True)
        subprocess.run(["openssl", "pkey", "-in", str(self.key), "-pubout",
                        "-out", str(self.public)], check=True, capture_output=True)
        self.profile.write_text("payload.bin\n")
        (self.bundle / "payload.bin").write_bytes(b"expected recovery bytes\n")
        self.write_manifest(self.good_line())

    def good_line(self):
        digest = hashlib.sha256((self.bundle / "payload.bin").read_bytes()).hexdigest()
        return f"{digest}  payload.bin\n"

    def write_manifest(self, content):
        (self.bundle / "SHA256SUMS").write_text(content)
        subprocess.run(["openssl", "pkeyutl", "-sign", "-rawin",
                        "-inkey", str(self.key), "-in", str(self.bundle / "SHA256SUMS"),
                        "-out", str(self.bundle / "SHA256SUMS.ed25519")],
                       check=True, capture_output=True)

    def verify(self, exact_directory=False, json_output=False):
        extra = ["--exact-directory"] if exact_directory else []
        if json_output:
            extra.append("--json")
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(self.bundle),
             "--trusted-key", str(self.public),
             "--trusted-key-sha256", hashlib.sha256(self.public.read_bytes()).hexdigest(),
             "--profile", str(self.profile), *extra], capture_output=True, text=True)

    def stream(self):
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(self.bundle),
             "--trusted-key", str(self.public),
             "--trusted-key-sha256", hashlib.sha256(self.public.read_bytes()).hexdigest(),
             "--profile", str(self.profile), "--exact-directory",
             "--stream-payload", "payload.bin"], capture_output=True)

    def test_stream_emits_exact_signed_bytes_without_status_text(self):
        result = self.stream()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b"expected recovery bytes\n")

    def test_stream_detects_mutated_bytes_after_emitting_them(self):
        (self.bundle / "payload.bin").write_bytes(b"changed recovery bytes\n")
        result = self.stream()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b"changed recovery bytes\n")
        self.assertIn(b"streamed bytes differ from signed SHA-256", result.stderr)

    def test_stream_rejects_empty_name_before_binary_output(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), str(self.bundle),
             "--exact-directory", "--stream-payload", ""], capture_output=True)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b"")
        self.assertIn(b"safe nonempty filename", result.stderr)

    def test_stream_emits_nothing_with_invalid_signature(self):
        (self.bundle / "SHA256SUMS").write_text("0" * 64 + "  payload.bin\n")
        result = self.stream()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b"")
        self.assertIn(b"signature verification failed", result.stderr)

    def test_stream_emits_nothing_with_extra_directory_entry(self):
        (self.bundle / "unsolicited.txt").write_text("not in the signed profile\n")
        result = self.stream()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b"")
        self.assertIn(b"bundle directory mismatch", result.stderr)

    def test_pinned_signature_and_exact_bytes_pass(self):
        result = self.verify()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Authenticated 1 files", result.stdout)

    def test_json_result_binds_manifest_and_payload_digest(self):
        import json
        result = self.verify(exact_directory=True, json_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["manifest_sha256"],
                         hashlib.sha256((self.bundle / "SHA256SUMS").read_bytes()).hexdigest())
        self.assertEqual(report["entries"]["payload.bin"],
                         hashlib.sha256((self.bundle / "payload.bin").read_bytes()).hexdigest())

    def test_payload_mutation_is_rejected_after_valid_signature(self):
        (self.bundle / "payload.bin").write_bytes(b"changed recovery bytes\n")
        result = self.verify()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("SHA-256 mismatch", result.stderr)

    def test_manifest_mutation_is_rejected_before_payload_read(self):
        (self.bundle / "SHA256SUMS").write_text("0" * 64 + "  payload.bin\n")
        result = self.verify()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("signature verification failed", result.stderr)
        self.assertNotIn("payload.bin: OK", result.stdout)

    def test_validly_signed_path_escape_is_rejected(self):
        self.write_manifest("0" * 64 + "  ../escape\n")
        result = self.verify()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unsafe filename", result.stderr)

    def test_validly_signed_missing_or_extra_file_is_rejected(self):
        self.write_manifest(self.good_line() + "0" * 64 + "  extra.bin\n")
        result = self.verify()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("profile mismatch", result.stderr)

    def test_payload_symlink_is_rejected(self):
        outside = self.root / "outside.bin"
        outside.write_bytes((self.bundle / "payload.bin").read_bytes())
        (self.bundle / "payload.bin").unlink()
        (self.bundle / "payload.bin").symlink_to(outside)
        result = self.verify()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("FAIL:", result.stderr)

    def test_exact_directory_rejects_unlisted_entry(self):
        (self.bundle / "unsolicited.txt").write_text("not part of the signed bundle\n")
        self.assertEqual(self.verify().returncode, 0)
        result = self.verify(exact_directory=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("bundle directory mismatch", result.stderr)

    def test_wrong_trust_key_fingerprint_is_rejected(self):
        self.public.write_bytes(self.public.read_bytes() + b"\n")
        result = subprocess.run(
            [sys.executable, str(SCRIPT), str(self.bundle),
             "--trusted-key", str(self.public), "--trusted-key-sha256", "0" * 64,
             "--profile", str(self.profile)], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("trusted public key SHA-256 mismatch", result.stderr)


if __name__ == "__main__":
    unittest.main()
