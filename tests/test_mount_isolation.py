"""A read-only bind must not impersonate an offline filesystem."""

import importlib.util
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/mount_isolation.py"
SPEC = importlib.util.spec_from_file_location("mount_isolation_test", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
TARGET = Path("/mnt/gentoo")
MOUNT = "51 1 0:28 /@ /mnt/gentoo ro,noatime - btrfs /dev/mapper/cryptroot ro,compress=zstd\n"


class MountIsolationTests(unittest.TestCase):
    def test_one_vfs_and_superblock_read_only_mount_passes(self):
        record = MODULE.inspect_mountinfo([MOUNT], TARGET, (0, 28), "btrfs")
        self.assertEqual(record[1:4], ("/mnt/gentoo", "/@", "btrfs"))
        spaced = MOUNT.replace("/mnt/gentoo", r"/mnt/gentoo\040review")
        MODULE.inspect_mountinfo([spaced], Path("/mnt/gentoo review"), (0, 28), "btrfs")

    def test_read_only_bind_cannot_hide_writable_superblock(self):
        bind = MOUNT.replace("cryptroot ro,", "cryptroot rw,")
        with self.assertRaisesRegex(MODULE.MountIsolationError, "superblock remains writable"):
            MODULE.inspect_mountinfo([bind], TARGET, (0, 28), "btrfs")
        writable = MOUNT.replace("ro,noatime", "rw,noatime")
        with self.assertRaisesRegex(MODULE.MountIsolationError, "VFS layer"):
            MODULE.inspect_mountinfo([writable], TARGET, (0, 28), "btrfs")

    def test_any_other_mount_of_same_filesystem_fails(self):
        alias = "52 1 0:28 /@home /home rw,noatime - btrfs /dev/mapper/cryptroot rw,compress=zstd\n"
        with self.assertRaisesRegex(MODULE.MountIsolationError, "another mount"):
            MODULE.inspect_mountinfo([MOUNT, alias], TARGET, (0, 28), "btrfs")
        readonly_alias = alias.replace(" rw,", " ro,")
        with self.assertRaisesRegex(MODULE.MountIsolationError, "another mount"):
            MODULE.inspect_mountinfo([MOUNT, readonly_alias], TARGET, (0, 28), "btrfs")

    def test_mount_table_identity_and_structure_are_exact(self):
        for records, target, filesystem in (([MOUNT], Path("/mnt/other"), "btrfs"),
                                            ([MOUNT], TARGET, "ext4"),
                                            ([MOUNT.replace(" - ", " malformed ")], TARGET, "btrfs")):
            with self.subTest(records=records), self.assertRaises(MODULE.MountIsolationError):
                MODULE.inspect_mountinfo(records, target, (0, 28), filesystem)


if __name__ == "__main__":
    unittest.main()
