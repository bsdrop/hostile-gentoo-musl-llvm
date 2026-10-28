#!/usr/bin/env python3
"""Offline, read-only data and hash-tree gate for a physical dm-verity slot.

The separately retained manifest digest is the trust anchor. The default
mode also binds a read-only mount to the reviewed LUKS/Btrfs device chain.
This checks a candidate before signing; it does not boot or authorize it.
"""

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mount_isolation import MountIsolationError, check_exclusive_readonly_mount


UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z")
HEX = re.compile(r"[0-9a-f]{64}\Z")
RELEASE = re.compile(r"[A-Za-z0-9._+-]+-strict\Z")
SUBVOLUME = re.compile(r"@[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
NAMES = ("format", "release", "slot", "luks_uuid", "store_uuid", "root_uuid",
         "subvolume", "data_file", "data_bytes", "hash_file", "hash_bytes",
         "hash_sha256", "data_blocks", "salt", "root_hash")
MAX_MANIFEST = 4096
MAX_DATA_BYTES = 16 * 1024**4
MAX_HASH_BYTES = 1024**4


class CandidateError(Exception):
    """A candidate differs from the independently retained manifest."""


def regular(path: Path, label: str) -> os.stat_result:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise CandidateError(f"{label} must be a non-linked regular file")
    if info.st_uid != os.geteuid() or info.st_mode & 0o022:
        raise CandidateError(f"{label} must be owned by the operator and not group/other writable")
    return info


def digest_file(path: Path, limit: int) -> str:
    result = hashlib.sha256()
    seen = 0
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        before = os.fstat(fd)
        if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or
                before.st_uid != os.geteuid() or before.st_mode & 0o022 or
                before.st_size > limit):
            raise CandidateError(f"unsafe or oversized candidate file: {path}")
        while block := os.read(fd, 1024 * 1024):
            seen += len(block)
            if seen > limit:
                raise CandidateError(f"file exceeds the reviewed size limit: {path}")
            result.update(block)
        after = os.fstat(fd)
        if (seen != before.st_size or
                any(getattr(before, field) != getattr(after, field) for field in
                    ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns"))):
            raise CandidateError(f"candidate file changed during hashing: {path}")
    finally:
        os.close(fd)
    return result.hexdigest()


def read_manifest(path: Path) -> tuple[bytes, os.stat_result]:
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        before = os.fstat(fd)
        if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or
                before.st_uid != os.geteuid() or before.st_mode & 0o022 or
                before.st_size > MAX_MANIFEST):
            raise CandidateError("manifest is unsafe or oversized")
        data = os.read(fd, MAX_MANIFEST + 1)
        after = os.fstat(fd)
        if len(data) != before.st_size or any(
                getattr(before, field) != getattr(after, field) for field in
                ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns")):
            raise CandidateError("manifest changed during inspection")
        return data, before
    finally:
        os.close(fd)


def parse_manifest(data: bytes) -> dict[str, str | int]:
    if len(data) > MAX_MANIFEST or not data.endswith(b"\n") or b"\r" in data or b"\0" in data:
        raise CandidateError("manifest length or encoding is invalid")
    try:
        lines = data.decode("ascii").splitlines()
    except UnicodeDecodeError as error:
        raise CandidateError("manifest must be ASCII") from error
    if len(lines) != len(NAMES):
        raise CandidateError("manifest must have the exact physical-file-v1 field count")
    values: dict[str, str | int] = {}
    for name, line in zip(NAMES, lines, strict=True):
        prefix = name + "="
        if not line.startswith(prefix):
            raise CandidateError(f"manifest field out of order or missing: {name}")
        values[name] = line.removeprefix(prefix)
    if values["format"] != "physical-file-v1" or values["slot"] not in ("A", "B"):
        raise CandidateError("manifest format or slot is unsupported")
    if not RELEASE.fullmatch(values["release"]):
        raise CandidateError("manifest release is not a final strict kernel")
    uuids = (values["luks_uuid"], values["store_uuid"], values["root_uuid"])
    if (any(not UUID.fullmatch(value) or value == "00000000-0000-0000-0000-000000000000"
            for value in uuids) or len(set(uuids)) != len(uuids)):
        raise CandidateError("manifest storage UUIDs are malformed, zero or reused")
    if not SUBVOLUME.fullmatch(values["subvolume"]) or values["subvolume"] in (
            "@home", "@swap", "@snapshots"):
        raise CandidateError("manifest subvolume is unsafe")
    if values["data_file"] != "root.ext4" or values["hash_file"] != "root.hash":
        raise CandidateError("manifest image names differ from the reviewed layout")
    for name, maximum in (("data_bytes", MAX_DATA_BYTES), ("hash_bytes", MAX_HASH_BYTES),
                          ("data_blocks", MAX_DATA_BYTES // 4096)):
        raw = values[name]
        if not re.fullmatch(r"[1-9][0-9]{0,15}", raw):
            raise CandidateError(f"manifest {name} is malformed")
        number = int(raw)
        if number > maximum:
            raise CandidateError(f"manifest {name} exceeds the physical profile limit")
        values[name] = number
    if (values["data_bytes"] < 4 * 1024 * 1024 or values["data_bytes"] % 4096 or
            values["hash_bytes"] < 4096 or values["hash_bytes"] % 4096 or
            values["data_blocks"] != values["data_bytes"] // 4096):
        raise CandidateError("manifest data/hash geometry is inconsistent")
    for name in ("hash_sha256", "salt", "root_hash"):
        if not HEX.fullmatch(values[name]):
            raise CandidateError(f"manifest {name} is malformed")
    return values


def command(argv: list[str], label: str, timeout: int = 60) -> str:
    try:
        result = subprocess.run(argv, capture_output=True, text=True, timeout=timeout,
                                check=False)
    except subprocess.TimeoutExpired as error:
        raise CandidateError(f"{label} timed out") from error
    if len(result.stdout) > 65536 or len(result.stderr) > 65536:
        raise CandidateError(f"{label} produced excessive output")
    if result.returncode:
        raise CandidateError(f"{label} failed: {(result.stderr or result.stdout).strip()[-300:]}")
    return result.stdout.strip()


def check_ext4_image(path: Path, image_bytes: int, root_uuid: str) -> None:
    """Read the pinned image superblock without widening its SELinux label.

    blkid runs in fsadm_t under strict policy and cannot read the image's
    narrower lvm_var_lib_t label, while the verity tool can. The fixed
    superblock fields are enough to bind the signed image to this profile.
    """
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        before = os.fstat(fd)
        block = os.pread(fd, 1024, 1024)
        after = os.fstat(fd)
    finally:
        os.close(fd)
    fields = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns")
    if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or
            before.st_size != image_bytes or len(block) != 1024 or
            any(getattr(before, name) != getattr(after, name) for name in fields)):
        raise CandidateError("data image changed during ext4 superblock inspection")
    if block[56:58] != b"\x53\xef" or not int.from_bytes(block[96:100], "little") & 0x40:
        raise CandidateError("data image ext4 magic or extents feature differs")
    log_block_size = int.from_bytes(block[24:28], "little")
    blocks = int.from_bytes(block[4:8], "little") | (int.from_bytes(block[336:340], "little") << 32)
    if log_block_size > 6 or blocks * (1024 << log_block_size) != image_bytes:
        raise CandidateError("data image ext4 geometry differs from the manifest")
    if str(uuid.UUID(bytes=block[104:120])) != root_uuid:
        raise CandidateError("data image UUID differs from the manifest")


def block_id(path: Path) -> tuple[int, int]:
    info = path.stat()
    if not stat.S_ISBLK(info.st_mode):
        raise CandidateError(f"expected one block device: {path}")
    return os.major(info.st_rdev), os.minor(info.st_rdev)


def check_store_mount_record(record: dict, store: Path, mapper: Path) -> Path:
    source = record.get("source")
    options = record.get("options")
    if (record.get("target") != str(store) or record.get("fstype") != "btrfs" or
            record.get("fsroot") != "/" or not isinstance(source, str) or
            source.split("[", 1)[0] != str(mapper) or
            ("[" in source and not source.endswith("[/]")) or
            not isinstance(options, str) or "ro" not in options.split(",")):
        raise CandidateError("store is not the top-level read-only Btrfs mapper mount")
    return Path(source.split("[", 1)[0])


def check_storage(args: argparse.Namespace, values: dict[str, str | int]) -> tuple:
    """Bind the read-only top-level store mount to one reviewed LUKS device."""
    store = args.store_mount
    mapper = args.mapper_device
    luks = args.luks_device
    if (os.geteuid() != 0 or store is None or mapper is None or luks is None or
            not store.is_absolute() or store.is_symlink() or
            not store.is_dir() or store.resolve() != store or
            args.slot_dir.parent != store or
            mapper.parent != Path("/dev/mapper") or
            not re.fullmatch(r"[A-Za-z0-9._+-]+", mapper.name) or
            luks.parent != Path("/dev/disk/by-id") or not luks.is_symlink()):
        raise CandidateError("physical store needs root, a real mountpoint, direct slot and reviewed devices")
    mountinfo = check_exclusive_readonly_mount(store, "btrfs")
    try:
        records = json.loads(command(
            ["findmnt", "--json", "--mountpoint", str(store),
             "--output", "TARGET,SOURCE,FSTYPE,FSROOT,OPTIONS"],
            "store mount lookup"))["filesystems"]
    except (ValueError, KeyError, TypeError) as error:
        raise CandidateError("store mount inventory is malformed") from error
    if not isinstance(records, list) or len(records) != 1 or not isinstance(records[0], dict):
        raise CandidateError("expected exactly one store mount")
    record = records[0]
    mount_source = check_store_mount_record(record, store, mapper)
    mapper_id = block_id(mapper)
    luks_id = block_id(luks)
    if block_id(mount_source) != mapper_id:
        raise CandidateError("store mount differs from the reviewed LUKS mapper")
    dm = Path(f"/sys/dev/block/{mapper_id[0]}:{mapper_id[1]}")
    expected_dm = f"CRYPT-LUKS2-{str(values['luks_uuid']).replace('-', '')}-{mapper.name}"
    if ((dm / "dm/name").read_text().strip() != mapper.name or
            (dm / "dm/uuid").read_text().strip() != expected_dm):
        raise CandidateError("store mapper is not the reviewed LUKS2 mapping")
    slaves = list((dm / "slaves").iterdir())
    if len(slaves) != 1 or (slaves[0] / "dev").read_text().strip() != f"{luks_id[0]}:{luks_id[1]}":
        raise CandidateError("store mapper has an unreviewed backing device")
    for uuid, expected in ((values["luks_uuid"], luks_id),
                           (values["store_uuid"], mapper_id)):
        if block_id(Path("/dev/disk/by-uuid") / uuid) != expected:
            raise CandidateError("store UUID alias differs from the reviewed device chain")
    if (command(["cryptsetup", "luksUUID", str(luks)], "LUKS UUID") != values["luks_uuid"] or
            command(["blkid", "-s", "TYPE", "-o", "value", str(mapper)],
                    "store filesystem type") != "btrfs" or
            command(["blkid", "-s", "UUID", "-o", "value", str(mapper)],
                    "store filesystem UUID") != values["store_uuid"]):
        raise CandidateError("store LUKS header or Btrfs identity differs")
    devices = list((Path("/sys/fs/btrfs") / values["store_uuid"] / "devices").iterdir())
    if len(devices) != 1 or devices[0].name != mapper.resolve().name:
        raise CandidateError("store Btrfs filesystem spans a different or multiple devices")
    if command(["btrfs", "property", "get", "-ts", str(args.slot_dir), "ro"],
               "candidate subvolume property") != "ro=true":
        raise CandidateError("candidate is not a read-only Btrfs subvolume")
    return record, mapper_id, luks_id, mountinfo


def verify(args: argparse.Namespace) -> dict[str, str | int]:
    if not HEX.fullmatch(args.manifest_sha256):
        raise CandidateError("independent manifest SHA-256 pin is malformed")
    if args.slot not in ("A", "B") or not RELEASE.fullmatch(args.release):
        raise CandidateError("independent slot or release is malformed")
    for name in ("luks_uuid", "store_uuid", "root_uuid"):
        if not UUID.fullmatch(getattr(args, name)):
            raise CandidateError(f"independent {name} is malformed")
    manifest_info = regular(args.manifest, "manifest")
    data, opened_info = read_manifest(args.manifest)
    if (manifest_info.st_dev, manifest_info.st_ino) != (opened_info.st_dev, opened_info.st_ino):
        raise CandidateError("manifest path changed before inspection")
    if hashlib.sha256(data).hexdigest() != args.manifest_sha256:
        raise CandidateError("manifest differs from the independent SHA-256 pin")
    values = parse_manifest(data)
    for name in ("slot", "release", "luks_uuid", "store_uuid", "root_uuid"):
        if values[name] != getattr(args, name):
            raise CandidateError(f"manifest {name} differs from the independent inventory")
    slot_dir = args.slot_dir
    if slot_dir.is_symlink() or not slot_dir.is_dir() or slot_dir.name != values["subvolume"]:
        raise CandidateError("candidate slot directory differs from the manifest")
    storage_before = None if args.file_only else check_storage(args, values)
    image = slot_dir / values["data_file"]
    tree = slot_dir / values["hash_file"]
    image_info = regular(image, "data image")
    tree_info = regular(tree, "hash tree")
    if image_info.st_size != values["data_bytes"]:
        raise CandidateError("data image size differs from the manifest")
    if tree_info.st_size != values["hash_bytes"]:
        raise CandidateError("hash tree size differs from the manifest")
    if digest_file(tree, values["hash_bytes"]) != values["hash_sha256"]:
        raise CandidateError("hash tree differs from the manifest")
    data_sha256 = digest_file(image, values["data_bytes"])
    check_ext4_image(image, values["data_bytes"], values["root_uuid"])
    command(["veritysetup", "--no-superblock", "--format=1", "--hash=sha256",
             "--data-block-size=4096", "--hash-block-size=4096",
             f"--data-blocks={values['data_blocks']}", f"--salt={values['salt']}",
             "verify", str(image), str(tree), values["root_hash"]],
            "complete dm-verity data verification", timeout=3600)
    def unchanged(before: os.stat_result, after: os.stat_result) -> bool:
        return all(getattr(before, field) == getattr(after, field) for field in
                   ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns"))

    if (not unchanged(image_info, regular(image, "data image")) or
            not unchanged(tree_info, regular(tree, "hash tree")) or
            digest_file(image, values["data_bytes"]) != data_sha256 or
            digest_file(tree, values["hash_bytes"]) != values["hash_sha256"] or
            not unchanged(manifest_info, regular(args.manifest, "manifest")) or
            digest_file(args.manifest, MAX_MANIFEST) != args.manifest_sha256):
        raise CandidateError("candidate or manifest changed during verification")
    if not args.file_only and check_storage(args, values) != storage_before:
        raise CandidateError("reviewed storage chain changed during verification")
    return {"format": values["format"], "slot": values["slot"],
            "release": values["release"], "luks_uuid": values["luks_uuid"],
            "store_uuid": values["store_uuid"], "root_uuid": values["root_uuid"],
            "manifest_sha256": args.manifest_sha256,
            "root_hash": values["root_hash"], "data_sha256": data_sha256,
            "data_bytes": values["data_bytes"],
            "hash_bytes": values["hash_bytes"],
            "verified": "complete-data-and-tree" if args.file_only else
            "complete-data-tree-and-readonly-luks-store"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--slot-dir", type=Path, required=True)
    parser.add_argument("--store-mount", type=Path,
                        help="read-only top-level Btrfs mount for the physical gate")
    parser.add_argument("--mapper-device", type=Path,
                        help="reviewed /dev/mapper/NAME containing the store")
    parser.add_argument("--luks-device", type=Path,
                        help="independently inventoried /dev/disk/by-id/ LUKS partition")
    parser.add_argument("--file-only", action="store_true",
                        help="test/copied-file mode; does not verify physical storage")
    parser.add_argument("--slot", required=True)
    parser.add_argument("--release", required=True)
    for name in ("luks_uuid", "store_uuid", "root_uuid"):
        parser.add_argument("--" + name.replace("_", "-"), required=True)
    args = parser.parse_args()
    try:
        report = verify(args)
    except (CandidateError, MountIsolationError, OSError, ValueError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
