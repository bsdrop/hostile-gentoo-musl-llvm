"""Physical candidate pins and complete dm-verity verification."""

import argparse
import hashlib
import importlib.util
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "physical_verity_candidate", ROOT / "scripts/verify-physical-verity-candidate.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
LUKS = "506514ef-8692-449b-9ee6-6d6114f2160e"
STORE = "7562d444-b585-4afb-9228-09dfa5e1965f"
ROOT_UUID = "c79fc6ea-9606-40ae-9e4e-5c0067e680f6"
RELEASE = "7.3.0-gentoo-physical-verity-strict"
SALT = "ab" * 32


def manifest(root_hash: str, tree_hash: str, tree_size: int) -> bytes:
    return (f"format=physical-file-v1\nrelease={RELEASE}\nslot=B\n"
            f"luks_uuid={LUKS}\nstore_uuid={STORE}\nroot_uuid={ROOT_UUID}\n"
            "subvolume=@physical-B\ndata_file=root.ext4\ndata_bytes=4194304\n"
            f"hash_file=root.hash\nhash_bytes={tree_size}\nhash_sha256={tree_hash}\n"
            f"data_blocks=1024\nsalt={SALT}\nroot_hash={root_hash}\n").encode()


class PhysicalVerityCandidateTests(unittest.TestCase):
    def test_store_mount_must_be_top_level_readonly_mapper(self):
        store = Path("/mnt/reviewed-store")
        mapper = Path("/dev/mapper/cryptroot")
        record = {"target": str(store), "source": str(mapper) + "[/]",
                  "fstype": "btrfs", "fsroot": "/", "options": "ro,nosuid,nodev"}
        self.assertEqual(MODULE.check_store_mount_record(record, store, mapper), mapper)
        for changed in ({"source": "/dev/mapper/other[/]"},
                        {"source": str(mapper) + "[/@B]"},
                        {"fsroot": "/@B"}, {"options": "rw,nosuid"},
                        {"options": ["ro"]}, {"fstype": "ext4"}):
            with self.subTest(changed=changed), self.assertRaises(MODULE.CandidateError):
                MODULE.check_store_mount_record({**record, **changed}, store, mapper)

    def test_strict_manifest_rejects_geometry_and_identity_aliases(self):
        base = manifest("1" * 64, "2" * 64, 4096)
        self.assertEqual(MODULE.parse_manifest(base)["data_blocks"], 1024)
        for bad in (base.replace(b"data_blocks=1024", b"data_blocks=1023"),
                    base.replace(b"store_uuid=" + STORE.encode(),
                                 b"store_uuid=" + LUKS.encode()),
                    base.replace(b"slot=B", b"slot=C"),
                    base.replace(b"subvolume=@physical-B", b"subvolume=@home"),
                    base.replace(b"data_file=root.ext4", b"data_file=../root.ext4"),
                    base + b"root_hash=" + b"0" * 64 + b"\n"):
            with self.subTest(bad=bad[-80:]), self.assertRaises(MODULE.CandidateError):
                MODULE.parse_manifest(bad)

    @unittest.skipUnless(shutil.which("mkfs.ext4") and shutil.which("veritysetup"),
                         "requires e2fsprogs and cryptsetup")
    def test_real_ext4_tree_and_data_corruption(self):
        with tempfile.TemporaryDirectory() as work:
            work = Path(work)
            slot = work / "@physical-B"
            slot.mkdir()
            image = slot / "root.ext4"
            tree = slot / "root.hash"
            with image.open("wb") as stream:
                stream.truncate(4194304)
            subprocess.run(["mkfs.ext4", "-q", "-F", "-U", ROOT_UUID, str(image)],
                           check=True, capture_output=True)
            result = subprocess.run([
                "veritysetup", "--no-superblock", "--format=1", "--hash=sha256",
                "--data-block-size=4096", "--hash-block-size=4096",
                "--data-blocks=1024", f"--salt={SALT}", "format", str(image), str(tree)],
                check=True, capture_output=True, text=True)
            root_hash = re.search(r"(?m)^Root hash:\s*([0-9a-f]{64})$", result.stdout)
            self.assertIsNotNone(root_hash, result.stdout)
            payload = manifest(root_hash[1], hashlib.sha256(tree.read_bytes()).hexdigest(),
                               tree.stat().st_size)
            record = work / "manifest"
            record.write_bytes(payload)
            record.chmod(0o600)
            args = argparse.Namespace(manifest=record,
                                      manifest_sha256=hashlib.sha256(payload).hexdigest(),
                                      slot_dir=slot, slot="B", release=RELEASE,
                                      luks_uuid=LUKS, store_uuid=STORE, root_uuid=ROOT_UUID,
                                      file_only=True, store_mount=None,
                                      mapper_device=None, luks_device=None)
            report = MODULE.verify(args)
            self.assertEqual(report["verified"], "complete-data-and-tree")
            with image.open("r+b") as stream:
                stream.seek(1024 + 56)
                magic = stream.read(2)
                stream.seek(1024 + 56)
                stream.write(b"\0\0")
            with self.assertRaisesRegex(MODULE.CandidateError, "ext4 magic"):
                MODULE.verify(args)
            with image.open("r+b") as stream:
                stream.seek(1024 + 56)
                stream.write(magic)
                stream.seek(1024 + 104)
                fs_uuid = stream.read(16)
                stream.seek(1024 + 104)
                stream.write(b"\0" * 16)
            with self.assertRaisesRegex(MODULE.CandidateError, "UUID differs"):
                MODULE.verify(args)
            with image.open("r+b") as stream:
                stream.seek(1024 + 104)
                stream.write(fs_uuid)
                stream.seek(1024 + 24)
                block_size = stream.read(4)
                stream.seek(1024 + 24)
                stream.write(b"\xff" * 4)
            with self.assertRaisesRegex(MODULE.CandidateError, "ext4 geometry"):
                MODULE.verify(args)
            with image.open("r+b") as stream:
                stream.seek(1024 + 24)
                stream.write(block_size)
            with self.assertRaisesRegex(MODULE.CandidateError, "physical store needs root"):
                MODULE.verify(argparse.Namespace(**{**vars(args), "file_only": False}))
            with image.open("r+b") as stream:
                stream.seek(2 * 1024 * 1024)
                stream.write(b"corrupted data")
            with self.assertRaisesRegex(MODULE.CandidateError, "dm-verity"):
                MODULE.verify(args)
            with image.open("r+b") as stream:
                stream.seek(2 * 1024 * 1024)
                stream.write(b"\0" * len(b"corrupted data"))
            MODULE.verify(args)
            with self.assertRaisesRegex(MODULE.CandidateError, "independent SHA-256"):
                MODULE.verify(argparse.Namespace(**{**vars(args),
                                                    "manifest_sha256": "0" * 64}))
            with tree.open("r+b") as stream:
                stream.seek(0)
                stream.write(b"corrupted hash tree")
            with self.assertRaisesRegex(MODULE.CandidateError, "hash tree differs"):
                MODULE.verify(args)
            tree.rename(slot / "saved-tree")
            tree.symlink_to("saved-tree")
            with self.assertRaisesRegex(MODULE.CandidateError, "non-linked regular"):
                MODULE.verify(args)


if __name__ == "__main__":
    unittest.main()
