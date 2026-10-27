"""Physical UKI signing rejects VM and verified-root trial initrds."""

import hashlib
import importlib.util
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "verify_physical_initrd", ROOT / "scripts/verify-physical-initrd.py")
MODULE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)
REQUIRED = MODULE.REQUIRED
MODULES = b"crypt\nselinux\nrootfs-block\nudev-rules\n"


def entry(name: str, data: bytes, mode: int = stat.S_IFREG | 0o755,
          uid: int = 0, rdev: tuple[int, int] = (0, 0)) -> bytes:
    encoded = name.encode() + b"\0"
    fields = (1, mode, uid, 0, 1, 0, len(data), 0, 0,
              rdev[0], rdev[1], len(encoded), 0)
    header = b"070701" + b"".join(f"{field:08X}".encode() for field in fields)
    prefix = header + encoded
    prefix += b"\0" * (-len(prefix) % 4)
    payload = prefix + data
    return payload + b"\0" * (-len(payload) % 4)


def archive(*, extra=(), modules=MODULES, omitted=(), device_overrides=None):
    device_overrides = device_overrides or {}
    members = [entry(name, b"#!/bin/sh\n") for name in REQUIRED if name not in omitted]
    members.extend(entry(name, b"", stat.S_IFCHR | 0o600,
                         rdev=device_overrides.get(name, device))
                   for name, device in MODULE.DEVICES.items())
    members.append(entry("usr/lib/dracut/modules.txt", modules, stat.S_IFREG | 0o600))
    members.extend(extra)
    return b"".join(members) + entry("TRAILER!!!", b"") + b"\0" * 32


class PhysicalInitrdTests(unittest.TestCase):
    def test_normal_ext4_and_btrfs_inventory(self):
        result = MODULE.inspect(archive(), "ext4")
        self.assertEqual(result["dracut_modules"], MODULES.decode().splitlines())
        btrfs = archive(extra=(entry("usr/bin/btrfs", b"binary"),),
                        modules=MODULES + b"btrfs\n")
        self.assertEqual(MODULE.inspect(btrfs, "btrfs")["members"],
                         len(REQUIRED) + len(MODULE.DEVICES) + 2)
        with self.assertRaisesRegex(MODULE.InitrdError, "ext4 physical initrd"):
            MODULE.inspect(btrfs, "ext4")

    def test_missing_or_unsafe_critical_member_is_rejected(self):
        for raw in (archive(omitted=("usr/bin/cryptsetup",)),
                    archive(extra=(entry("usr/bin/btrfs", b"binary"),)),
                    archive(extra=(entry("extra", b"x", uid=1000),)),
                    archive(extra=(entry("usr/lib/modules/driver.ko", b"module"),)),
                    archive(extra=(entry("root/authorized_keys", b"key"),)),
                    archive(extra=(entry("etc/cmdline.d/override.conf", b"rw\n"),)),
                    archive(extra=(entry("etc/crypttab", b"other-root\n"),)),
                    archive(device_overrides={"dev/console": (5, 2)})):
            with self.subTest(length=len(raw)), self.assertRaises(MODULE.InitrdError):
                MODULE.inspect(raw, "btrfs" if b"usr/bin/btrfs" in raw else "ext4")

    def test_vm_resume_systemd_and_verified_trial_are_rejected(self):
        for raw in (archive(modules=MODULES + b"qemu\n"),
                    archive(modules=MODULES + b"virtiofs\n"),
                    archive(modules=MODULES + b"resume\n"),
                    archive(modules=MODULES + b"systemd\n"),
                    archive(extra=(entry("etc/gentooshit-verified-root/service-v2.manifest", b"x"),)),
                    archive(extra=(entry("usr/bin/open-verified-gentoo-root-trial.sh", b"x"),))):
            with self.subTest(length=len(raw)), self.assertRaises(MODULE.InitrdError):
                MODULE.inspect(raw, "ext4")

    @unittest.skipUnless(shutil.which("zstd"), "zstd is needed for compressed archive test")
    def test_complete_archive_pin(self):
        compressed = subprocess.run(("zstd", "-q", "-c"), input=archive(),
                                    capture_output=True, check=True).stdout
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "initrd.img"
            path.write_bytes(compressed)
            approved = hashlib.sha256(compressed).hexdigest()
            self.assertEqual(MODULE.verify(path, approved, "ext4")["initrd_sha256"], approved)
            report = MODULE.verify(path, approved, "ext4", inventory=True)
            self.assertEqual(len(report["inventory"]),
                             len(REQUIRED) + len(MODULE.DEVICES) + 1)
            self.assertEqual(next(item["sha256"] for item in report["inventory"]
                                  if item["path"] == "init"),
                             hashlib.sha256(b"#!/bin/sh\n").hexdigest())
            with self.assertRaisesRegex(MODULE.InitrdError, "independent SHA-256 pin"):
                MODULE.verify(path, "0" * 64, "ext4")

    @unittest.skipUnless(
        (ROOT / "qemu-run/verified-ab-trial-20261027/export/initramfs.img").exists(),
        "private VM trial archives are absent")
    def test_real_vm_archives_fail_physical_policy(self):
        paths = (
            ROOT / "qemu-run/modular-luks-trial-20261026/export-7.3.0-gentoo-u20261026PAMD4-strict/initramfs.img",
            ROOT / "qemu-run/verified-ab-trial-20261027/export/initramfs.img",
        )
        for path in paths:
            with self.subTest(path=path.name):
                approved = hashlib.sha256(path.read_bytes()).hexdigest()
                with self.assertRaises(MODULE.InitrdError):
                    MODULE.verify(path, approved, "ext4")


if __name__ == "__main__":
    unittest.main()
