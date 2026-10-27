"""The rescue opener's fixed values must match the signed sidecar metadata."""

import hashlib
import json
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT / "scripts/open-keyed-recovery-verity.sh").read_text()
METADATA_PATH = ROOT / "config/backup/keyed-verity-20261027.meta.json"
MANIFEST_PATH = ROOT / "config/backup/keyed-verity-20261027.SHA256SUMS"
METADATA = json.loads(METADATA_PATH.read_text())


class KeyedVerityOpenerTest(unittest.TestCase):
    def test_signed_generation_values_are_exact(self):
        self.assertIn("metadata_sha256=" + hashlib.sha256(METADATA_PATH.read_bytes()).hexdigest(),
                      SCRIPT)
        self.assertIn("manifest_sha256=" + hashlib.sha256(MANIFEST_PATH.read_bytes()).hexdigest(),
                      SCRIPT)
        for kind in ("root", "home"):
            match = re.search(rf"\n  {kind}\)\n(.*?)\n    ;;", SCRIPT, re.S)
            self.assertIsNotNone(match)
            section = match.group(1)
            for key in ("stream_bytes", "disk_bytes", "data_blocks", "hash_bytes",
                        "salt", "root_hash", "hash_sha256", "stream_sha256"):
                actual = re.search(rf"(?:^|\s){key}=([0-9a-f]+)(?=\s|$)", section)
                self.assertIsNotNone(actual, f"{kind}: missing {key}")
                self.assertEqual(actual.group(1), str(METADATA[kind][key]))

    def test_integrity_bypass_flags_are_absent(self):
        for flag in ("--ignore-corruption", "--ignore-zero-blocks", "--check-at-most-once"):
            self.assertNotIn(flag, SCRIPT)


if __name__ == "__main__":
    unittest.main()
