#!/usr/bin/env python3
"""Host pre-sign audit of the sealed 2026-10-28 force-off B generation.

This fixed trial accepts exactly the reviewed old/new roots and module tar.
It never signs or publishes a UKI. A later signer may require its success.
"""

import argparse
import hashlib
import json
import os
import stat
import sys
import tarfile
import tempfile
import types
from decimal import Decimal, InvalidOperation
from pathlib import Path


HERE = Path(__file__).resolve().parent
SOURCE_SHA256 = "99bc7c7d7c4df42a6cda0d11aff6fbc63e773d8cbfd273b33d00eca070331649"
MANIFEST_SHA256 = "586b20801493c61818184c535f21f03184feed33751051e0b0060d76d12ce240"
RELEASE = "7.3.0-gentoo-u20261028PAMD4HVZC-strict"
MODULE_ROOT = Path("usr/lib/modules") / RELEASE
MODULE_ARCHIVE_SHA256 = "fe58a32be0576ac5b16522f80a446f2069e4b7e35cfe428b407efffe19e0c307"
MODULE_ARCHIVE_BYTES = 30033920
MODULE_CERT_SHA256 = "ccdf67044a4c90e0b9e2f3aab35441dc5eb0c6e9fddc53c39f31ba7d3f96db25"
DATA_BYTES = 34359738368
TREE_BYTES = 270553088
DATA_BLOCKS = 8388608
PROFILES = {
    "old": {
        "data_sha256": "e28118aabd66bbc5a45e8e2d398bb35f3dba867e9a3cf0d158c3daf668621104",
        "tree_sha256": "30c584daacf45e15fe17055cf35a78782e43032f63b5162de5c5f444860f623f",
        "salt": "f284dd7dea616b41212ab1038272e5ce0cee31dd7eedd2f2870feb1f597c9866",
        "root_hash": "e35b193c9e0ec37b100f2634da56b717a591057f159eff032628b116a4656e3c",
    },
    "new": {
        "data_sha256": "78391e152575faf3bba9e43f542f27991e5fa5e4bd2dfa2f670af39133f1c0ee",
        "tree_sha256": "e66c84cee881d085f75ed674bff682e2a5352ec228a1223961d055df8c45f1bc",
        "salt": "8de12966e1d971edb02018352c728a6d6fcc22c7ce74bcc79f50a6fc59028396",
        "root_hash": "c34c00895e3bd0e0ed3434e3ecef14d726ace4c7b7a975b0bda853cdca62318a",
    },
}
FSVERITY_MEASUREMENTS = {
    "old.hash": "49665d587b5829f7c0200e9853e1def8ff91cc5c41932d7d285288e250f3c98a",
    "new.hash": "7e7d413687b5182d9a7729702a1620dafc984aba2f7f18e142017cf36abbce32",
    "modules.tar": "db7c46b757ae8db9b4068a764abef6f87ced998842287e21e17f7fd63ef885ae",
}
PAX_KEYS = {"mtime", "atime", "ctime", "RHT.security.selinux",
            "SCHILY.xattr.security.selinux"}
DEP_INDEX_NAMES = {"modules.dep", "modules.dep.bin", "modules.alias",
                   "modules.alias.bin", "modules.symbols", "modules.symbols.bin",
                   "modules.builtin.bin", "modules.builtin.alias.bin",
                   "modules.devname", "modules.softdep", "modules.weakdep"}


class ForceoffAuditError(Exception):
    """The sealed bundle or complete B delta differs from reviewed pins."""


def reviewed_source():
    path = HERE / "audit-physical-verity-host-presign.py"
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        before = os.fstat(fd)
        source = os.read(fd, 1024 * 1024 + 1)
        after = os.fstat(fd)
    finally:
        os.close(fd)
    identity = lambda item: (item.st_dev, item.st_ino, item.st_size,
                             item.st_mtime_ns, item.st_ctime_ns)
    if (not stat.S_ISREG(before.st_mode) or before.st_uid != os.geteuid() or
            before.st_nlink != 1 or before.st_mode & 0o022 or
            not 0 < before.st_size <= 1024 * 1024 or
            len(source) != before.st_size or identity(before) != identity(after) or
            hashlib.sha256(source).hexdigest() != SOURCE_SHA256):
        raise ForceoffAuditError("reviewed host auditor source differs before import")
    module = types.ModuleType("reviewed_physical_host_audit")
    module.__file__ = str(path)
    exec(compile(source, str(path), "exec"), module.__dict__)
    return module


BASE = reviewed_source()
HOST = BASE.HOST
CANDIDATE = BASE.CANDIDATE


def validate_manifest(path: Path, pin: str) -> None:
    data, _ = CANDIDATE.read_manifest(path)
    if pin != MANIFEST_SHA256 or hashlib.sha256(data).hexdigest() != pin:
        raise ForceoffAuditError("force-off B manifest differs from independent pin")
    values = CANDIDATE.parse_manifest(data)
    expected = {
        "format": "physical-file-v1", "release": RELEASE, "slot": "B",
        "luks_uuid": "2ac1c163-1179-4d20-ab6c-59f697217193",
        "store_uuid": "89abecec-f409-415b-987e-005877a0ec41",
        "root_uuid": "dab50f26-7014-4a96-8ae2-310b0552af8e",
        "subvolume": "@physical-service-B", "data_file": "root.ext4",
        "data_bytes": DATA_BYTES, "hash_file": "root.hash", "hash_bytes": TREE_BYTES,
        "hash_sha256": PROFILES["new"]["tree_sha256"],
        "data_blocks": DATA_BLOCKS, "salt": PROFILES["new"]["salt"],
        "root_hash": PROFILES["new"]["root_hash"],
    }
    if values != expected:
        raise ForceoffAuditError("manifest does not identify the reviewed force-off B")


def sealed_bundle(bundle: Path) -> dict[str, Path]:
    info = bundle.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or
            stat.S_IMODE(info.st_mode) != 0o700):
        raise ForceoffAuditError("audit bundle must be an owned private 0700 subvolume")
    mount = json.loads(HOST.require_success(
        ["findmnt", "-J", "-T", str(bundle), "-o", "SOURCE,FSTYPE"]))["filesystems"]
    if (len(mount) != 1 or mount[0]["fstype"] != "btrfs" or
            not mount[0]["source"].startswith("/dev/mapper/")):
        raise ForceoffAuditError("audit bundle is not on encrypted Btrfs storage")
    if HOST.require_success(["lsblk", "-d", "-n", "-o", "TYPE", "--",
                             mount[0]["source"]], timeout=30).strip() != "crypt":
        raise ForceoffAuditError("audit bundle source is not a dm-crypt mapper")
    if HOST.require_success(["btrfs", "property", "get", "-ts", str(bundle), "ro"]).strip() != "ro=true":
        raise ForceoffAuditError("audit bundle is not a read-only Btrfs subvolume")
    expected = {"old.ext4", "old.hash", "new.ext4", "new.hash", "modules.tar"}
    if {entry.name for entry in bundle.iterdir()} != expected:
        raise ForceoffAuditError("audit bundle contains missing or unexpected files")
    files = {name: bundle / name for name in expected}
    for name, path in files.items():
        size = DATA_BYTES if name.endswith(".ext4") else (
            TREE_BYTES if name.endswith(".hash") else MODULE_ARCHIVE_BYTES)
        HOST.regular_file(path, size=size, mode=0o400)
    return files


def verify_data(files: dict[str, Path]) -> None:
    require_digest(files["modules.tar"], MODULE_ARCHIVE_SHA256, "module archive")
    for which, profile in PROFILES.items():
        require_digest(files[f"{which}.hash"], profile["tree_sha256"],
                       f"{which} hash tree")
        require_digest(files[f"{which}.ext4"], profile["data_sha256"],
                       f"{which} complete data")
        HOST.require_success([
            "veritysetup", "--no-superblock", "--format=1", "--hash=sha256",
            "--data-block-size=4096", "--hash-block-size=4096",
            f"--data-blocks={DATA_BLOCKS}", f"--salt={profile['salt']}",
            "verify", str(files[f"{which}.ext4"]),
            str(files[f"{which}.hash"]), profile["root_hash"]], timeout=3600)


def require_digest(path: Path, expected: str, label: str) -> None:
    try:
        actual = HOST.sha256(path)
    except OSError as error:
        raise ForceoffAuditError(f"{label} is unreadable: {error}") from error
    if actual != expected:
        raise ForceoffAuditError(f"{label} differs from independent pin")


def checked_members(archive: Path) -> list[tarfile.TarInfo]:
    with tarfile.open(archive, "r:") as stream:
        members = stream.getmembers()
    if len(members) != 47:
        raise ForceoffAuditError("module archive must have exactly 47 entries")
    prefix = str(MODULE_ROOT)
    seen: set[str] = set()
    for member in members:
        name = member.name
        parts = name.split("/")
        if (name != prefix and not name.startswith(prefix + "/")) or any(
                part in ("", ".", "..") for part in parts):
            raise ForceoffAuditError("module archive has an unsafe path")
        if (name in seen or not (member.isfile() or member.isdir()) or
                member.uid != 0 or member.gid != 0):
            raise ForceoffAuditError("module archive has duplicate, special or unowned entry")
        seen.add(name)
        pax = member.pax_headers
        if not PAX_KEYS <= pax.keys() or pax.keys() - PAX_KEYS not in (set(), {"path"}):
            raise ForceoffAuditError("module archive has unreviewed PAX metadata")
        if "path" in pax and pax["path"] != name:
            raise ForceoffAuditError("module archive PAX path differs")
        relative = Path(name).relative_to(MODULE_ROOT)
        label = ("modules_dep_t" if relative.parent == Path(".") and
                 relative.name in DEP_INDEX_NAMES else "modules_object_t")
        expected = f"system_u:object_r:{label}"
        if (pax["RHT.security.selinux"] != expected or
                pax["SCHILY.xattr.security.selinux"] != expected + "\0"):
            raise ForceoffAuditError("module archive SELinux label differs")
        try:
            for key in ("mtime", "atime", "ctime"):
                value = Decimal(pax[key])
                if not value.is_finite() or value < 0:
                    raise ForceoffAuditError("module archive time is invalid")
        except InvalidOperation as error:
            raise ForceoffAuditError("module archive time is malformed") from error
    if (sum(member.name.endswith(".ko") for member in members) != 13 or
            sum(member.name.endswith(".x509") for member in members) != 1):
        raise ForceoffAuditError("module archive inventory differs")
    return members


def xattrs(path: Path) -> dict[str, bytes]:
    return {name: os.getxattr(path, name, follow_symlinks=False)
            for name in os.listxattr(path, follow_symlinks=False)}


def compare_metadata(old: Path, new: Path) -> int:
    pending = [Path(".")]
    left_links: dict[tuple[int, int], list[str]] = {}
    right_links: dict[tuple[int, int], list[str]] = {}
    relaxed = {Path("usr/lib"), Path("usr/lib/modules"), Path("usr/lib/os-release")}
    count = 0
    while pending:
        relative = pending.pop()
        a, b = (old / relative).lstat(), (new / relative).lstat()
        if ((a.st_mode, a.st_uid, a.st_gid, a.st_rdev) !=
                (b.st_mode, b.st_uid, b.st_gid, b.st_rdev) or
                (relative != Path("usr/lib/modules") and a.st_nlink != b.st_nlink)):
            raise ForceoffAuditError(f"common inode identity differs: {relative}")
        if relative not in relaxed and (a.st_size, a.st_mtime_ns, a.st_ctime_ns) != (
                b.st_size, b.st_mtime_ns, b.st_ctime_ns):
            raise ForceoffAuditError(f"unreviewed size or inode time change: {relative}")
        if stat.S_ISLNK(a.st_mode) and os.readlink(old / relative) != os.readlink(new / relative):
            raise ForceoffAuditError(f"symlink target differs: {relative}")
        if xattrs(old / relative) != xattrs(new / relative):
            raise ForceoffAuditError(f"ACL, SELinux or other xattr differs: {relative}")
        if stat.S_ISREG(a.st_mode) and a.st_nlink > 1:
            left_links.setdefault((a.st_dev, a.st_ino), []).append(str(relative))
            right_links.setdefault((b.st_dev, b.st_ino), []).append(str(relative))
        if stat.S_ISDIR(a.st_mode):
            with os.scandir(old / relative) as stream:
                left = {entry.name for entry in stream}
            with os.scandir(new / relative) as stream:
                right = {entry.name for entry in stream}
            added = {RELEASE} if relative == Path("usr/lib/modules") else set()
            if right != left | added:
                raise ForceoffAuditError(f"unreviewed directory entry change: {relative}")
            pending.extend(relative / name for name in sorted(left, reverse=True))
        count += 1
        if count > 2_000_000:
            raise ForceoffAuditError("audit tree exceeds reviewed entry limit")
    if {frozenset(paths) for paths in left_links.values()} != {
            frozenset(paths) for paths in right_links.values()}:
        raise ForceoffAuditError("hardlink topology differs")
    return count


def compare_modules(archive: Path, root: Path,
                    members: list[tarfile.TarInfo]) -> None:
    base = root / MODULE_ROOT
    expected = {member.name for member in members}
    actual: set[str] = set()
    pending = [base]
    while pending:
        path = pending.pop()
        actual.add(path.relative_to(root).as_posix())
        if path.is_dir() and not path.is_symlink():
            with os.scandir(path) as stream:
                pending.extend(Path(entry.path) for entry in stream)
        if len(actual) > 1000:
            raise ForceoffAuditError("module tree exceeds reviewed entry limit")
    if actual != expected:
        raise ForceoffAuditError("installed module tree differs from archive inventory")
    with tarfile.open(archive, "r:") as stream:
        for member in members:
            path = root / member.name
            info = path.lstat()
            if (stat.S_ISDIR(info.st_mode) != member.isdir() or
                    stat.S_ISREG(info.st_mode) != member.isfile() or
                    (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)) !=
                    (0, 0, member.mode)):
                raise ForceoffAuditError(f"module mode or owner differs: {member.name}")
            mtime_ns = Decimal(member.pax_headers["mtime"]) * 1_000_000_000
            if mtime_ns != int(mtime_ns) or info.st_mtime_ns != int(mtime_ns):
                raise ForceoffAuditError(f"module mtime differs: {member.name}")
            label = member.pax_headers["SCHILY.xattr.security.selinux"].encode()
            if xattrs(path) != {"security.selinux": label}:
                raise ForceoffAuditError(f"module xattr differs: {member.name}")
            if member.isfile():
                if info.st_nlink != 1 or info.st_size != member.size:
                    raise ForceoffAuditError(f"module size or link count differs: {member.name}")
                source = stream.extractfile(member)
                if source is None:
                    raise ForceoffAuditError(f"module payload missing: {member.name}")
                digest = hashlib.sha256()
                with source:
                    while block := source.read(1024 * 1024):
                        digest.update(block)
                if digest.hexdigest() != HOST.sha256(path):
                    raise ForceoffAuditError(f"module content differs: {member.name}")
    if HOST.sha256(base / "gentooshit-build.x509") != MODULE_CERT_SHA256:
        raise ForceoffAuditError("module build certificate differs")


def compare_views(old: Path, new: Path, archive: Path) -> int:
    if (old / "etc/fstab").read_bytes() != (new / "etc/fstab").read_bytes():
        raise ForceoffAuditError("fstab changed between the two physical B roots")
    old_release = (old / "usr/lib/os-release").read_bytes()
    replacements = ((b'B-trial-20261027', b'B-trial-20261028'),
                    (b'B-20261027', b'B-20261028'))
    expected_release = old_release
    for before, after in replacements:
        if expected_release.count(before) != 1:
            raise ForceoffAuditError("old physical B release markers differ")
        expected_release = expected_release.replace(before, after)
    if (new / "usr/lib/os-release").read_bytes() != expected_release:
        raise ForceoffAuditError("new physical B release markers differ")
    members = checked_members(archive)
    expected_diff = {
        f"Files {old / 'usr/lib/os-release'} and {new / 'usr/lib/os-release'} differ",
        f"Only in {new / 'usr/lib/modules'}: {RELEASE}",
    }
    BASE.compare_output(["diff", "-qr", "--no-dereference", "--", str(old), str(new)],
                        expected_diff, 1)
    expected_rsync = {".d..t...... usr/lib/", ">f..t...... usr/lib/os-release",
                      ".d..t...... usr/lib/modules/"}
    expected_rsync.update("*deleting   " + member.name +
                          ("/" if member.isdir() else "") for member in members)
    BASE.compare_output(["rsync", "-aHAXn", "--delete", "--numeric-ids",
                         "--itemize-changes", "--", f"{old}/", f"{new}/"],
                        expected_rsync, 0)
    count = compare_metadata(old, new)
    compare_modules(archive, new, members)
    return count


def inspect_roots(files: dict[str, Path], fuse2fs: Path,
                  env: dict[str, str]) -> int:
    view = Path(tempfile.mkdtemp(prefix=".forceoff-presign-view-",
                                 dir=files["old.ext4"].parent.parent))
    mount_root = Path(tempfile.mkdtemp(prefix="forceoff-presign-mount-"))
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
            HOST.regular_file(destination, size=DATA_BYTES, mode=0o400)
        for point, image in ((old, clones[0]), (new, clones[1])):
            result = HOST.run([str(fuse2fs), str(image), str(point),
                               "-o", "ro,norecovery,nosuid,nodev,noexec,fakeroot"],
                              env=env, timeout=30)
            if HOST.run(["findmnt", "-M", str(point)], timeout=30).returncode == 0:
                mounted.append(point)
            if result.returncode:
                raise ForceoffAuditError(f"fuse2fs mount failed: {result.stderr[:400]}")
            HOST.mounted_fuse(point, image)
        count = compare_views(old, new, files["modules.tar"])
        for which, profile in PROFILES.items():
            HOST.require_success([
                "veritysetup", "--no-superblock", "--format=1", "--hash=sha256",
                "--data-block-size=4096", "--hash-block-size=4096",
                f"--data-blocks={DATA_BLOCKS}", f"--salt={profile['salt']}",
                "verify", str(view / f"{which}.ext4"),
                str(files[f"{which}.hash"]), profile["root_hash"]], timeout=3600)
        return count
    finally:
        failures = []
        for point in reversed(mounted):
            if HOST.run(["fusermount3", "-u", str(point)], timeout=30).returncode:
                failures.append(str(point))
        if failures:
            raise ForceoffAuditError(f"FUSE audit mounts need manual cleanup: {failures}")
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
    measurements = {name: HOST.measure_file(args.fsverity, files[name], environment)
                    for name in FSVERITY_MEASUREMENTS}
    if measurements != FSVERITY_MEASUREMENTS:
        raise ForceoffAuditError("fs-verity measurements differ from independent pins")
    verify_data(files)
    count = inspect_roots(files, args.fuse2fs, environment)
    if ({name: HOST.measure_file(args.fsverity, files[name], environment)
         for name in FSVERITY_MEASUREMENTS} != measurements):
        raise ForceoffAuditError("fs-verity file or module archive changed during audit")
    require_digest(files["modules.tar"], MODULE_ARCHIVE_SHA256, "module archive")
    sealed_bundle(bundle)
    return {"result": "host-forceoff-b-presign-gate", "common_entries": count,
            "module_entries": 47, "changed_files": ["usr/lib/os-release"],
            "added_tree": str(MODULE_ROOT), "old_root_hash": PROFILES["old"]["root_hash"],
            "new_root_hash": PROFILES["new"]["root_hash"],
            "new_data_sha256": PROFILES["new"]["data_sha256"],
            "module_archive_sha256": MODULE_ARCHIVE_SHA256,
            "fsverity_measurements": measurements,
            "full_data": "both-32-GiB-before-and-after"}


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
    except (ForceoffAuditError, BASE.PresignError, HOST.AuditError,
            CANDIDATE.CandidateError, OSError, ValueError, KeyError,
            TypeError, UnicodeError, tarfile.TarError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
