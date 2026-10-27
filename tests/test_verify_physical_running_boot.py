"""The live physical gate binds firmware, command line and root identities."""

import argparse
import gzip
import hashlib
import importlib.util
import json
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "verify_physical_running_boot", ROOT / "scripts/verify-physical-running-boot.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
LUKS = "506514ef-8692-449b-9ee6-6d6114f2160e"
ROOT_UUID = "7562d444-b585-4afb-9228-09dfa5e1965f"
CONFIG = ROOT / "artifacts/kernel-configs/physical-amd-pamd4-hostonly-verity-zstd.config"


def args(**changed):
    values = dict(release="7.3.0-gentoo-u20261027PAMD4HVZ-strict",
                  luks_uuid=LUKS, root_uuid=ROOT_UUID, root_fs="ext4",
                  root_subvol=None, luks_device=Path("/dev/disk/by-id/reviewed-part2"),
                  config_sha256=hashlib.sha256(CONFIG.read_bytes()).hexdigest(),
                  pk_cert=Path("/reviewed/PK.crt"), pk_sha256="1" * 64,
                  kek_cert=Path("/reviewed/KEK.crt"), kek_sha256="2" * 64,
                  db_cert=Path("/reviewed/db.crt"), db_sha256="3" * 64)
    values.update(changed)
    return argparse.Namespace(**values)


class PhysicalRunningBootTests(unittest.TestCase):
    def test_independent_storage_inputs_are_required(self):
        with patch.object(Path, "is_symlink", return_value=True):
            MODULE.validate_inputs(args())
            for changed in ({"luks_uuid": ROOT_UUID},
                            {"root_uuid": MODULE.ZERO_UUID},
                            {"root_uuid": ROOT_UUID.upper()},
                            {"config_sha256": "A" * 64},
                            {"root_subvol": "@"},
                            {"root_fs": "btrfs", "root_subvol": "@home"}):
                with self.subTest(changed=changed), self.assertRaises(MODULE.BootError):
                    MODULE.validate_inputs(args(**changed))
        with self.assertRaisesRegex(MODULE.BootError, "by-id"):
            MODULE.validate_inputs(args(luks_device=Path("/dev/nvme0n1p2")))

    def test_exact_signed_command_line_has_no_override(self):
        template = (ROOT / "config/secure-boot.cmdline.template").read_bytes()
        valid = template.replace(b"__LUKS_UUID__", LUKS.encode()).replace(
            b"__ROOT_UUID__", ROOT_UUID.encode())
        MODULE.check_cmdline(valid, LUKS, ROOT_UUID, "ext4", None)
        for changed in (valid.replace(b" ro\n", b" rw\n"),
                        valid.replace(ROOT_UUID.encode(), LUKS.encode()),
                        valid + b"selinux=0\n", valid + b"\0"):
            with self.subTest(changed=changed[-30:]), self.assertRaises(MODULE.BootError):
                MODULE.check_cmdline(changed, LUKS, ROOT_UUID, "ext4", None)
        btrfs = (ROOT / "config/secure-boot-btrfs.cmdline.template").read_bytes()
        btrfs = btrfs.replace(b"__LUKS_UUID__", LUKS.encode()).replace(
            b"__ROOT_UUID__", ROOT_UUID.encode()).replace(b"subvol=@ ro", b"subvol=@B ro")
        MODULE.check_cmdline(btrfs, LUKS, ROOT_UUID, "btrfs", "@B")

    def test_running_embedded_config_matches_reviewed_binary_build(self):
        raw = CONFIG.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        self.assertEqual(MODULE.check_config(gzip.compress(raw), digest, "ext4"), digest)
        with self.assertRaisesRegex(MODULE.BootError, "independent SHA-256"):
            MODULE.check_config(gzip.compress(raw), "0" * 64, "ext4")
        with self.assertRaisesRegex(MODULE.BootError, "trailing data"):
            MODULE.check_config(gzip.compress(raw) + b"extra", digest, "ext4")
        with self.assertRaisesRegex(MODULE.BootError, "strict root"):
            changed = raw.replace(b"CONFIG_DM_CRYPT=y", b"# CONFIG_DM_CRYPT is not set")
            MODULE.check_config(gzip.compress(changed), hashlib.sha256(changed).hexdigest(),
                                "ext4")

    def test_root_mount_must_be_one_expected_mapper_and_subvolume(self):
        record = {"target": "/", "source": "/dev/mapper/cryptroot",
                  "fstype": "ext4", "fsroot": "/", "options": "rw,noatime"}
        self.assertEqual(MODULE.parse_mount(json.dumps({"filesystems": [record]}),
                                            "ext4", None), record["source"])
        btrfs = {**record, "source": "/dev/mapper/cryptroot[/@B]",
                 "fstype": "btrfs", "fsroot": "/@B"}
        self.assertEqual(MODULE.check_mount(btrfs, "btrfs", "@B"), btrfs["source"])
        for bad in ({**record, "source": "/dev/vda2"},
                    {**record, "source": "/dev/mapper/cryptroot[/]"},
                    {**record, "fsroot": "/@B"},
                    {**btrfs, "source": "/dev/mapper/cryptroot[/@A]"}):
            with self.subTest(bad=bad), self.assertRaises(MODULE.BootError):
                MODULE.check_mount(bad, bad["fstype"],
                                   "@B" if bad["fstype"] == "btrfs" else None)
        with self.assertRaisesRegex(MODULE.BootError, "exactly one"):
            MODULE.parse_mount(json.dumps({"filesystems": [record, record]}), "ext4", None)

    def test_audit_loss_or_disabled_status_fails(self):
        valid = "enabled 1\nlost 0\nbacklog 0\nbacklog_limit 8192\n"
        self.assertEqual(MODULE.check_audit(valid),
                         {"enabled": 1, "lost": 0, "backlog": 0})
        for changed in (valid.replace("lost 0", "lost 1"),
                        valid.replace("enabled 1", "enabled 0"),
                        valid + "lost 0\n"):
            with self.subTest(changed=changed), self.assertRaises(MODULE.BootError):
                MODULE.check_audit(changed)

    def test_cryptsetup_status_selects_exact_backing_device(self):
        text = "/dev/mapper/cryptroot is active.\n  type: LUKS2\n  device: /dev/nvme0n1p2\n"
        def identity(path):
            return (259, 2) if str(path) in ("/dev/nvme0n1p2",
                                              "/dev/disk/by-id/reviewed-part2") else (1, 1)
        with patch.object(MODULE, "block_id", side_effect=identity), \
                patch.object(MODULE, "run", return_value=LUKS):
            MODULE.check_crypt_status(text, args().luks_device, LUKS)
            for bad in (text.replace("LUKS2", "PLAIN"),
                        text.replace("/dev/nvme0n1p2", "/dev/vda2"),
                        text + "  device: /dev/nvme0n1p2\n"):
                with self.subTest(bad=bad), self.assertRaises(MODULE.BootError):
                    MODULE.check_crypt_status(bad, args().luks_device, LUKS)


if __name__ == "__main__":
    unittest.main()
