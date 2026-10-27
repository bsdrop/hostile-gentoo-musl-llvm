#!/usr/bin/env python3
"""Offline, read-only data and hash-tree gate for a physical dm-verity slot.

The separately retained manifest digest is the trust anchor. This checks a
candidate before signing; it does not prove the LUKS/Btrfs device or boot it.
"""

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path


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
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            seen += len(block)
            if seen > limit:
                raise CandidateError(f"file exceeds the reviewed size limit: {path}")
            result.update(block)
    return result.hexdigest()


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


def verify(args: argparse.Namespace) -> dict[str, str | int]:
    if not HEX.fullmatch(args.manifest_sha256):
        raise CandidateError("independent manifest SHA-256 pin is malformed")
    if args.slot not in ("A", "B") or not RELEASE.fullmatch(args.release):
        raise CandidateError("independent slot or release is malformed")
    for name in ("luks_uuid", "store_uuid", "root_uuid"):
        if not UUID.fullmatch(getattr(args, name)):
            raise CandidateError(f"independent {name} is malformed")
    manifest_info = regular(args.manifest, "manifest")
    if manifest_info.st_size > MAX_MANIFEST:
        raise CandidateError("manifest exceeds its size limit")
    with args.manifest.open("rb") as stream:
        data = stream.read(MAX_MANIFEST + 1)
    if len(data) > MAX_MANIFEST:
        raise CandidateError("manifest exceeds its size limit")
    if hashlib.sha256(data).hexdigest() != args.manifest_sha256:
        raise CandidateError("manifest differs from the independent SHA-256 pin")
    values = parse_manifest(data)
    for name in ("slot", "release", "luks_uuid", "store_uuid", "root_uuid"):
        if values[name] != getattr(args, name):
            raise CandidateError(f"manifest {name} differs from the independent inventory")
    slot_dir = args.slot_dir
    if slot_dir.is_symlink() or not slot_dir.is_dir() or slot_dir.name != values["subvolume"]:
        raise CandidateError("candidate slot directory differs from the manifest")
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
    for key, expected in (("TYPE", "ext4"), ("UUID", values["root_uuid"])):
        actual = command(["blkid", "-p", "-s", key, "-o", "value", str(image)],
                         f"ext4 {key} probe")
        if actual != expected:
            raise CandidateError(f"data image {key} differs from the manifest")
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
    return {"format": values["format"], "slot": values["slot"],
            "release": values["release"], "luks_uuid": values["luks_uuid"],
            "store_uuid": values["store_uuid"], "root_uuid": values["root_uuid"],
            "manifest_sha256": args.manifest_sha256,
            "root_hash": values["root_hash"], "data_sha256": data_sha256,
            "data_bytes": values["data_bytes"],
            "hash_bytes": values["hash_bytes"], "verified": "complete-data-and-tree"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--slot-dir", type=Path, required=True)
    parser.add_argument("--slot", required=True)
    parser.add_argument("--release", required=True)
    for name in ("luks_uuid", "store_uuid", "root_uuid"):
        parser.add_argument("--" + name.replace("_", "-"), required=True)
    args = parser.parse_args()
    try:
        report = verify(args)
    except (CandidateError, OSError, ValueError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
