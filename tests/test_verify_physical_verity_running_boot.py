"""Live physical service acceptance binds dm-verity and state mount identities."""

import importlib.util
import gzip
import hashlib
import os
import stat
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "physical_verity_running", ROOT / "scripts/verify-physical-verity-running-boot.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
HASH = "e35b193c9e0ec37b100f2634da56b717a591057f159eff032628b116a4656e3c"
PARTUUID = "e1fe58c9-4732-4853-a083-894a9a2bf462"


def boot_state(path=r"\EFI\Gentoo\B.efi", guid=PARTUUID):
    return ("BootCurrent: 000A\nBootOrder: 0001,000A\n"
            f"Boot000A* Gentoo physical B\tHD(1,GPT,{guid},0x800,0x7f000)/{path}\n"
            "Boot0001* Gentoo A\tHD(1,GPT,aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee,"
            "0x800,0x7f000)/\\EFI\\Gentoo\\A.efi\n")


class LiveVerityTests(unittest.TestCase):
    def test_current_boot_entry_binds_exact_esp_geometry_and_b_uki(self):
        geometry = (0x800, 0x7f000)
        MODULE.check_current_boot_state(boot_state(), "000a", PARTUUID, "1", geometry)
        MODULE.check_current_boot_state(
            boot_state(path=r"File(\EFI\Gentoo\B.efi)"), "000A", PARTUUID, "1", geometry)
        bad = (
            boot_state().replace("BootCurrent: 000A", "BootCurrent: 0001"),
            boot_state() + "BootCurrent: malformed\n",
            boot_state() + "BootOrder: malformed\n",
            boot_state().replace("BootOrder: 0001,000A", "BootOrder: 0001,000A,000A"),
            boot_state() + "BootNext: 0001\n",
            boot_state().replace("Boot000A*", "Boot000A "),
            boot_state() + boot_state().splitlines()[2] + "\n",
            boot_state(path=r"\EFI\BOOT\BOOTX64.EFI"),
            boot_state(path=r"\EFI\Gentoo\A.efi"),
            boot_state(guid="00000000-0000-0000-0000-000000000000"),
            boot_state().replace("HD(1,GPT", "HD(2,GPT", 1),
            boot_state().replace("0x800,0x7f000", "0x801,0x7f000", 1),
            boot_state().replace("0x800,0x7f000", "0x800,0x7e000", 1),
            boot_state(path=r"File(\EFI\Gentoo\B.efi"),
        )
        for value in bad:
            with self.subTest(value=value[-120:]), self.assertRaises(MODULE.LiveError):
                MODULE.check_current_boot_state(value, "000A", PARTUUID, "1", geometry)

    def test_a_bootstrap_binds_a_uki_and_rejects_b_entry(self):
        geometry = (0x800, 0x7f000)
        a_state = boot_state(path=r"\EFI\Gentoo\A.efi")
        MODULE.check_current_boot_state(a_state, "000A", PARTUUID, "1", geometry, "A")
        with self.assertRaisesRegex(MODULE.LiveError, "pinned ESP slot"):
            MODULE.check_current_boot_state(boot_state(), "000A", PARTUUID,
                                            "1", geometry, "A")
        with self.assertRaisesRegex(MODULE.LiveError, "invalid physical service slot"):
            MODULE.check_current_boot_state(a_state, "000A", PARTUUID,
                                            "1", geometry, "C")

    def test_a_live_manifest_requires_fixed_independent_pin(self):
        manifest = {"release": "7.3.0-gentoo-u20261027PAMD4HVZ-strict",
                    "slot": "A", "subvolume": "@physical-service-A",
                    "root_hash": HASH,
                    "luks_uuid": "391b7412-33d0-4387-a894-960de0ccd888",
                    "store_uuid": "8a1f76df-b194-4dc9-a884-f2bec8789d1c",
                    "root_uuid": "dab50f26-7014-4a96-8ae2-310b0552af8e"}
        args = SimpleNamespace(slot="A", release=manifest["release"],
                               luks_uuid=manifest["luks_uuid"],
                               store_uuid=manifest["store_uuid"],
                               root_uuid=manifest["root_uuid"],
                               luks_device=Path("/dev/disk/by-id/reviewed-part2"),
                               esp_partuuid=PARTUUID, boot_id="000A",
                               manifest_sha256="ba5145e7b5d3a23897a998aabdae3fd21ac6969dac6a3715029bcb9e010912b3",
                               cmdline_sha256="1" * 64, config_sha256="2" * 64,
                               build_cert_sha256="3" * 64, pk_sha256="4" * 64,
                               kek_sha256="5" * 64, db_sha256="6" * 64,
                               uki_sha256="7" * 64)
        with patch.object(MODULE.os, "geteuid", return_value=0), \
                patch.object(MODULE.Path, "is_symlink", return_value=True):
            MODULE.validate(args, manifest)
            args.manifest_sha256 = "0" * 64
            with self.assertRaisesRegex(MODULE.LiveError, "independently reviewed"):
                MODULE.validate(args, manifest)

    def test_forceoff_live_profiles_bind_both_slots_and_new_root(self):
        for slot in ("A", "B"):
            manifest = {
                "release": "7.3.0-gentoo-u20261028PAMD4HVZC-strict",
                "slot": slot, "subvolume": f"@physical-service-{slot}",
                "root_hash": MODULE.FORCEOFF_ROOT_HASH,
                "luks_uuid": "2ac1c163-1179-4d20-ab6c-59f697217193",
                "store_uuid": "89abecec-f409-415b-987e-005877a0ec41",
                "root_uuid": "dab50f26-7014-4a96-8ae2-310b0552af8e",
            }
            args = SimpleNamespace(
                slot=slot, forceoff_service_trial=True, release=manifest["release"],
                luks_uuid=manifest["luks_uuid"], store_uuid=manifest["store_uuid"],
                root_uuid=manifest["root_uuid"],
                luks_device=Path("/dev/disk/by-id/reviewed-part2"),
                esp_partuuid="0b07d76c-2d8a-43be-975e-0c10a77f8efa",
                boot_id="000A", manifest_sha256=MODULE.FORCEOFF_MANIFEST_SHA256[slot],
                cmdline_sha256="1" * 64, config_sha256="2" * 64,
                build_cert_sha256="3" * 64, pk_sha256="4" * 64,
                kek_sha256="5" * 64, db_sha256="6" * 64,
                uki_sha256="7" * 64)
            with self.subTest(slot=slot), patch.object(MODULE.os, "geteuid", return_value=0), \
                    patch.object(MODULE.Path, "is_symlink", return_value=True):
                MODULE.validate(args, manifest)
                args.manifest_sha256 = MODULE.FORCEOFF_MANIFEST_SHA256[
                    "B" if slot == "A" else "A"]
                with self.assertRaisesRegex(MODULE.LiveError, "force-off service differs"):
                    MODULE.validate(args, manifest)
                args.manifest_sha256 = MODULE.FORCEOFF_MANIFEST_SHA256[slot]
                manifest["root_hash"] = HASH
                with self.assertRaisesRegex(MODULE.LiveError, "force-off service differs"):
                    MODULE.validate(args, manifest)

    def test_forceoff_live_content_marker_requires_one_exact_line(self):
        old = 'NAME=Gentoo\nGENTOOSHIT_PHYSICAL_SERVICE_TRIAL="B-20261027"\n'
        new = 'NAME=Gentoo\nGENTOOSHIT_PHYSICAL_SERVICE_TRIAL="B-20261028"\n'
        MODULE.check_service_marker(old, forceoff=False)
        MODULE.check_service_marker(new, forceoff=True)
        for changed in (old, new + new.splitlines()[1] + "\n",
                        new.replace('"B-20261028"', '"B-20261028"JUNK')):
            with self.subTest(changed=changed), self.assertRaisesRegex(
                    MODULE.LiveError, "reviewed content marker"):
                MODULE.check_service_marker(changed, forceoff=True)

    def test_watchdog_b_live_profile_pins_release_root_and_signer(self):
        manifest = {
            "release": MODULE.WATCHDOG_B_RELEASE, "slot": "B",
            "subvolume": "@physical-service-B",
            "root_hash": MODULE.WATCHDOG_B_ROOT_HASH,
            "luks_uuid": "2ac1c163-1179-4d20-ab6c-59f697217193",
            "store_uuid": "89abecec-f409-415b-987e-005877a0ec41",
            "root_uuid": "dab50f26-7014-4a96-8ae2-310b0552af8e",
        }
        args = SimpleNamespace(
            slot="B", watchdog_b_trial=True, release=manifest["release"],
            luks_uuid=manifest["luks_uuid"], store_uuid=manifest["store_uuid"],
            root_uuid=manifest["root_uuid"],
            luks_device=Path("/dev/disk/by-id/reviewed-part2"),
            esp_partuuid=PARTUUID, boot_id="000A",
            manifest_sha256=MODULE.WATCHDOG_B_MANIFEST_SHA256,
            config_sha256=MODULE.WATCHDOG_B_CONFIG_SHA256,
            build_cert_sha256=MODULE.WATCHDOG_B_CERT_SHA256,
            cmdline_sha256="1" * 64, pk_sha256="4" * 64,
            kek_sha256="5" * 64, db_sha256="6" * 64,
            uki_sha256="7" * 64)
        with patch.object(MODULE.os, "geteuid", return_value=0), \
                patch.object(MODULE.Path, "is_symlink", return_value=True):
            MODULE.validate(args, manifest)
            for name, wrong, error in (("manifest_sha256", "0" * 64, "watchdog B differs"),
                                       ("config_sha256", "0" * 64, "watchdog B differs"),
                                       ("build_cert_sha256", "0" * 64, "watchdog B differs"),
                                       ("release", "7.3.0-wrong-strict", "reviewed physical service slot")):
                with self.subTest(name=name), self.assertRaisesRegex(
                        MODULE.LiveError, error):
                    original = getattr(args, name)
                    setattr(args, name, wrong)
                    try:
                        MODULE.validate(args, manifest)
                    finally:
                        setattr(args, name, original)
            manifest["root_hash"] = HASH
            with self.assertRaisesRegex(MODULE.LiveError, "watchdog B differs"):
                MODULE.validate(args, manifest)

    def test_watchdog_identity_uses_metadata_without_opening_device(self):
        with tempfile.TemporaryDirectory() as temporary:
            sysfs = Path(temporary)
            cls = sysfs / "class/watchdog/watchdog0"
            cls.mkdir(parents=True)
            (cls / "dev").write_text("251:0\n")
            pci = sysfs / "bus/pci/devices/0000:00:04.0"
            pci.mkdir(parents=True)
            (pci / "vendor").write_text("0x8086\n")
            (pci / "device").write_text("0x25ab\n")
            node = Path("/dev/watchdog0")
            info = SimpleNamespace(st_mode=stat.S_IFCHR | 0o600, st_uid=0,
                                   st_rdev=os.makedev(251, 0))
            self.assertEqual(MODULE.check_watchdog_identity(sysfs, node, info),
                             {"pci": "0000:00:04.0", "node": str(node), "dev": "251:0"})
            (cls / "dev").write_text("251:1\n")
            with self.assertRaisesRegex(MODULE.LiveError, "differs from sysfs"):
                MODULE.check_watchdog_identity(sysfs, node, info)
            (cls / "dev").write_text("251:0\n")
            (pci / "device").write_text("0x25ac\n")
            with self.assertRaisesRegex(MODULE.LiveError, "PCI watchdog identity"):
                MODULE.check_watchdog_identity(sysfs, node, info)

    def test_watchdog_b_marker_is_unique(self):
        marker = ('GENTOOSHIT_VERIFIED_RELEASE="B-wdt-trial-20261028"\n'
                  'GENTOOSHIT_PHYSICAL_SERVICE_TRIAL="B-WDT-20261028"\n')
        MODULE.check_service_marker(marker, forceoff=False, watchdog=True)
        with self.assertRaisesRegex(MODULE.LiveError, "reviewed release marker"):
            MODULE.check_service_marker(marker.replace("B-wdt-trial", "B-trial"),
                                        forceoff=False, watchdog=True)

    def test_esp_gate_rejects_wrong_uki_digest_even_with_matching_boot_entry(self):
        args = SimpleNamespace(esp=Path("/run/reviewed-esp"),
                               esp_device=Path("/dev/disk/by-id/nvme-review-part1"),
                               esp_partuuid=PARTUUID, boot_id="000A",
                               uki_sha256="a" * 64)
        with self.assertRaisesRegex(MODULE.LiveError, "invalid physical service ESP slot"):
            MODULE.check_esp_boot(SimpleNamespace(**vars(args), slot="../BOOT"))
        topology = ({"target": str(args.esp)}, (259, 1), "1", (0x800, 0x7f000), ("mount",))
        directory = SimpleNamespace(st_mode=0o040700, st_uid=0)
        with patch.object(MODULE.ESP, "check_topology", return_value=topology), \
                patch.object(MODULE.Path, "lstat", return_value=directory), \
                patch.object(MODULE.ESP, "file_sha256", return_value="b" * 64), \
                patch.object(MODULE, "run", return_value=boot_state()):
            with self.assertRaisesRegex(MODULE.LiveError, "UKI differs"):
                MODULE.check_esp_boot(args)
        with patch.object(MODULE.ESP, "check_topology", return_value=topology), \
                patch.object(MODULE.Path, "lstat", return_value=directory), \
                patch.object(MODULE.ESP, "file_sha256", return_value="a" * 64), \
                patch.object(MODULE, "run", return_value=boot_state()):
            self.assertEqual(MODULE.check_esp_boot(args), (topology, boot_state()))

    def test_gzip_embedded_verity_config_requires_builtins(self):
        raw = (ROOT / "artifacts/kernel-configs/physical-amd-pamd4-hostonly-verity-zstd.config").read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        self.assertEqual(MODULE.check_verity_config(gzip.compress(raw), digest), digest)
        changed = raw.replace(b"CONFIG_DM_VERITY=y", b"# CONFIG_DM_VERITY is not set")
        with self.assertRaises(MODULE.LiveError):
            MODULE.check_verity_config(gzip.compress(changed),
                                       hashlib.sha256(changed).hexdigest())

    def test_verity_status_requires_exact_signed_root_and_distinct_loops(self):
        manifest = {"root_hash": HASH, "data_blocks": 8388608,
                    "salt": "f" * 64}
        status = ("  type: VERITY\n  status: verified\n  mode: readonly\n"
                  "  hash type: 1\n  hash name: sha256\n  root hash: " + HASH + "\n"
                  "  data block: 4096 [bytes]\n  hash block: 4096 [bytes]\n"
                  "  hash offset: 0 [512-byte units]\n  salt: " + "f" * 64 + "\n"
                  "  data device: /dev/loop0\n  hash device: /dev/loop1\n"
                  "  data loop: /run/store/@B/root.ext4\n"
                  "  hash loop: /run/store/@B/root.hash\n")
        self.assertEqual(MODULE.verity_fields(status, manifest),
                         (Path("/dev/loop0"), Path("/dev/loop1")))
        self.assertEqual(MODULE.verity_fields(status, manifest,
                                             Path("/run/store/@B/root.ext4"),
                                             Path("/run/store/@B/root.hash")),
                         (Path("/dev/loop0"), Path("/dev/loop1")))
        for bad in (status.replace(HASH, "0" * 64),
                    status.replace("status: verified", "status: corrupted"),
                    status.replace("hash type: 1", "hash type: 0"),
                    status.replace("salt: " + "f" * 64, "salt: " + "0" * 64),
                    status.replace("/dev/loop1", "/dev/loop0"),
                    status + "  root hash: " + HASH + "\n"):
            with self.subTest(bad=bad[-95:]), self.assertRaises(MODULE.LiveError):
                MODULE.verity_fields(bad, manifest)

    def test_state_mount_rejects_wrong_source_subvolume_or_flags(self):
        path = Path("/home")
        record = {"target": "/home",
                  "source": "/dev/mapper/cryptroot[/@verity-state-v1/home]",
                  "fstype": "btrfs", "fsroot": "/@verity-state-v1/home",
                  "options": "rw,nosuid,nodev,noexec,relatime"}
        MODULE.check_mount(record, path, "btrfs", "/dev/mapper/cryptroot",
                           "/@verity-state-v1/home", {"rw", "nosuid", "nodev", "noexec"})
        for changed in ({"source": "/dev/mapper/other[/@verity-state-v1/home]"},
                        {"fsroot": "/@home"}, {"options": "rw,relatime"},
                        {"fstype": "ext4"}, {"target": "/var"}):
            with self.subTest(changed=changed), self.assertRaises(MODULE.LiveError):
                MODULE.check_mount({**record, **changed}, path, "btrfs",
                                   "/dev/mapper/cryptroot", "/@verity-state-v1/home",
                                   {"rw", "nosuid", "nodev", "noexec"})

    def test_reference_file_rejects_symlink(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "cmdline"
            path.write_bytes(b"root=UUID=reviewed ro\n")
            self.assertEqual(MODULE.regular_bytes(path, 128), b"root=UUID=reviewed ro\n")
            linked = Path(temp) / "linked"
            linked.symlink_to(path)
            with self.assertRaises(OSError):
                MODULE.regular_bytes(linked, 128)


if __name__ == "__main__":
    unittest.main()
