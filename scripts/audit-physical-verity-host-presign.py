#!/usr/bin/env python3
"""Signer-host pre-sign gate for the fixed physical service B trial.

Read one sealed encrypted-Btrfs export, verify both complete dm-verity data
ranges, inspect every logical file and SELinux xattr through pinned fuse2fs,
then verify the reflink views again. This checks candidate bytes before a new
signature; it does not prove source/build provenance or a physical rollout.
"""

import argparse
import hashlib
import json
import os
import re
import stat
import sys
import tarfile
import tempfile
import types
from pathlib import Path


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DEPENDENCY_SHA256 = {
    "audit-verified-root-host-b-trial.py": "3ce257048d419f0c44d985f042bc099af9a5c088427f7e66f8192beffcda6ef9",
    "audit-physical-verity-service.py": "a815953715c2f7248166d4a5a4846e5ec7792c5d5db46dfe8d9904c39634e7df",
    "verify-physical-verity-candidate.py": "0d56dc1dc7e4d1b64e9120b30421cab24fc1913e152c1cc5bfee1735d192115f",
    "mount_isolation.py": "92aa8dd0e4060d1fc6b8559dfc8d0e8d485296b0065954673e6e3ed9fd26e613",
}
OLD_MANIFEST_SHA256 = "2d10dc1d45068866a82acb8eaadcedf0e406ff2d70176d84f1d4ffa158524d78"
NEW_MANIFEST_SHA256 = "d4073344b6484f97e96b9c14cf2d88d03e42aa986d0f8eeba7fa8e0489af7df3"
NEW_DATA_SHA256 = "e28118aabd66bbc5a45e8e2d398bb35f3dba867e9a3cf0d158c3daf668621104"
class PresignError(Exception):
    """The sealed physical candidate is not the reviewed complete delta."""


def load(name: str, filename: str):
    path = HERE / filename
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        before = os.fstat(fd)
        if (not stat.S_ISREG(before.st_mode) or before.st_uid != os.geteuid() or
                before.st_nlink != 1 or before.st_mode & 0o022 or
                before.st_size > 1024 * 1024):
            raise PresignError(f"unsafe auditor dependency: {filename}")
        source = os.read(fd, 1024 * 1024 + 1)
        after = os.fstat(fd)
        identity = lambda item: (item.st_dev, item.st_ino, item.st_size,
                                 item.st_mtime_ns, item.st_ctime_ns)
        if (len(source) != before.st_size or identity(before) != identity(after) or
                hashlib.sha256(source).hexdigest() != DEPENDENCY_SHA256[filename]):
            raise PresignError(f"auditor dependency differs before import: {filename}")
    finally:
        os.close(fd)
    # Compile exactly the hashed bytes. SourceFileLoader could instead accept
    # a stale or poisoned timestamp-based .pyc after the source hash check.
    module = types.ModuleType(name)
    module.__file__ = str(path)
    exec(compile(source, str(path), "exec"), module.__dict__)
    return module


HOST = load("vm_host_audit", "audit-verified-root-host-b-trial.py")
DELTA = load("physical_delta_audit", "audit-physical-verity-service.py")
# The candidate parser imports this module at load time, so pin it first.
sys.modules["mount_isolation"] = load("mount_isolation", "mount_isolation.py")
CANDIDATE = load("physical_candidate", "verify-physical-verity-candidate.py")


def validate_manifest(path: Path, expected_pin: str) -> None:
    data, _ = CANDIDATE.read_manifest(path)
    if (hashlib.sha256(data).hexdigest() != expected_pin or
            expected_pin != NEW_MANIFEST_SHA256):
        raise PresignError("physical candidate manifest differs from independent pin")
    parsed = CANDIDATE.parse_manifest(data)
    profile = DELTA.PROFILES["new"]
    if (parsed["slot"] != "B" or parsed["subvolume"] != profile["slot"] or
            parsed["root_hash"] != profile["root_hash"] or
            parsed["salt"] != profile["salt"] or
            parsed["root_uuid"] != profile["uuid"] or
            parsed["data_bytes"] != DELTA.DATA_BYTES or
            parsed["hash_bytes"] != DELTA.TREE_BYTES or
            parsed["hash_sha256"] != profile["tree_sha256"] or
            parsed["release"] != DELTA.RELEASE):
        raise PresignError("physical manifest does not identify the reviewed B candidate")
    old_manifest = ROOT / "config/verified-root/service-v2.manifest"
    if HOST.sha256(old_manifest) != OLD_MANIFEST_SHA256:
        raise PresignError("old VM service B manifest differs from the reviewed source")


def sealed_bundle(bundle: Path) -> dict[str, Path]:
    info = bundle.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or
            stat.S_IMODE(info.st_mode) != 0o700):
        raise PresignError("audit bundle must be an owned private 0700 subvolume")
    mount = json.loads(HOST.require_success(["findmnt", "-J", "-T", str(bundle),
                                             "-o", "SOURCE,FSTYPE"]))["filesystems"]
    if (len(mount) != 1 or mount[0]["fstype"] != "btrfs" or
            not mount[0]["source"].startswith("/dev/mapper/")):
        raise PresignError("audit bundle is not on encrypted Btrfs storage")
    if HOST.require_success(["lsblk", "-d", "-n", "-o", "TYPE", "--",
                             mount[0]["source"]], timeout=30).strip() != "crypt":
        raise PresignError("audit bundle source is not a dm-crypt mapper")
    if HOST.require_success(["btrfs", "property", "get", str(bundle), "ro"]).strip() != "ro=true":
        raise PresignError("audit bundle must be a read-only Btrfs subvolume")
    expected = {"old.ext4", "old.hash", "new.ext4", "new.hash", "modules.tar"}
    if {entry.name for entry in bundle.iterdir()} != expected:
        raise PresignError("audit bundle contains missing or unexpected files")
    files = {name: bundle / name for name in expected}
    for name, path in files.items():
        size = (DELTA.DATA_BYTES if name.endswith(".ext4") else
                DELTA.TREE_BYTES if name.endswith(".hash") else 29982720)
        HOST.regular_file(path, size=size, mode=0o400)
    return files


def verify_bytes(files: dict[str, Path], fsverity: Path, env: dict[str, str]) -> dict[str, str]:
    for which in ("old", "new"):
        profile = DELTA.PROFILES[which]
        tree = files[f"{which}.hash"]
        if HOST.sha256(tree) != profile["tree_sha256"]:
            raise PresignError(f"{which} hash tree differs from independent pin")
    if HOST.sha256(files["modules.tar"]) != DELTA.ARCHIVE_SHA256:
        raise PresignError("module archive differs from independently reviewed tar")
    if HOST.sha256(files["new.ext4"]) != NEW_DATA_SHA256:
        raise PresignError("complete physical candidate data SHA-256 differs")
    measured = {name: HOST.measure_file(fsverity, files[name], env)
                for name in ("old.hash", "new.hash", "modules.tar")}
    for which in ("old", "new"):
        profile = DELTA.PROFILES[which]
        HOST.require_success([
            "veritysetup", "--no-superblock", "--format=1", "--hash=sha256",
            "--data-block-size=4096", "--hash-block-size=4096",
            f"--data-blocks={DELTA.BLOCKS}", f"--salt={profile['salt']}",
            "verify", str(files[f"{which}.ext4"]), str(files[f"{which}.hash"]),
            profile["root_hash"]], timeout=1200)
    return measured


def checked_members(archive: Path) -> list[tarfile.TarInfo]:
    with tarfile.open(archive, "r:") as stream:
        members = stream.getmembers()
    if len(members) != 47:
        raise PresignError("module archive member count differs")
    seen = set()
    for member in members:
        if (member.name != "." and (not member.name.startswith("./") or
                                   any(part in ("", ".", "..") for part in
                                       member.name[2:].rstrip("/").split("/")))):
            raise PresignError("unsafe module archive path")
        relative = member.name[2:].rstrip("/") if member.name != "." else ""
        if (relative in seen or not (member.isfile() or member.isdir()) or
                member.uid != 0 or member.gid != 0 or member.pax_headers):
            raise PresignError("duplicate, special or unowned module archive entry")
        seen.add(relative)
    return members


def compare_output(argv: list[str], expected: set[str], status: int) -> None:
    # fuse2fs on the low-CPU signer host is far slower than the direct guest
    # dm-verity mounts. Keep the one-megabyte output cap, but permit a full
    # 2-hour read of both 32 GiB logical file trees.
    result = HOST.run(argv, timeout=7200)
    lines = result.stdout.splitlines()
    if (result.returncode != status or result.stderr or len(lines) != len(expected) or
            set(lines) != expected):
        raise PresignError(f"complete {argv[0]} result differs: status={result.returncode}, "
                           f"lines={len(lines)}, diagnostic={result.stderr[:250]!r}")


def compare_views(old: Path, new: Path, archive: Path) -> int:
    members = checked_members(archive)
    DELTA.exact_changed_files(old, new)
    expected_diff = {
        f"Files {old / path} and {new / path} differ" for path in DELTA.CHANGED}
    expected_diff.add(f"Only in {new / 'usr/lib/modules'}: {DELTA.RELEASE}")
    compare_output(["diff", "-qr", "--no-dereference", "--", str(old), str(new)],
                   expected_diff, 1)
    expected_rsync = {">f.st...... etc/fstab", ">f.st...... usr/lib/os-release",
                      ".d..t...... usr/lib/modules/"}
    for member in members:
        suffix = member.name[2:].rstrip("/") if member.name != "." else ""
        path = str(DELTA.MODULE_ROOT / suffix) + ("/" if member.isdir() else "")
        expected_rsync.add(f"*deleting   {path}")
    compare_output(["rsync", "-aHAXn", "--delete", "--numeric-ids",
                    "--itemize-changes", "--", f"{old}/", f"{new}/"],
                   expected_rsync, 0)
    entries = DELTA.compare_metadata(old, new)
    DELTA.compare_modules(archive, new, members)
    return entries


def inspect_roots(files: dict[str, Path], fuse2fs: Path, env: dict[str, str]) -> int:
    view = Path(tempfile.mkdtemp(prefix=".physical-presign-view-",
                                 dir=files["old.ext4"].parent.parent))
    mount_root = Path(tempfile.mkdtemp(prefix="physical-presign-mount-"))
    old, new = mount_root / "old", mount_root / "new"
    old.mkdir(mode=0o700)
    new.mkdir(mode=0o700)
    mounted: list[Path] = []
    clones: list[Path] = []
    try:
        for which in ("old", "new"):
            destination = view / f"{which}.ext4"
            clones.append(destination)
            HOST.require_success(["cp", "--reflink=always", "--",
                                  str(files[f"{which}.ext4"]), str(destination)],
                                 timeout=300, limit_file_size=False)
            HOST.regular_file(destination, size=DELTA.DATA_BYTES, mode=0o400)
        for point, image in ((old, clones[0]), (new, clones[1])):
            result = HOST.run([str(fuse2fs), str(image), str(point),
                               "-o", "ro,norecovery,nosuid,nodev,noexec,fakeroot"],
                              env=env, timeout=30)
            if HOST.run(["findmnt", "-M", str(point)], timeout=30).returncode == 0:
                mounted.append(point)
            if result.returncode:
                raise PresignError(f"fuse2fs mount failed: {result.stderr[:400]}")
            HOST.mounted_fuse(point, image)
        count = compare_views(old, new, files["modules.tar"])
        for which in ("old", "new"):
            profile = DELTA.PROFILES[which]
            HOST.require_success([
                "veritysetup", "--no-superblock", "--format=1", "--hash=sha256",
                "--data-block-size=4096", "--hash-block-size=4096",
                f"--data-blocks={DELTA.BLOCKS}", f"--salt={profile['salt']}",
                "verify", str(view / f"{which}.ext4"),
                str(files[f"{which}.hash"]), profile["root_hash"]], timeout=1200)
        return count
    finally:
        failures = []
        for point in reversed(mounted):
            if HOST.run(["fusermount3", "-u", str(point)], timeout=30).returncode:
                failures.append(str(point))
        if failures:
            raise PresignError(f"FUSE audit mounts need manual cleanup: {failures}")
        new.rmdir()
        old.rmdir()
        mount_root.rmdir()
        for path in clones:
            path.unlink(missing_ok=True)
        view.rmdir()


def audit(args: argparse.Namespace) -> dict:
    validate_manifest(args.manifest, args.manifest_sha256)
    environment = HOST.tools_env(args.fuse2fs, args.fsverity, args.fsverity_library)
    bundle = args.bundle.resolve(strict=True)
    files = sealed_bundle(bundle)
    first = verify_bytes(files, args.fsverity, environment)
    count = inspect_roots(files, args.fuse2fs, environment)
    if first != {name: HOST.measure_file(args.fsverity, files[name], environment)
                 for name in first}:
        raise PresignError("fs-verity measurements changed during inspection")
    sealed_bundle(bundle)
    return {"result": "host-physical-service-presign-gate", "common_entries": count,
            "module_entries": 47, "changed_files": ["etc/fstab", "usr/lib/os-release"],
            "added_tree": str(DELTA.MODULE_ROOT), "old_root_hash":
            DELTA.PROFILES["old"]["root_hash"], "new_root_hash":
            DELTA.PROFILES["new"]["root_hash"], "new_data_sha256": NEW_DATA_SHA256,
            "module_archive_sha256": DELTA.ARCHIVE_SHA256,
            "fsverity_measurements": first, "full_data": "both-32-GiB-before-and-after"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--fuse2fs", type=Path, required=True)
    parser.add_argument("--fsverity", type=Path, required=True)
    parser.add_argument("--fsverity-library", type=Path, required=True)
    args = parser.parse_args()
    try:
        os.umask(0o077)
        print(json.dumps(audit(args), sort_keys=True))
    except (PresignError, HOST.AuditError, DELTA.AuditError,
            CANDIDATE.CandidateError, OSError, ValueError, KeyError, TypeError,
            UnicodeError, tarfile.TarError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
