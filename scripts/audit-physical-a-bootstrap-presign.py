#!/usr/bin/env python3
"""Host pre-sign gate for an A bootstrap with exactly the reviewed physical B bytes.

This fixed trial profile accepts a sealed copy of the already audited B
image and tree under an A manifest. It does not certify the VM's A store,
authorize a changed A userspace, or replace an A postboot acceptance gate.
"""

import argparse
import hashlib
import json
import os
import stat
import sys
import types
from pathlib import Path


HERE = Path(__file__).resolve().parent
SOURCE_AUDITOR_SHA256 = "8bf5cc523f3ab458ec718f82a872157417fa4a8e44b5a1f0bc785d5ebb6884c2"
A_MANIFEST_SHA256 = "ba5145e7b5d3a23897a998aabdae3fd21ac6969dac6a3715029bcb9e010912b3"
DATA_SHA256 = "e28118aabd66bbc5a45e8e2d398bb35f3dba867e9a3cf0d158c3daf668621104"
TREE_SHA256 = "30c584daacf45e15fe17055cf35a78782e43032f63b5162de5c5f444860f623f"
ROOT_HASH = "e35b193c9e0ec37b100f2634da56b717a591057f159eff032628b116a4656e3c"
SALT = "f284dd7dea616b41212ab1038272e5ce0cee31dd7eedd2f2870feb1f597c9866"
DATA_BYTES = 34359738368
TREE_BYTES = 270553088
BLOCKS = 8388608
RELEASE = "7.3.0-gentoo-u20261027PAMD4HVZ-strict"


class BootstrapError(Exception):
    """The A candidate differs from the independently reviewed B bytes."""


def reviewed_source_auditor():
    path = HERE / "audit-physical-verity-host-presign.py"
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        before = os.fstat(fd)
        if (not stat.S_ISREG(before.st_mode) or before.st_uid != os.geteuid() or
                before.st_nlink != 1 or before.st_mode & 0o022 or
                before.st_size > 1024 * 1024):
            raise BootstrapError("unsafe reviewed B auditor source")
        source = os.read(fd, 1024 * 1024 + 1)
        after = os.fstat(fd)
        identity = lambda item: (item.st_dev, item.st_ino, item.st_size,
                                 item.st_mtime_ns, item.st_ctime_ns)
        if (len(source) != before.st_size or identity(before) != identity(after) or
                hashlib.sha256(source).hexdigest() != SOURCE_AUDITOR_SHA256):
            raise BootstrapError("reviewed B auditor source differs before import")
    finally:
        os.close(fd)
    module = types.ModuleType("reviewed_physical_b_presign")
    module.__file__ = str(path)
    exec(compile(source, str(path), "exec"), module.__dict__)
    return module


B = reviewed_source_auditor()
HOST = B.HOST
CANDIDATE = B.CANDIDATE


def validate_manifest(path: Path, pin: str) -> None:
    data, _ = CANDIDATE.read_manifest(path)
    if hashlib.sha256(data).hexdigest() != pin or pin != A_MANIFEST_SHA256:
        raise BootstrapError("A bootstrap manifest differs from independent pin")
    parsed = CANDIDATE.parse_manifest(data)
    expected = {
        "format": "physical-file-v1", "release": RELEASE, "slot": "A",
        "luks_uuid": "391b7412-33d0-4387-a894-960de0ccd888",
        "store_uuid": "8a1f76df-b194-4dc9-a884-f2bec8789d1c",
        "root_uuid": "dab50f26-7014-4a96-8ae2-310b0552af8e",
        "subvolume": "@physical-service-A", "data_file": "root.ext4",
        "data_bytes": DATA_BYTES, "hash_file": "root.hash",
        "hash_bytes": TREE_BYTES, "hash_sha256": TREE_SHA256,
        "data_blocks": BLOCKS, "salt": SALT, "root_hash": ROOT_HASH,
    }
    if parsed != expected:
        raise BootstrapError("A bootstrap manifest fields differ from reviewed bytes")


def tool_env(fsverity: Path, library: Path) -> dict[str, str]:
    for path, digest in ((fsverity, HOST.FSVERITY_SHA256),
                         (library, HOST.LIBFSVERITY_SHA256)):
        HOST.regular_file(path)
        if HOST.sha256(path) != digest:
            raise BootstrapError(f"unreviewed fs-verity tool: {path}")
    if not os.access(fsverity, os.X_OK):
        raise BootstrapError("fs-verity audit tool is not executable")
    environment = os.environ.copy()
    environment["LD_LIBRARY_PATH"] = str(library.parent)
    return environment


def sealed_bundle(bundle: Path) -> tuple[Path, Path]:
    info = bundle.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or
            stat.S_IMODE(info.st_mode) != 0o700):
        raise BootstrapError("A audit bundle must be a private owned 0700 subvolume")
    mount = json.loads(HOST.require_success(["findmnt", "-J", "-T", str(bundle),
                                             "-o", "SOURCE,FSTYPE"]))["filesystems"]
    if (len(mount) != 1 or mount[0]["fstype"] != "btrfs" or
            not mount[0]["source"].startswith("/dev/mapper/") or
            HOST.require_success(["lsblk", "-d", "-n", "-o", "TYPE", "--",
                                  mount[0]["source"]], timeout=30).strip() != "crypt"):
        raise BootstrapError("A audit bundle is not on encrypted Btrfs storage")
    if HOST.require_success(["btrfs", "property", "get", str(bundle), "ro"]).strip() != "ro=true":
        raise BootstrapError("A audit bundle is not a read-only Btrfs subvolume")
    if {entry.name for entry in bundle.iterdir()} != {"root.ext4", "root.hash"}:
        raise BootstrapError("A audit bundle must contain exactly the image and tree")
    data, tree = bundle / "root.ext4", bundle / "root.hash"
    HOST.regular_file(data, size=DATA_BYTES, mode=0o400)
    HOST.regular_file(tree, size=TREE_BYTES, mode=0o400)
    return data, tree


def complete_pass(data: Path, tree: Path) -> None:
    if HOST.sha256(tree) != TREE_SHA256:
        raise BootstrapError("A hash tree differs from reviewed B bytes")
    if HOST.sha256(data) != DATA_SHA256:
        raise BootstrapError("A root image differs from reviewed B bytes")
    HOST.require_success([
        "veritysetup", "--no-superblock", "--format=1", "--hash=sha256",
        "--data-block-size=4096", "--hash-block-size=4096",
        f"--data-blocks={BLOCKS}", f"--salt={SALT}", "verify",
        str(data), str(tree), ROOT_HASH], timeout=1200)


def audit(args: argparse.Namespace) -> dict:
    validate_manifest(args.manifest, args.manifest_sha256)
    environment = tool_env(args.fsverity, args.fsverity_library)
    bundle = args.bundle.resolve(strict=True)
    data, tree = sealed_bundle(bundle)
    before = HOST.measure_file(args.fsverity, tree, environment)
    complete_pass(data, tree)
    complete_pass(data, tree)
    if HOST.measure_file(args.fsverity, tree, environment) != before:
        raise BootstrapError("A tree fs-verity measurement changed during audit")
    sealed_bundle(bundle)
    return {"result": "physical-a-bootstrap-presign-gate", "slot": "A",
            "manifest_sha256": A_MANIFEST_SHA256, "data_sha256": DATA_SHA256,
            "tree_sha256": TREE_SHA256, "root_hash": ROOT_HASH,
            "tree_fsverity_measurement": before, "complete_passes": 2}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--fsverity", type=Path, required=True)
    parser.add_argument("--fsverity-library", type=Path, required=True)
    args = parser.parse_args()
    try:
        os.umask(0o077)
        print(json.dumps(audit(args), sort_keys=True))
    except (BootstrapError, HOST.AuditError, CANDIDATE.CandidateError,
            OSError, ValueError, KeyError, TypeError, UnicodeError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
