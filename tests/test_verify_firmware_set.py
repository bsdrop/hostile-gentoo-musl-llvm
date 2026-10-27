"""End-to-end checks for a pinned firmware set without a Gentoo guest."""

import hashlib
import lzma
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/verify-firmware-set.py"


class FirmwareHashGateTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.firmware = self.root / "firmware/amdgpu/gc_12_0_0_imu.bin.xz"
        self.firmware.parent.mkdir(parents=True)
        self.firmware.write_bytes(lzma.compress(b"firmware bytes\n"))
        (self.root / "paths").write_text("amdgpu/gc_12_0_0_imu.bin\n")
        (self.root / "config").write_text(
            'CONFIG_LOCALVERSION="-test"\nCONFIG_FW_LOADER=y\n'
            "CONFIG_FW_LOADER_COMPRESS=y\nCONFIG_FW_LOADER_COMPRESS_XZ=y\n"
        )
        (self.root / "module.ko").write_bytes(b"module fixture")
        self.modinfo = self.root / "modinfo"
        self.modinfo.write_text(
            "#!/bin/sh\ncase \"$2\" in\n"
            "vermagic) echo '7.3.0-test SMP' ;;\n"
            "firmware) echo 'amdgpu/gc_12_0_0_imu.bin' ;;\n"
            "*) exit 1 ;;\nesac\n"
        )
        self.modinfo.chmod(0o755)
        self.write_hashes()

    def write_hashes(self, filename="amdgpu/gc_12_0_0_imu.bin.xz"):
        digest = hashlib.sha256(self.firmware.read_bytes()).hexdigest()
        (self.root / "hashes").write_text(f"{digest}  {filename}\n")

    def run_gate(self, *extra_args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--manifest", str(self.root / "paths"),
             "--module", str(self.root / "module.ko"), "--config", str(self.root / "config"),
             "--release", "7.3.0-test", "--firmware-dir", str(self.root / "firmware"),
             "--sha256-manifest", str(self.root / "hashes"), *extra_args],
            env={**os.environ, "PATH": f"{self.root}:{os.environ['PATH']}"},
            capture_output=True, text=True, check=False,
        )

    def test_exact_file_passes_and_mutation_fails(self):
        self.assertEqual(self.run_gate().returncode, 0)
        self.firmware.write_bytes(lzma.compress(b"replaced firmware\n"))
        result = self.run_gate()
        self.assertEqual(result.returncode, 1)
        self.assertIn("SHA-256 differs", result.stdout)

    def test_changed_compression_suffix_fails(self):
        self.write_hashes("amdgpu/gc_12_0_0_imu.bin.zst")
        result = self.run_gate()
        self.assertEqual(result.returncode, 1)
        self.assertIn("compression suffix differs", result.stdout)

    def test_missing_or_extra_hash_fails_closed(self):
        (self.root / "hashes").write_text("")
        self.assertIn("expected exactly 1", self.run_gate().stderr)
        self.write_hashes()
        with (self.root / "hashes").open("a") as stream:
            stream.write((self.root / "hashes").read_text())
        self.assertIn("extra or duplicate", self.run_gate().stderr)

    def test_hash_of_invalid_compressed_payload_is_still_rejected(self):
        self.firmware.write_bytes(b"invalid xz stream")
        self.write_hashes()
        result = self.run_gate()
        self.assertEqual(result.returncode, 1)
        self.assertIn("payload is invalid", result.stdout)

    def test_exact_vendor_directory_rejects_unreviewed_file_and_link(self):
        self.assertEqual(self.run_gate("--exact-vendor-directories").returncode, 0)
        extra = self.firmware.parent / "unreviewed.bin"
        extra.write_bytes(b"extra")
        self.assertEqual(self.run_gate().returncode, 0)
        result = self.run_gate("--exact-vendor-directories")
        self.assertEqual(result.returncode, 1)
        self.assertIn("unreviewed firmware directory entry", result.stdout)
        extra.unlink()
        extra.mkdir()
        result = self.run_gate("--exact-vendor-directories")
        self.assertEqual(result.returncode, 1)
        self.assertIn("unreviewed firmware directory entry", result.stdout)
        extra.rmdir()
        extra.symlink_to(self.firmware)
        result = self.run_gate("--exact-vendor-directories")
        self.assertEqual(result.returncode, 1)
        self.assertIn("unreviewed firmware directory entry", result.stdout)

    def test_exact_vendor_directory_rejects_pinned_symlink(self):
        payload = self.firmware.parent / "payload.xz"
        self.firmware.rename(payload)
        self.firmware.symlink_to(payload)
        result = self.run_gate("--exact-vendor-directories")
        self.assertEqual(result.returncode, 1)
        self.assertIn("expected a regular firmware file", result.stdout)

    def test_exact_vendor_directory_requires_hash_manifest(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--manifest", str(self.root / "paths"),
             "--module", str(self.root / "module.ko"),
             "--config", str(self.root / "config"), "--release", "7.3.0-test",
             "--firmware-dir", str(self.root / "firmware"),
             "--exact-vendor-directories"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("requires --sha256-manifest", result.stderr)


if __name__ == "__main__":
    unittest.main()
