"""Reject malformed CPIO and changed boot-critical members before UKI signing."""

import hashlib
import importlib.util
import json
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "verify_verified_root_initrd", ROOT / "scripts/verify-verified-root-initrd.py")
MODULE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)
LUKS = "391b7412-33d0-4387-a894-960de0ccd888"
FILESYSTEM = "8a1f76df-b194-4dc9-a884-f2bec8789d1c"
MANIFEST_PATH = "etc/gentooshit-verified-root/full-v1.manifest"
MANIFEST = (ROOT / "config/verified-root/full-v1.manifest").read_bytes()


def newc_entry(name: str, data: bytes, mode: int = stat.S_IFREG | 0o600,
               uid: int = 0, gid: int = 0) -> bytes:
    encoded = name.encode() + b"\0"
    fields = (1, mode, uid, gid, 1, 0, len(data), 0, 0, 0, 0, len(encoded), 0)
    header = b"070701" + b"".join(f"{field:08X}".encode() for field in fields)
    prefix = header + encoded
    prefix += b"\0" * (-len(prefix) % 4)
    payload = prefix + data
    return payload + b"\0" * (-len(payload) % 4)


def archive(*entries: bytes) -> bytes:
    return b"".join(entries) + newc_entry("TRAILER!!!", b"") + b"\0" * 32


def approval() -> dict:
    return {"members": {MANIFEST_PATH: {
        "mode": "0600", "sha256": hashlib.sha256(MANIFEST).hexdigest()}}}


class VerifiedRootInitrdTests(unittest.TestCase):
    def test_manifest_identity_and_root_owned_mode(self):
        data = archive(newc_entry(MANIFEST_PATH, MANIFEST))
        report = MODULE.inspect(data, "full-v1", approval(), LUKS, FILESYSTEM)
        self.assertEqual(report["root_hash"], MANIFEST.decode().splitlines()[11].split("=", 1)[1])
        for changed in (newc_entry(MANIFEST_PATH, MANIFEST, uid=1000),
                        newc_entry(MANIFEST_PATH, MANIFEST, mode=stat.S_IFLNK | 0o777),
                        newc_entry(MANIFEST_PATH, MANIFEST + b"tamper")):
            with self.subTest(changed=changed[:18]), self.assertRaises(MODULE.InitrdError):
                MODULE.inspect(archive(changed), "full-v1", approval(), LUKS, FILESYSTEM)

    def test_duplicate_traversal_and_appended_archive_are_rejected(self):
        valid = newc_entry(MANIFEST_PATH, MANIFEST)
        for changed in (archive(valid, valid),
                        archive(newc_entry("../escape", b"x")),
                        archive(newc_entry("./etc/escape", b"x")),
                        archive(valid) + archive(valid),
                        archive(valid)[:-34]):
            with self.subTest(length=len(changed)), self.assertRaises(MODULE.InitrdError):
                MODULE.parse_newc(changed)

    @unittest.skipUnless(shutil.which("zstd"), "zstd is needed for archive integration")
    def test_complete_archive_pin_rejects_one_byte_change(self):
        raw = archive(newc_entry(MANIFEST_PATH, MANIFEST))
        compressed = subprocess.run(("zstd", "-q", "-c"), input=raw,
                                    check=True, capture_output=True).stdout
        with tempfile.TemporaryDirectory() as temporary:
            temporary = Path(temporary)
            image = temporary / "initrd.img"
            image.write_bytes(compressed)
            pins = temporary / "approvals.json"
            pins.write_text(json.dumps({"format": 1, "profiles": {"full-v1": {
                "initrd_sha256": hashlib.sha256(compressed).hexdigest(),
                **approval()}}}))
            old_approvals = MODULE.APPROVALS
            MODULE.APPROVALS = pins
            try:
                MODULE.verify(image, "full-v1", LUKS, FILESYSTEM)
                image.write_bytes(compressed[:-1] + bytes([compressed[-1] ^ 1]))
                with self.assertRaisesRegex(MODULE.InitrdError, "complete archive"):
                    MODULE.verify(image, "full-v1", LUKS, FILESYSTEM)
            finally:
                MODULE.APPROVALS = old_approvals


if __name__ == "__main__":
    unittest.main()
