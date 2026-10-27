"""Keep an offline root's fstab, SELinux and modules bound to one UKI release."""

import argparse
import importlib.util
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "verify_release_pair", ROOT / "scripts/verify-release-pair.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
RELEASE = "7.3.0-reviewed-strict"
UUID = "7562d444-b585-4afb-9228-09dfa5e1965f"
LUKS_UUID = "506514ef-8692-449b-9ee6-6d6114f2160e"


class RootReleaseTests(unittest.TestCase):
    def test_mount_must_select_exact_read_only_slot(self):
        record = {"target": "/mnt/target", "source": "/dev/mapper/gentoo-target[/@B]",
                  "fstype": "btrfs", "fsroot": "/@B", "options": "ro,noatime,subvol=/@B"}
        self.assertEqual(MODULE.check_mount_record(record, Path("/mnt/target"),
                                                   "btrfs", "@B"),
                         Path("/dev/mapper/gentoo-target"))
        base = {**record, "source": "/dev/mapper/gentoo-target[/@]", "fsroot": "/@"}
        self.assertEqual(MODULE.check_mount_record(base, Path("/mnt/target"),
                                                   "btrfs", "@"),
                         Path("/dev/mapper/gentoo-target"))
        for changed in ({**record, "options": "rw,noatime"},
                        {**record, "fsroot": "/@A"},
                        {**record, "target": "/mnt"},
                        {**record, "source": "/dev/mapper/gentoo-target[/@A]"}):
            with self.subTest(changed=changed), self.assertRaises(MODULE.PairError):
                MODULE.check_mount_record(changed, Path("/mnt/target"), "btrfs", "@B")

    def test_dm_uuid_must_bind_luks2_identity_and_mapper_name(self):
        value = f"CRYPT-LUKS2-{LUKS_UUID.replace('-', '')}-gentoo-target"
        MODULE.check_dm_uuid("gentoo-target", value, LUKS_UUID)
        with self.assertRaisesRegex(MODULE.PairError, "not the reviewed LUKS2"):
            MODULE.check_dm_uuid("other-target", value, LUKS_UUID)
        with self.assertRaisesRegex(MODULE.PairError, "not the reviewed LUKS2"):
            MODULE.check_dm_uuid("gentoo-target", value.replace("LUKS2", "PLAIN"),
                                 LUKS_UUID)

    def test_physical_mode_requires_device_paths(self):
        args = argparse.Namespace(release=RELEASE, uki_sha256="0" * 64,
                                  db_cert_sha256="1" * 64, luks_uuid=LUKS_UUID,
                                  root_uuid=UUID, root_fs="ext4", root_subvol=None,
                                  file_only=False, mapper_device=None, luks_device=None)
        with self.assertRaisesRegex(MODULE.PairError, "needs both mapper"):
            MODULE.verify(args)
        args.file_only = True
        args.mapper_device = Path("/dev/mapper/cryptroot")
        with self.assertRaisesRegex(MODULE.PairError, "must not claim physical"):
            MODULE.verify(args)

    def test_fstab_requires_exact_uuid_filesystem_and_slot(self):
        valid = f"UUID={UUID} / btrfs noatime,subvol=@B 0 0\n".encode()
        MODULE.check_fstab(valid, UUID, "btrfs", "@B")
        MODULE.check_fstab(valid.replace(b"subvol=@B", b"subvol=@"), UUID,
                           "btrfs", "@")
        bad = (valid.replace(f"UUID={UUID}".encode(), b"/dev/mapper/cryptroot"),
               valid.replace(b"subvol=@B", b"subvol=@A"),
               valid.replace(b"subvol=@B", b"subvol=@B,subvolid=5"),
               valid.replace(b"subvol=@B", b"subvol=@B,,ro"),
               valid + valid)
        for data in bad:
            with self.subTest(data=data), self.assertRaises(MODULE.PairError):
                MODULE.check_fstab(data, UUID, "btrfs", "@B")

    def test_selinux_duplicate_or_permissive_mode_fails(self):
        MODULE.check_selinux(b"# fixture\nSELINUX=enforcing\nSELINUXTYPE=strict\n")
        for data in (b"SELINUX=permissive\nSELINUXTYPE=strict\n",
                     b"SELINUX=enforcing\nSELINUX=permissive\nSELINUXTYPE=strict\n"):
            with self.subTest(data=data), self.assertRaises(MODULE.PairError):
                MODULE.check_selinux(data)

    def test_module_free_root_needs_exact_kernel_copy_and_no_ko(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            root = base / "root"
            export = base / "export"
            for directory in (root / "etc/selinux", root / "root/secure-boot",
                              root / "lib/modules" / RELEASE, export):
                directory.mkdir(parents=True, exist_ok=True)
            (root / "etc/fstab").write_text(f"UUID={UUID} / ext4 noatime 0 1\n")
            (root / "etc/selinux/config").write_text("SELINUX=enforcing\nSELINUXTYPE=strict\n")
            for name, data in (("kernel", b"kernel bytes"),
                               ("kernel.config", b"# CONFIG_MODULES is not set\n"),
                               ("os-release", b"ID=gentoo\n")):
                (export / name).write_bytes(data)
            (root / "root/secure-boot" / f"vmlinuz-{RELEASE}").write_bytes(b"kernel bytes")
            (root / "root/secure-boot" / f"config-{RELEASE}").write_bytes(
                b"# CONFIG_MODULES is not set\n")
            (root / "etc/os-release").write_bytes(b"ID=gentoo\n")
            args = argparse.Namespace(root_tree=root, export_dir=export,
                                      root_uuid=UUID, root_fs="ext4", root_subvol=None,
                                      module_path_allowlist=None, build_cert_sha256=None,
                                      external_allowlist=None, external_certificate=None,
                                      external_cert_sha256=None)
            self.assertFalse(MODULE.check_root(args, RELEASE))
            (root / "lib/modules" / RELEASE / "stray.ko.gz").write_bytes(b"module")
            with self.assertRaisesRegex(MODULE.PairError, "loadable module"):
                MODULE.check_root(args, RELEASE)
            (root / "lib/modules" / RELEASE / "stray.ko.gz").unlink()
            (root / "root/secure-boot" / f"vmlinuz-{RELEASE}").write_bytes(b"wrong kernel")
            with self.assertRaisesRegex(MODULE.PairError, "differs from signed UKI"):
                MODULE.check_root(args, RELEASE)
            (root / "root/secure-boot" / f"vmlinuz-{RELEASE}").write_bytes(b"kernel bytes")
            (root / "lib/modules" / RELEASE).rename(root / "lib/modules/older-strict")
            with self.assertRaisesRegex(MODULE.PairError, "lacks the signed UKI's module release"):
                MODULE.check_root(args, RELEASE)
            (root / "lib/modules" / RELEASE).mkdir()
            (export / "kernel.config").write_bytes(b"CONFIG_MODULES=y\n")
            (root / "root/secure-boot" / f"config-{RELEASE}").write_bytes(b"CONFIG_MODULES=y\n")
            with self.assertRaisesRegex(MODULE.PairError, "unsigned module extension"):
                MODULE.check_root(args, RELEASE)


if __name__ == "__main__":
    unittest.main()
