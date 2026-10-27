"""Reject ambiguous or changed dm-verity sidecar metadata."""

import hashlib
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/verify-recovery-verity.py"
SPEC = importlib.util.spec_from_file_location("verify_recovery_verity", SCRIPT)
assert SPEC and SPEC.loader
VERITY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VERITY)


class VerityMetadataTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.fd = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, self.fd)

    def read(self, data: bytes, *, expected: str | None = None):
        (self.directory / VERITY.METADATA).write_bytes(data)
        digest = expected or hashlib.sha256(data).hexdigest()
        return VERITY.read_metadata(self.fd, digest)

    def test_canonical_metadata_can_be_read(self):
        self.assertEqual(self.read(b'{\n  "a": 1\n}\n'), {"a": 1})

    def test_duplicate_or_noncanonical_metadata_is_rejected(self):
        with self.assertRaisesRegex(VERITY.VerityError, "duplicate key"):
            self.read(b'{"a":1,"a":2}\n')
        with self.assertRaisesRegex(VERITY.VerityError, "noncanonical"):
            self.read(b'{"a": 1}\n')

    def test_changed_metadata_cannot_reuse_signed_digest(self):
        with self.assertRaisesRegex(VERITY.VerityError, "changed after"):
            self.read(b'{\n  "a": 2\n}\n', expected=hashlib.sha256(b'old').hexdigest())

    def test_sidecar_must_bind_the_source_and_its_data_hash(self):
        digest = "a" * 64
        entry = {
            "bundle_manifest_sha256": digest, "payload": "root.send",
            "stream_bytes": 1, "stream_sha256": digest,
            "data_file": "root.send.padded", "data_blocks": 1,
            "disk_bytes": 4096, "data_sha256": digest,
            "hash_file": "root.hash", "hash_bytes": 4096,
            "hash_sha256": digest, "salt": digest, "root_hash": digest,
        }
        source = {"manifest_sha256": "b" * 64,
                  "entries": {"root.send": digest}}
        sidecar = {"entries": {"root.send.padded": digest,
                               "root.hash": digest}}
        with self.assertRaisesRegex(VERITY.VerityError, "authenticated source"):
            VERITY.validate_entry("root", entry, source, sidecar, self.fd)
        source["manifest_sha256"] = digest
        sidecar["entries"]["root.send.padded"] = "b" * 64
        with self.assertRaisesRegex(VERITY.VerityError, "sidecar payload hashes"):
            VERITY.validate_entry("root", entry, source, sidecar, self.fd)


if __name__ == "__main__":
    unittest.main()
