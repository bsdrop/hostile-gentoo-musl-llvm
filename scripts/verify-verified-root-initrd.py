#!/usr/bin/env python3
"""Require an approved, inspectable VM dm-verity initrd before signing or use.

The complete compressed archive is pinned. Selected boot-critical members are
also inspected as newc CPIO entries so a changed pin alone cannot bless a
missing hook, a symlink, unsafe ownership, or a different reviewed script.
"""

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
APPROVALS = ROOT / "config/verified-root/approved-initrds.json"
MAX_COMPRESSED = 64 * 1024 * 1024
MAX_UNCOMPRESSED = 128 * 1024 * 1024
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z")
HEX = re.compile(r"[0-9a-f]{64}\Z")
SERVICE_REPO_FILES = {
    "usr/bin/open-verified-gentoo-root-trial.sh": "scripts/open-verified-gentoo-root-trial.sh",
    "usr/bin/prepare-verified-gentoo-resolver-trial.sh":
        "scripts/prepare-verified-gentoo-resolver-trial.sh",
    "usr/bin/mount-verified-gentoo-state-trial.sh":
        "scripts/mount-verified-gentoo-state-trial.sh",
    "var/lib/dracut/hooks/pre-mount/10-gentooshit-verified-gentoo-root.sh":
        "scripts/verified-gentoo-root-trial-pre-mount.sh",
    "var/lib/dracut/hooks/pre-pivot/40-gentooshit-verified-resolver.sh":
        "scripts/verified-gentoo-resolver-trial-pre-pivot.sh",
    "var/lib/dracut/hooks/pre-pivot/99-gentooshit-verified-gentoo-root.sh":
        "scripts/verified-gentoo-root-trial-pre-pivot.sh",
}
SERVICE_V2_REPO_FILES = {
    "usr/bin/open-verified-gentoo-root-trial.sh":
        "scripts/verified-root-v2/open-verified-gentoo-root-trial.sh",
    "usr/bin/prepare-verified-gentoo-resolver-trial.sh":
        "scripts/verified-root-v2/prepare-verified-gentoo-resolver-trial.sh",
    "usr/bin/mount-verified-gentoo-state-trial.sh":
        "scripts/verified-root-v2/mount-verified-gentoo-state-trial.sh",
    "var/lib/dracut/hooks/pre-mount/10-gentooshit-verified-gentoo-root.sh":
        "scripts/verified-gentoo-root-trial-pre-mount.sh",
    "var/lib/dracut/hooks/pre-pivot/40-gentooshit-verified-resolver.sh":
        "scripts/verified-root-v2/verified-gentoo-resolver-trial-pre-pivot.sh",
    "var/lib/dracut/hooks/pre-pivot/99-gentooshit-verified-gentoo-root.sh":
        "scripts/verified-root-v2/verified-gentoo-root-trial-pre-pivot.sh",
}


class InitrdError(Exception):
    """The signed boot payload differs from the approved trial."""


@dataclass(frozen=True)
class Member:
    mode: int
    uid: int
    gid: int
    nlink: int
    offset: int
    size: int


def digest(data: bytes | memoryview) -> str:
    return hashlib.sha256(data).hexdigest()


def bounded_file(path: Path) -> bytes:
    descriptor = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAX_COMPRESSED:
            raise InitrdError("initrd must be a nonempty regular file within the reviewed size cap")
        data = bytearray()
        while block := os.read(descriptor, 1024 * 1024):
            data.extend(block)
            if len(data) > MAX_COMPRESSED:
                raise InitrdError("compressed initrd exceeds the reviewed size cap")
        after = os.fstat(descriptor)
        if (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns) != (
                after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns,
                after.st_ctime_ns):
            raise InitrdError("initrd changed while it was read")
        return bytes(data)
    finally:
        os.close(descriptor)


def decompress_zstd(compressed: bytes) -> bytes:
    with tempfile.NamedTemporaryFile(prefix="gentooshit-initrd-", suffix=".zst") as source:
        source.write(compressed)
        source.flush()
        process = subprocess.Popen(["zstd", "-M128MB", "-dc", "--", source.name],
                                   stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL)
        assert process.stdout is not None
        try:
            chunks: list[bytes] = []
            total = 0
            while block := process.stdout.read(1024 * 1024):
                total += len(block)
                if total > MAX_UNCOMPRESSED:
                    raise InitrdError("expanded initrd exceeds the reviewed size cap")
                chunks.append(block)
            if process.wait(timeout=30) != 0:
                raise InitrdError("initrd is not one valid zstd stream")
            return b"".join(chunks)
        finally:
            process.stdout.close()
            if process.poll() is None:
                process.kill()
                process.wait()


def align4(offset: int) -> int:
    return (offset + 3) & ~3


def parse_newc(archive: bytes) -> dict[str, Member]:
    members: dict[str, Member] = {}
    offset = 0
    while True:
        if offset + 110 > len(archive) or archive[offset:offset + 6] != b"070701":
            raise InitrdError("initrd is not one newc CPIO archive")
        header = archive[offset + 6:offset + 110]
        if not re.fullmatch(rb"[0-9A-Fa-f]{104}", header):
            raise InitrdError("initrd has malformed newc fields")
        try:
            fields = [int(header[index:index + 8], 16) for index in range(0, 104, 8)]
        except ValueError as error:
            raise InitrdError("initrd has malformed newc fields") from error
        mode, uid, gid, nlink, size, namesize = (
            fields[1], fields[2], fields[3], fields[4], fields[6], fields[11])
        if not 1 <= namesize <= 4096 or size > MAX_UNCOMPRESSED:
            raise InitrdError("initrd member exceeds a reviewed size bound")
        name_start = offset + 110
        name_end = name_start + namesize
        if name_end > len(archive) or archive[name_end - 1] != 0:
            raise InitrdError("initrd member name is truncated or unterminated")
        name_bytes = archive[name_start:name_end - 1]
        if b"\0" in name_bytes:
            raise InitrdError("initrd member name contains a hidden NUL")
        try:
            name = name_bytes.decode("utf-8")
        except UnicodeDecodeError as error:
            raise InitrdError("initrd member name is not UTF-8") from error
        components = name.split("/")
        if (not name or name.startswith("/") or "" in components or
                ".." in components or (name != "." and "." in components)):
            raise InitrdError("initrd member has an unsafe path")
        data_start = align4(name_end)
        data_end = data_start + size
        if data_end > len(archive):
            raise InitrdError("initrd member data is truncated")
        offset = align4(data_end)
        if any(archive[name_end:data_start]) or any(archive[data_end:offset]):
            raise InitrdError("initrd member padding is not zero")
        if name == "TRAILER!!!":
            if size or any(archive[offset:]):
                raise InitrdError("initrd has data after its CPIO trailer")
            return members
        if name in members:
            raise InitrdError(f"initrd has a duplicate member: {name}")
        members[name] = Member(mode, uid, gid, nlink, data_start, size)
        if len(members) > 50000:
            raise InitrdError("initrd has too many members")


def inspect(archive: bytes, profile: str, approval: dict,
            luks_uuid: str, filesystem_uuid: str) -> dict[str, str | int]:
    members = parse_newc(archive)
    expected = approval["members"]
    if not isinstance(expected, dict) or not expected:
        raise InitrdError("approval has no boot-critical members")
    for path, selected in expected.items():
        member = members.get(path)
        if member is None:
            raise InitrdError(f"initrd lacks approved member: {path}")
        mode = int(selected["mode"], 8)
        if (not stat.S_ISREG(member.mode) or stat.S_IMODE(member.mode) != mode or
                member.uid != 0 or member.gid != 0 or member.nlink != 1):
            raise InitrdError(f"initrd member has unsafe type, owner or mode: {path}")
        if digest(memoryview(archive)[member.offset:member.offset + member.size]) != selected["sha256"]:
            raise InitrdError(f"initrd member differs from approved digest: {path}")
    manifest_path = f"etc/gentooshit-verified-root/{profile}.manifest"
    manifest = members[manifest_path]
    data = archive[manifest.offset:manifest.offset + manifest.size]
    if data != (ROOT / "config/verified-root" / f"{profile}.manifest").read_bytes():
        raise InitrdError("embedded manifest differs from the reviewed repository file")
    lines = data.decode("ascii").splitlines()
    if (len(lines) != 12 or lines[0] != f"format={profile}" or
            lines[1] != f"luks_uuid={luks_uuid}" or
            lines[2] != f"filesystem_uuid={filesystem_uuid}"):
        raise InitrdError("embedded manifest differs from signed boot identities")
    if profile in ("service-v1", "service-v2"):
        other = "service-v2" if profile == "service-v1" else "service-v1"
        absent = ("etc/gentooshit-verified-root/full-v1.manifest",
                  f"etc/gentooshit-verified-root/{other}.manifest")
        sources = SERVICE_REPO_FILES if profile == "service-v1" else SERVICE_V2_REPO_FILES
        for path, source in sources.items():
            member = members[path]
            if archive[member.offset:member.offset + member.size] != (ROOT / source).read_bytes():
                raise InitrdError(f"embedded service hook differs from reviewed source: {path}")
    else:
        absent = ("etc/gentooshit-verified-root/service-v1.manifest",
                  "etc/gentooshit-verified-root/service-v2.manifest",
                  "var/lib/dracut/hooks/pre-pivot/40-gentooshit-verified-resolver.sh",
                  "usr/bin/mount-verified-gentoo-state-trial.sh",
                  "usr/bin/prepare-verified-gentoo-resolver-trial.sh")
    for path in absent:
        if path in members:
            raise InitrdError(f"initrd contains a conflicting trial member: {path}")
    return {"profile": profile, "members": len(members),
            "root_hash": lines[11].removeprefix("root_hash=")}


def verify(initrd: Path, profile: str, luks_uuid: str,
           filesystem_uuid: str) -> dict[str, str | int]:
    if not UUID.fullmatch(luks_uuid) or not UUID.fullmatch(filesystem_uuid):
        raise InitrdError("expected LUKS and filesystem UUIDs must be canonical")
    approvals = json.loads(APPROVALS.read_text())
    if approvals.get("format") != 1 or profile not in ("full-v1", "service-v1", "service-v2"):
        raise InitrdError("unknown verified-root approval profile")
    approval = approvals["profiles"][profile]
    approved_sha = approval["initrd_sha256"]
    if not isinstance(approved_sha, str) or not HEX.fullmatch(approved_sha):
        raise InitrdError("approved initrd SHA-256 is malformed")
    compressed = bounded_file(initrd)
    actual_sha = digest(compressed)
    if actual_sha != approved_sha:
        raise InitrdError("initrd differs from the independently approved complete archive")
    report = inspect(decompress_zstd(compressed), profile, approval,
                     luks_uuid, filesystem_uuid)
    return {"initrd_sha256": actual_sha, **report}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--initrd", type=Path, required=True)
    parser.add_argument("--profile", choices=("full-v1", "service-v1", "service-v2"), required=True)
    parser.add_argument("--luks-uuid", required=True)
    parser.add_argument("--filesystem-uuid", required=True)
    args = parser.parse_args()
    try:
        report = verify(args.initrd, args.profile, args.luks_uuid,
                        args.filesystem_uuid)
    except (OSError, ValueError, KeyError, TypeError, InitrdError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
