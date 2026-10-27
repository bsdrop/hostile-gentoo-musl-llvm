#!/usr/bin/env python3
"""Audit every logical change from sealed VM service B to physical service B.

This fixed, after-the-fact trial profile requires four read-only dm-verity
views: two preserve on-disk SELinux labels, two expose bytes as mnt_t. Both
complete 32 GiB image ranges are verified again before success. It does not
establish builder provenance or authorize a production A/B promotion.
"""

import argparse
import hashlib
import json
import os
import re
import resource
import stat
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path


STORE = Path("/run/gentooshit-physical-verity-store")
RELEASE = "7.3.0-gentoo-u20261027PAMD4HVZ-strict"
MODULE_ROOT = Path("usr/lib/modules") / RELEASE
OLD_UUID = "497928fe-b2c8-4dbf-92de-a698ecdc6e66"
NEW_UUID = "dab50f26-7014-4a96-8ae2-310b0552af8e"
ARCHIVE_SHA256 = "a60db2de34ffd44218d37f667716cf270146f611d2659c3b6430c2f4e6a72708"
CERT_SHA256 = "d3ff18aa3a7b7a8af7b1d0d5b27a96cb6ba4291f831a4f7a3797cd786d903eee"
DATA_BYTES = 34359738368
TREE_BYTES = 270553088
BLOCKS = 8388608
PROFILES = {
    "old": {"slot": "@verity-service-v2", "root_hash":
            "4621f49468f62ac5c38dcdb7fcafaabd4e0f8842df4b8743cd6a5dc6bb58a441",
            "salt": "4bdd7e5905e476b7eee84e0d80a85d6a433952d1ca00c8b0a03520b15ba6a9c0",
            "tree_sha256": "1779e3808ad6cbf0a87dff204a29c2512e0c4dd885413ac284493c433a96de2c",
            "uuid": OLD_UUID},
    "new": {"slot": "@physical-service-B", "root_hash":
            "e35b193c9e0ec37b100f2634da56b717a591057f159eff032628b116a4656e3c",
            "salt": "f284dd7dea616b41212ab1038272e5ce0cee31dd7eedd2f2870feb1f597c9866",
            "tree_sha256": "30c584daacf45e15fe17055cf35a78782e43032f63b5162de5c5f444860f623f",
            "uuid": NEW_UUID},
}
MAPPERS = {
    "old_labeled": ("old", "physical-audit-old", False),
    "new_labeled": ("new", "gentooshit-physical-verified-root", False),
    "old_content": ("old", "physical-audit-old-neutral", True),
    "new_content": ("new", "physical-audit-new-neutral", True),
}
CHANGED = {Path("etc/fstab"), Path("usr/lib/os-release")}
RELAXED = CHANGED | {Path("usr/lib/modules")}
MODULE_LABEL = b"system_u:object_r:modules_object_t\0"
DEPENDENCY_LABEL = b"system_u:object_r:modules_dep_t\0"
MAX_OUTPUT = 1024 * 1024


class AuditError(Exception):
    """The complete physical service delta differs from the reviewed trial."""


def run(argv: list[str], *, timeout: int = 1200) -> str:
    try:
        done = subprocess.run(argv, capture_output=True, text=True, check=False,
                              timeout=timeout)
    except subprocess.TimeoutExpired as error:
        raise AuditError(f"timed out: {argv[0]}") from error
    out, err = done.stdout, done.stderr
    if len(out) >= MAX_OUTPUT or len(err) >= MAX_OUTPUT:
        raise AuditError(f"excessive output from {argv[0]}")
    if done.returncode:
        raise AuditError(f"{argv[0]} failed ({done.returncode}): {(err or out)[:400].strip()}")
    if err:
        raise AuditError(f"unexpected diagnostic from {argv[0]}: {err[:400].strip()}")
    return out


def compare_command(argv: list[str], expected: set[str], status: int) -> None:
    def cap_output() -> None:
        resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_OUTPUT, MAX_OUTPUT))

    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        try:
            done = subprocess.run(argv, stdout=output, stderr=errors, check=False,
                                  timeout=1200, preexec_fn=cap_output)
        except subprocess.TimeoutExpired as error:
            raise AuditError(f"timed out: {argv[0]}") from error
        if output.tell() >= MAX_OUTPUT or errors.tell() >= MAX_OUTPUT:
            raise AuditError(f"excessive output from {argv[0]}")
        output.seek(0)
        errors.seek(0)
        lines = output.read().decode("utf-8").splitlines()
        diagnostic = errors.read().decode("utf-8")
    if (done.returncode != status or diagnostic or len(lines) != len(expected) or
            set(lines) != expected):
        raise AuditError(f"complete {argv[0]} result differs: status={done.returncode}, "
                         f"lines={len(lines)}, diagnostic={diagnostic[:250]!r}")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def one_mount(path: Path, source: str, neutral: bool) -> dict:
    if not path.is_absolute() or path.is_symlink() or not path.is_dir():
        raise AuditError(f"unsafe audit mountpoint: {path}")
    record = json.loads(run(["findmnt", "-J", "-R", "-M", str(path),
                             "-o", "TARGET,SOURCE,FSTYPE,OPTIONS"]))["filesystems"]
    if len(record) != 1 or "children" in record[0]:
        raise AuditError(f"audit view has a submount or duplicate mount: {path}")
    item = record[0]
    flags = set(item.get("options", "").split(","))
    expected_context = {"context=system_u:object_r:mnt_t"} if neutral else {"seclabel"}
    if (item.get("target") != str(path) or item.get("source") != source or
            item.get("fstype") != "ext4" or not
            {"ro", "norecovery", "nosuid", "nodev", "noexec"} | expected_context <= flags or
            any(flag.startswith("context=") for flag in flags - expected_context)):
        raise AuditError(f"audit view is not the reviewed read-only SELinux view: {path}")
    return item


def status(name: str, profile: dict) -> tuple[Path, Path]:
    output = run(["veritysetup", "status", name], timeout=30)
    fields: dict[str, str] = {}
    for line in output.splitlines():
        match = re.fullmatch(r"\s*([A-Za-z ]+):\s*(\S+)(?:\s+.*)?", line)
        if match:
            key = match[1].strip().lower()
            if key in fields:
                raise AuditError(f"duplicate dm-verity status field: {key}")
            fields[key] = match[2]
    expected = {"type": "VERITY", "status": "verified", "mode": "readonly",
                "hash type": "1", "hash name": "sha256", "data block": "4096",
                "hash block": "4096", "hash offset": "0", "size": str(DATA_BYTES // 512),
                "salt": profile["salt"], "root hash": profile["root_hash"],
                "data loop": str(STORE / profile["slot"] / "root.ext4"),
                "hash loop": str(STORE / profile["slot"] / "root.hash")}
    mismatches = {key: {"live": fields.get(key), "reviewed": value}
                  for key, value in expected.items() if fields.get(key) != value}
    if mismatches:
        raise AuditError(f"dm-verity mapper {name} differs: {mismatches}")
    data, tree = fields.get("data device", ""), fields.get("hash device", "")
    if (not re.fullmatch(r"/dev/loop[0-9]+", data) or
            not re.fullmatch(r"/dev/loop[0-9]+", tree) or data == tree):
        raise AuditError(f"dm-verity mapper {name} lacks distinct loops")
    for device, filename, size in ((data, "root.ext4", DATA_BYTES),
                                   (tree, "root.hash", TREE_BYTES)):
        if run(["blockdev", "--getro", device], timeout=30).strip() != "1" or run(
                ["blockdev", "--getsize64", device], timeout=30).strip() != str(size):
            raise AuditError(f"mapper {name} has writable or wrong-sized loop {device}")
        identity = os.stat(device).st_rdev
        backing = Path(f"/sys/dev/block/{os.major(identity)}:{os.minor(identity)}/loop/backing_file")
        if backing.read_text().strip() != str(STORE / profile["slot"] / filename):
            raise AuditError(f"mapper {name} has an unreviewed loop backing file")
    if run(["blockdev", "--getsize64", f"/dev/mapper/{name}"], timeout=30).strip() != str(
            DATA_BYTES):
        raise AuditError(f"mapper {name} does not cover the complete image")
    if run(["blkid", "-s", "UUID", "-o", "value", f"/dev/mapper/{name}"],
           timeout=30).strip() != profile["uuid"]:
        raise AuditError(f"mapper {name} has another ext4 UUID")
    return Path(data), Path(tree)


def check_views(args: argparse.Namespace) -> dict[str, tuple[Path, Path]]:
    devices = {}
    for label, (which, mapper, neutral) in MAPPERS.items():
        one_mount(getattr(args, label), f"/dev/mapper/{mapper}", neutral)
        devices[label] = status(mapper, PROFILES[which])
    if len({str(path) for pair in devices.values() for path in pair}) != 8:
        raise AuditError("four audit mappings must have eight distinct read-only loops")
    return devices


def exact_changed_files(old: Path, new: Path) -> None:
    old_fstab = (old / "etc/fstab").read_bytes()
    new_fstab = (new / "etc/fstab").read_bytes()
    before = b"/dev/mapper/gentooshit-verified-root"
    after = b"/dev/mapper/gentooshit-physical-verified-root"
    if old_fstab.count(before) != 1 or new_fstab != old_fstab.replace(before, after):
        raise AuditError("fstab differs from the one reviewed physical mapper change")
    old_release = (old / "usr/lib/os-release").read_bytes()
    new_release = (new / "usr/lib/os-release").read_bytes()
    if new_release != old_release + b'GENTOOSHIT_PHYSICAL_SERVICE_TRIAL="B-20261027"\n':
        raise AuditError("os-release differs from the one reviewed physical marker append")


def xattrs(path: Path) -> dict[str, bytes]:
    return {name: os.getxattr(path, name, follow_symlinks=False)
            for name in os.listxattr(path, follow_symlinks=False)}


def compare_metadata(old: Path, new: Path) -> int:
    pending = [Path(".")]
    left_links: dict[tuple[int, int], list[str]] = {}
    right_links: dict[tuple[int, int], list[str]] = {}
    count = 0
    while pending:
        relative = pending.pop()
        a, b = (old / relative).lstat(), (new / relative).lstat()
        stable_a = (a.st_mode, a.st_uid, a.st_gid, a.st_rdev)
        stable_b = (b.st_mode, b.st_uid, b.st_gid, b.st_rdev)
        if stable_a != stable_b or (relative != Path("usr/lib/modules") and
                                    a.st_nlink != b.st_nlink):
            raise AuditError(f"common inode identity differs: {relative}")
        if relative not in RELAXED and (a.st_size, a.st_mtime_ns, a.st_ctime_ns) != (
                b.st_size, b.st_mtime_ns, b.st_ctime_ns):
            raise AuditError(f"unreviewed size or inode time change: {relative}")
        if stat.S_ISLNK(a.st_mode) and os.readlink(old / relative) != os.readlink(new / relative):
            raise AuditError(f"symlink target differs: {relative}")
        if xattrs(old / relative) != xattrs(new / relative):
            raise AuditError(f"ACL, SELinux or other xattr differs: {relative}")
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
                raise AuditError(f"unreviewed directory entry change: {relative}")
            pending.extend(relative / name for name in sorted(left, reverse=True))
        count += 1
        if count > 2_000_000:
            raise AuditError("audit tree exceeds the reviewed entry limit")
    if {frozenset(paths) for paths in left_links.values()} != {
            frozenset(paths) for paths in right_links.values()}:
        raise AuditError("hardlink topology differs")
    return count


def archive_members(archive: Path) -> list[tarfile.TarInfo]:
    info = archive.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_nlink != 1 or
            info.st_mode & 0o022 or info.st_size != 29982720 or
            sha256(archive) != ARCHIVE_SHA256):
        raise AuditError("physical module tar differs from independent archive pin")
    with tarfile.open(archive, "r:") as tar:
        members = tar.getmembers()
    if len(members) != 47:
        raise AuditError("physical module archive member count differs")
    seen = set()
    for member in members:
        if (member.name != "." and (not member.name.startswith("./") or
                                   any(part in ("", ".", "..") for part in
                                       member.name[2:].rstrip("/").split("/")))):
            raise AuditError("unsafe module archive path")
        relative = member.name[2:].rstrip("/") if member.name != "." else ""
        if (relative in seen or not (member.isfile() or member.isdir()) or
                member.uid != 0 or member.gid != 0 or member.pax_headers):
            raise AuditError("duplicate, special or unowned module archive entry")
        seen.add(relative)
    return members


def compare_modules(archive: Path, root: Path, members: list[tarfile.TarInfo]) -> None:
    base = root / MODULE_ROOT
    expected = {member.name[2:].rstrip("/") if member.name != "." else ""
                for member in members}
    actual = set()
    pending = [("", base)]
    while pending:
        relative, path = pending.pop()
        actual.add(relative)
        if path.is_dir() and not path.is_symlink():
            with os.scandir(path) as stream:
                pending.extend(((f"{relative}/{entry.name}" if relative else entry.name),
                                Path(entry.path)) for entry in stream)
        if len(actual) > 1000:
            raise AuditError("physical module tree exceeds archive entry limit")
    if actual != expected:
        raise AuditError("installed physical module tree has extra or missing entries")
    with tarfile.open(archive, "r:") as tar:
        for member in members:
            relative = member.name[2:].rstrip("/") if member.name != "." else ""
            path = base / relative
            info = path.lstat()
            label = (DEPENDENCY_LABEL if relative.startswith("modules.") and "/" not in relative
                     else MODULE_LABEL)
            if ((stat.S_ISDIR(info.st_mode) != member.isdir()) or
                    (stat.S_ISREG(info.st_mode) != member.isfile()) or
                    (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)) !=
                    (0, 0, member.mode) or info.st_mtime_ns != int(member.mtime * 1e9) or
                    xattrs(path) != {"security.selinux": label}):
                raise AuditError(f"physical module metadata or label differs: {relative}")
            if member.isfile():
                if info.st_nlink != 1 or info.st_size != member.size:
                    raise AuditError(f"physical module size or link count differs: {relative}")
                source = tar.extractfile(member)
                if source is None:
                    raise AuditError(f"physical module archive content absent: {relative}")
                digest = hashlib.sha256()
                with source:
                    while block := source.read(1024 * 1024):
                        digest.update(block)
                if digest.hexdigest() != sha256(path):
                    raise AuditError(f"physical module byte content differs: {relative}")
    if sha256(base / "gentooshit-build.x509") != CERT_SHA256:
        raise AuditError("installed physical module build certificate differs")


def verify_complete(which: str) -> None:
    profile = PROFILES[which]
    slot = STORE / profile["slot"]
    run(["veritysetup", "--no-superblock", "--format=1", "--hash=sha256",
         "--data-block-size=4096", "--hash-block-size=4096",
         f"--data-blocks={BLOCKS}", f"--salt={profile['salt']}",
         "verify", str(slot / "root.ext4"), str(slot / "root.hash"),
         profile["root_hash"]], timeout=1200)


def audit(args: argparse.Namespace) -> dict:
    if os.geteuid() != 0 or run(["getenforce"], timeout=30).strip() != "Enforcing":
        raise AuditError("audit requires root under Enforcing SELinux")
    if not re.fullmatch(r"sysadm_u:sysadm_r:sysadm_t(?::.*)?",
                        run(["id", "-Z"], timeout=30).strip()):
        raise AuditError("audit is not running as confined sysadm_t")
    first = check_views(args)
    for which, profile in PROFILES.items():
        tree = STORE / profile["slot"] / "root.hash"
        if sha256(tree) != profile["tree_sha256"]:
            raise AuditError(f"{which} hash tree differs from signed manifest")
    members = archive_members(args.archive)
    exact_changed_files(args.old_content, args.new_content)
    expected_diff = {
        f"Files {args.old_content / path} and {args.new_content / path} differ"
        for path in CHANGED}
    expected_diff.add(f"Only in {args.new_content / 'usr/lib/modules'}: {RELEASE}")
    compare_command(["diff", "-qr", "--no-dereference", "--",
                     str(args.old_content), str(args.new_content)], expected_diff, 1)
    expected_rsync = {">f.st...... etc/fstab", ">f.st...... usr/lib/os-release",
                      ".d..t...... usr/lib/modules/"}
    for member in members:
        suffix = member.name[2:].rstrip("/") if member.name != "." else ""
        path = str(MODULE_ROOT / suffix) + ("/" if member.isdir() else "")
        expected_rsync.add(f"*deleting   {path}")
    compare_command(["rsync", "-aHAXn", "--delete", "--numeric-ids",
                     "--itemize-changes", "--", f"{args.old_labeled}/",
                     f"{args.new_labeled}/"], expected_rsync, 0)
    count = compare_metadata(args.old_labeled, args.new_labeled)
    compare_modules(args.archive, args.new_labeled, members)
    for which in PROFILES:
        verify_complete(which)
    if sha256(args.archive) != ARCHIVE_SHA256 or check_views(args) != first:
        raise AuditError("archive or read-only verified views changed during audit")
    return {"result": "reviewed-physical-service-delta", "common_entries": count,
            "module_entries": len(members), "changed_files": sorted(str(path) for path in CHANGED),
            "added_tree": str(MODULE_ROOT), "old_root_hash": PROFILES["old"]["root_hash"],
            "new_root_hash": PROFILES["new"]["root_hash"],
            "module_archive_sha256": ARCHIVE_SHA256, "complete_data": "both-32-GiB-ranges"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in MAPPERS:
        parser.add_argument(f"--{name.replace('_', '-')}", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = audit(args)
    except (AuditError, OSError, ValueError, KeyError, TypeError, tarfile.TarError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
