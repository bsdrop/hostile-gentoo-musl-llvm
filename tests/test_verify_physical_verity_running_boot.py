"""Live physical service acceptance binds dm-verity and state mount identities."""

import importlib.util
import gzip
import hashlib
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "physical_verity_running", ROOT / "scripts/verify-physical-verity-running-boot.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
HASH = "e35b193c9e0ec37b100f2634da56b717a591057f159eff032628b116a4656e3c"


class LiveVerityTests(unittest.TestCase):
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
