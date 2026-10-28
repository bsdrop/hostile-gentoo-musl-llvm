"""A physical trial must select the pinned UKI on the pinned ESP."""

import argparse
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/verify-physical-esp-slot.py"
SPEC = importlib.util.spec_from_file_location("verify_physical_esp_slot", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
PARTUUID = "ca653aaf-2df3-4ebd-83c3-a0a8250fc60e"


def state(known_path=r"\EFI\Gentoo\A.efi", candidate_path=r"\EFI\Gentoo\B.efi"):
    return ("BootCurrent: 0001\nBootOrder: 0001,0002\n"
            f"Boot0001* Gentoo A\tHD(1,GPT,{PARTUUID},0x800,0x200000)/{known_path}\n"
            f"Boot0002* Gentoo B\tHD(1,GPT,{PARTUUID},0x800,0x200000)/{candidate_path}\n")


class EspSlotTests(unittest.TestCase):
    def test_inventory_rejects_extra_loaders_stub_companions_and_unsafe_seeds(self):
        with tempfile.TemporaryDirectory() as temporary:
            esp = Path(temporary)
            for name in ("EFI", "EFI/Gentoo", "EFI/BOOT", "loader"):
                path = esp / name
                path.mkdir()
                path.chmod(0o700)
            for name in ("EFI/Gentoo/A.efi", "EFI/Gentoo/B.efi",
                         "EFI/BOOT/BOOTX64.EFI"):
                path = esp / name
                path.write_bytes(b"signed fixture")
                path.chmod(0o600)
            for name in ("loader/random-seed", "loader/boot-secret-mixin"):
                path = esp / name
                path.write_bytes(b"s" * 32)
                path.chmod(0o600)
            MODULE.check_inventory(esp, owner_uid=os.getuid())

            for name in ("EFI/Gentoo/Restored.efi", "EFI/Gentoo/A.efi.extra.d",
                         "loader/addons", "loader/credentials"):
                path = esp / name
                if name.endswith(".efi"):
                    path.write_bytes(b"extra loader")
                else:
                    path.mkdir()
                with self.subTest(extra=name), self.assertRaisesRegex(
                        MODULE.EspError, "unexpected"):
                    MODULE.check_inventory(esp, owner_uid=os.getuid())
                if path.is_dir():
                    path.rmdir()
                else:
                    path.unlink()

            seed = esp / "loader/random-seed"
            seed.write_bytes(b"short")
            with self.assertRaisesRegex(MODULE.EspError, "seed size"):
                MODULE.check_inventory(esp, owner_uid=os.getuid())
            seed.write_bytes(b"s" * 32)
            seed.chmod(0o644)
            with self.assertRaisesRegex(MODULE.EspError, "unsafe ESP entry"):
                MODULE.check_inventory(esp, owner_uid=os.getuid())
            seed.chmod(0o600)
            seed.unlink()
            seed.symlink_to("boot-secret-mixin")
            with self.assertRaisesRegex(MODULE.EspError, "unsafe ESP entry"):
                MODULE.check_inventory(esp, owner_uid=os.getuid())

    def test_boot_entries_bind_both_active_slots_to_same_gpt_partition(self):
        geometry = (0x800, 0x200000)
        MODULE.check_boot_state(state(), PARTUUID, "1", geometry, "A", "0001", "0002")
        wrapped = state(candidate_path=r"File(\EFI\Gentoo\B.efi)")
        MODULE.check_boot_state(wrapped, PARTUUID, "1", geometry, "A", "0001", "0002")
        bad_states = (
            state().replace("BootOrder: 0001,0002", "BootOrder: 0002,0001"),
            state().replace("BootOrder: 0001,0002", "BootOrder: 0001,0002,0002"),
            state().replace("BootCurrent: 0001", "BootCurrent: 0002"),
            state() + "BootCurrent: invalid\n",
            state() + "BootOrder: invalid\n",
            state().replace("Boot0002*", "Boot0002 "),
            state() + "BootNext: 0002\n",
            state().replace("Boot0002*", "Boot0003*"),
            state().replace("0x800,0x200000)/\\EFI\\Gentoo\\B", "0x800,0x200000)/\\EFI\\Gentoo\\A"),
            state().replace("Boot0002* Gentoo B\tHD(1", "Boot0002* Gentoo B\tHD(2"),
            state().replace(f"Boot0002* Gentoo B\tHD(1,GPT,{PARTUUID}",
                            "Boot0002* Gentoo B\tHD(1,GPT,00000000-0000-0000-0000-000000000000"),
            state().replace("0x800,0x200000)/\\EFI\\Gentoo\\B", "0x900,0x200000)/\\EFI\\Gentoo\\B"),
            state().replace("0x800,0x200000)/\\EFI\\Gentoo\\B", "0x800,0x100000)/\\EFI\\Gentoo\\B"),
            state().replace("0x800,0x200000)/\\EFI\\Gentoo\\B", ")/\\EFI\\Gentoo\\B"),
            state() + f"Boot0002* duplicate\tHD(1,GPT,{PARTUUID},0x800,0x200000)/\\EFI\\Gentoo\\B.efi\n",
            state(candidate_path=r"File(\EFI\Gentoo\B.efi"),
        )
        for bad in bad_states:
            with self.subTest(bad=bad), self.assertRaises(MODULE.EspError):
                MODULE.check_boot_state(bad, PARTUUID, "1", geometry, "A", "0001", "0002")

    def test_kernel_partition_geometry_and_duplicate_guid(self):
        with tempfile.TemporaryDirectory() as temporary:
            sys_root = Path(temporary)
            disk = sys_root / "devices/disk"
            part = disk / "part1"
            part.mkdir(parents=True)
            (disk / "queue").mkdir()
            (disk / "queue/logical_block_size").write_text("512\n")
            for name, value in (("partition", "1\n"), ("start", "2048\n"),
                                ("size", "2097152\n"), ("dev", "259:1\n"),
                                ("uevent", f"DEVTYPE=partition\nPARTUUID={PARTUUID}\n")):
                (part / name).write_text(value)
            (sys_root / "class/block").mkdir(parents=True)
            (sys_root / "class/block/part1").symlink_to(part)
            (sys_root / "dev/block").mkdir(parents=True)
            (sys_root / "dev/block/259:1").symlink_to(part)
            self.assertEqual(MODULE.partition_geometry((259, 1), PARTUUID, sys_root),
                             (0x800, 0x200000))
            (disk / "queue/logical_block_size").write_text("4096\n")
            self.assertEqual(MODULE.partition_geometry((259, 1), PARTUUID, sys_root),
                             (0x100, 0x40000))
            (part / "start").write_text("2049\n")
            with self.assertRaisesRegex(MODULE.EspError, "aligned"):
                MODULE.partition_geometry((259, 1), PARTUUID, sys_root)
            (part / "start").write_text("2048\n")
            second = disk / "part2"
            second.mkdir()
            (second / "uevent").write_text(f"PARTUUID={PARTUUID}\n")
            (second / "dev").write_text("259:2\n")
            (sys_root / "class/block/part2").symlink_to(second)
            with self.assertRaisesRegex(MODULE.EspError, "duplicated"):
                MODULE.partition_geometry((259, 1), PARTUUID, sys_root)

    def test_mount_gate_rejects_wrong_partition_type_source_and_rw(self):
        with tempfile.TemporaryDirectory() as temporary:
            esp = Path(temporary)
            device = Path("/dev/disk/by-id/nvme-test-part1")
            record = {"target": str(esp), "source": "/dev/nvme0n1p1",
                      "fstype": "vfat", "fsroot": "/", "options": "ro,fmask=0077"}
            def run(command):
                if command[0] == "findmnt":
                    return json.dumps({"filesystems": [record]})
                return f"{MODULE.ESP_TYPE} 1"
            with patch.object(MODULE, "run", side_effect=run), \
                    patch.object(MODULE, "block_id", return_value=(259, 1)), \
                    patch.object(MODULE, "partition_geometry", return_value=(0x800, 0x200000)), \
                    patch.object(MODULE, "check_exclusive_readonly_mount", return_value=("mount",)):
                self.assertEqual(MODULE.check_topology(esp, device, PARTUUID)[2], "1")
                record["options"] = "rw,fmask=0077"
                with self.assertRaisesRegex(MODULE.EspError, "read-only"):
                    MODULE.check_topology(esp, device, PARTUUID)
                record["options"] = "ro,fmask=0077"
                record["fstype"] = "ext4"
                with self.assertRaisesRegex(MODULE.EspError, "filesystem"):
                    MODULE.check_topology(esp, device, PARTUUID)
            record["fstype"] = "vfat"
            with patch.object(MODULE, "run", side_effect=run), \
                    patch.object(MODULE, "block_id", side_effect=[(259, 1), (259, 2)]), \
                    patch.object(MODULE, "partition_geometry", return_value=(0x800, 0x200000)), \
                    patch.object(MODULE, "check_exclusive_readonly_mount", return_value=("mount",)):
                with self.assertRaisesRegex(MODULE.EspError, "not the reviewed"):
                    MODULE.check_topology(esp, device, PARTUUID)

    def test_verifier_rechecks_mount_and_firmware_after_hashing(self):
        with tempfile.TemporaryDirectory() as temporary:
            esp = Path(temporary)
            for directory in (esp / "EFI/Gentoo", esp / "EFI/BOOT"):
                directory.mkdir(parents=True)
            args = argparse.Namespace(esp=esp,
                                      esp_device=Path("/dev/disk/by-id/nvme-test-part1"),
                                      esp_partuuid=PARTUUID, known_slot="A",
                                      known_boot_id="0001", candidate_boot_id="0002",
                                      known_sha256="a" * 64, candidate_sha256="b" * 64)
            topology = ({"target": str(esp), "options": "ro"}, (259, 1), "1",
                        (0x800, 0x200000), ("mount",))
            with patch.object(MODULE, "check_topology", return_value=topology), \
                    patch.object(MODULE, "check_inventory") as inventory, \
                    patch.object(MODULE, "file_sha256", side_effect=["a" * 64, "b" * 64,
                                                                    "a" * 64]), \
                    patch.object(MODULE, "run", side_effect=[state(), state()]):
                MODULE.verify(args)
                self.assertEqual(inventory.call_count, 2)
            with patch.object(MODULE, "check_topology",
                              side_effect=[topology, (topology[0], (259, 2), "1")]), \
                    patch.object(MODULE, "check_inventory"), \
                    patch.object(MODULE, "file_sha256", side_effect=["a" * 64, "b" * 64,
                                                                    "a" * 64]), \
                    patch.object(MODULE, "run", return_value=state()):
                with self.assertRaisesRegex(MODULE.EspError, "identity changed"):
                    MODULE.verify(args)
            with patch.object(MODULE, "check_topology", return_value=topology), \
                    patch.object(MODULE, "check_inventory"), \
                    patch.object(MODULE, "file_sha256", side_effect=["a" * 64, "b" * 64,
                                                                    "a" * 64]), \
                    patch.object(MODULE, "run", side_effect=[state(), state() + "BootNext: 0002\n"]):
                with self.assertRaisesRegex(MODULE.EspError, "state changed"):
                    MODULE.verify(args)


if __name__ == "__main__":
    unittest.main()
