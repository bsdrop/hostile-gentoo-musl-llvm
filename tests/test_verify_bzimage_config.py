"""Exercise the host signing gate without private keys or VM disk images."""

import gzip
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parent.parent
VERIFY = REPO / "scripts/verify-bzimage-config.py"
RELEASE = "7.3.0-gentoo-test-strict"
CONFIG = b"CONFIG_KERNEL_GZIP=y\nCONFIG_MODULE_SIG_FORCE=y\n"


def bzimage(*, release: str = RELEASE, config: bytes = CONFIG,
            include_config: bool = True, duplicate_config: bool = False) -> bytes:
    setup = bytearray(5 * 512)
    setup[0x1F1] = 4
    setup[0x1FE:0x200] = b"\x55\xaa"
    setup[0x202:0x206] = b"HdrS"
    struct.pack_into("<H", setup, 0x20E, 0x100)
    version = f"{release} (test@host) #1 SMP".encode() + b"\0"
    setup[0x300:0x300 + len(version)] = version
    embedded = b"IKCFG_ST" + gzip.compress(config, mtime=0) + b"IKCFG_ED"
    payload = b"\x7fELF" + bytes(64)
    if include_config:
        payload += embedded * (2 if duplicate_config else 1)
    return bytes(setup) + gzip.compress(payload, mtime=0) + b"trailing-bzimage-bytes"


class KernelExportBindingTests(unittest.TestCase):
    def verify(self, image: bytes, config: bytes = CONFIG,
               release: str = RELEASE) -> subprocess.CompletedProcess[str]:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "kernel").write_bytes(image)
            (root / "config").write_bytes(config)
            (root / "uname").write_text(release + "\n")
            return subprocess.run(
                [sys.executable, str(VERIFY), "--kernel", str(root / "kernel"),
                 "--config", str(root / "config"), "--uname", str(root / "uname")],
                capture_output=True, text=True, timeout=5,
            )

    def test_valid_embedded_config_and_release(self):
        result = self.verify(bzimage())
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_substituted_config_is_rejected(self):
        result = self.verify(bzimage(), CONFIG + b"CONFIG_DEBUG_FS=y\n")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("embedded kernel config differs", result.stderr)

    def test_substituted_release_is_rejected(self):
        result = self.verify(bzimage(), release="7.3.0-gentoo-wrong-strict")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("header release differs", result.stderr)

    def test_missing_or_duplicate_config_is_rejected(self):
        for image in (bzimage(include_config=False), bzimage(duplicate_config=True)):
            with self.subTest(image_size=len(image)):
                result = self.verify(image)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("expected exactly one embedded kernel config", result.stderr)

    def test_non_kernel_input_is_rejected(self):
        result = self.verify(b"not a bzImage")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not an x86 bzImage", result.stderr)


if __name__ == "__main__":
    unittest.main()
