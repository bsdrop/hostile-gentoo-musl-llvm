#!/usr/bin/env python3
"""Require an approved, inspectable VM dm-verity initrd before signing or use.

The complete compressed archive is pinned. Selected boot-critical members are
also inspected as newc CPIO entries so a changed pin alone cannot bless a
missing hook, a symlink, unsafe ownership, or a different reviewed script.
"""

import argparse
import hashlib
import json
import re
import stat
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from initrd_archive import (MAX_COMPRESSED, InitrdError, Member, align4, bounded_file,
                            decompress_zstd, parse_newc)


ROOT = Path(__file__).resolve().parent.parent
APPROVALS = ROOT / "config/verified-root/approved-initrds.json"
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


def digest(data: bytes | memoryview) -> str:
    return hashlib.sha256(data).hexdigest()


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
