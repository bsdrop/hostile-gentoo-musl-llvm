#!/usr/bin/env python3
"""Derive a physical dm-verity probe or isolated service slot from pinned initrds.

Only four userland tools are copied from the reviewed VM trial archive. Their
shared libraries must already match the physical base byte-for-byte. No VM
hook, module, key or policy file is copied. The result still needs an
independent complete-archive pin before physical-profile trial signing.
"""

import argparse
import hashlib
import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from initrd_archive import MAX_COMPRESSED, InitrdError, bounded_file, decompress_zstd, parse_newc


ROOT = Path(__file__).resolve().parent.parent
TOOLS = ("usr/bin/veritysetup", "usr/bin/sha256sum", "usr/bin/blockdev", "usr/bin/grep")
ADDED_DIR = "etc/gentooshit-physical-verity"
ADDED = {
    "etc/gentooshit-physical-verity/physical-file-v1.manifest": None,
    "usr/bin/open-physical-verity-root.sh": ROOT / "scripts/physical-verity/open-root.sh",
    "var/lib/dracut/hooks/pre-mount/10-gentooshit-physical-verity.sh":
        ROOT / "scripts/physical-verity/pre-mount.sh",
    "var/lib/dracut/hooks/pre-pivot/99-gentooshit-physical-verity.sh":
        ROOT / "scripts/physical-verity/pre-pivot-probe.sh",
}
SERVICE_ADDED = {
    **ADDED,
    "var/lib/dracut/hooks/pre-pivot/99-gentooshit-physical-verity.sh":
        ROOT / "scripts/physical-verity/pre-pivot-service.sh",
    "usr/bin/prepare-physical-verity-resolver-service.sh":
        ROOT / "scripts/physical-verity/prepare-resolver-service.sh",
    "usr/bin/mount-physical-verity-state-service.sh":
        ROOT / "scripts/physical-verity/mount-state-service.sh",
    "var/lib/dracut/hooks/pre-pivot/40-gentooshit-physical-resolver.sh":
        ROOT / "scripts/physical-verity/resolver-pre-pivot-service.sh",
}
SERVICE_A_ADDED = {
    **SERVICE_ADDED,
    "usr/bin/prepare-physical-verity-resolver-service.sh":
        ROOT / "scripts/physical-verity/prepare-resolver-service-a.sh",
    "usr/bin/mount-physical-verity-state-service.sh":
        ROOT / "scripts/physical-verity/mount-state-service-a.sh",
}


class DeriveError(Exception):
    """The pinned source archives cannot form the reviewed physical probe."""


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def trailer_offset(archive: bytes) -> int:
    offset = 0
    while True:
        if archive[offset:offset + 6] != b"070701":
            raise DeriveError("source is not one newc archive")
        size = int(archive[offset + 54:offset + 62], 16)
        namesize = int(archive[offset + 94:offset + 102], 16)
        start = (offset + 110 + namesize + 3) & ~3
        name = archive[offset + 110:offset + 110 + namesize - 1]
        if name == b"TRAILER!!!":
            return offset
        offset = (start + size + 3) & ~3


def entry(name: str, content: bytes, mode: int, inode: int, nlink: int = 1) -> bytes:
    encoded = name.encode("ascii") + b"\0"
    fields = (inode, mode, 0, 0, nlink, 0, len(content), 0, 0, 0, 0,
              len(encoded), 0)
    header = b"070701" + b"".join(f"{field:08X}".encode() for field in fields)
    prefix = header + encoded
    prefix += b"\0" * (-len(prefix) % 4)
    payload = prefix + content
    return payload + b"\0" * (-len(payload) % 4)


def derive(base: bytes, tools: bytes, manifest: bytes,
           service_trial: bool = False,
           service_a_bootstrap: bool = False) -> tuple[bytes, dict]:
    if service_trial and service_a_bootstrap:
        raise DeriveError("A bootstrap and reviewed B service modes are exclusive")
    base_members = parse_newc(base)
    tool_members = parse_newc(tools)
    added = SERVICE_A_ADDED if service_a_bootstrap else (
        SERVICE_ADDED if service_trial else ADDED)
    selected = {ADDED_DIR, *added, *TOOLS}
    if selected & base_members.keys():
        raise DeriveError("physical base already contains a probe or selected tool")
    for path, member in tool_members.items():
        basename = path.rsplit("/", 1)[-1]
        if (path.startswith(("usr/lib/", "usr/lib64/", "lib/", "lib64/")) and
                (re.search(r"\.so(?:\.|$)", basename) or basename.startswith("ld-"))):
            base_member = base_members.get(path)
            if (base_member is None or base_member.mode != member.mode or
                    base[base_member.offset:base_member.offset + base_member.size] !=
                    tools[member.offset:member.offset + member.size]):
                raise DeriveError(f"tool archive needs a missing or different shared library: {path}")
    additions = [(ADDED_DIR, b"", stat.S_IFDIR | 0o700, 2)]
    for path, source in added.items():
        data = manifest if source is None else source.read_bytes()
        mode = 0o600 if source is None else 0o755
        additions.append((path, data, stat.S_IFREG | mode, 1))
    for path in TOOLS:
        member = tool_members.get(path)
        if (member is None or not stat.S_ISREG(member.mode) or
                stat.S_IMODE(member.mode) != 0o755 or member.uid != 0 or
                member.gid != 0 or member.nlink != 1 or member.size == 0):
            raise DeriveError(f"tool archive lacks one safe binary: {path}")
        additions.append((path, tools[member.offset:member.offset + member.size],
                          member.mode, 1))
    offset = trailer_offset(base)
    appended = b"".join(entry(name, content, mode, 0x60000000 + number, nlink)
                        for number, (name, content, mode, nlink) in enumerate(additions))
    result = base[:offset] + appended + base[offset:]
    after = parse_newc(result)
    if set(after) != set(base_members) | selected:
        raise DeriveError("derived member inventory differs from the selected additions")
    for path, member in base_members.items():
        other = after[path]
        if ((member.mode, member.uid, member.gid, member.nlink, member.size) != (
                other.mode, other.uid, other.gid, other.nlink, other.size) or
                base[member.offset:member.offset + member.size] !=
                result[other.offset:other.offset + other.size]):
            raise DeriveError(f"unselected base member changed: {path}")
    profile = ("service-a-bootstrap" if service_a_bootstrap else
               "service-trial" if service_trial else "pre-pivot-probe")
    return result, {"profile": profile,
                    "base_members": len(base_members), "derived_members": len(after),
                    "added_members": len(selected),
                    "tool_sha256": {name: sha(after_payload(result, after[name])) for name in TOOLS}}


def after_payload(archive: bytes, member) -> bytes:
    return archive[member.offset:member.offset + member.size]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("base", "tools", "manifest", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--base-sha256", required=True)
    parser.add_argument("--tools-sha256", required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--service-trial", action="store_true",
                        help="mount the reviewed encrypted state and enter normal OpenRC")
    parser.add_argument("--service-a-bootstrap", action="store_true",
                        help="derive an unsigned A service bootstrap for isolated VM testing")
    args = parser.parse_args()
    try:
        if args.service_trial and args.service_a_bootstrap:
            raise DeriveError("A bootstrap and reviewed B service modes are exclusive")
        for name in ("base", "tools", "manifest"):
            expected = getattr(args, f"{name}_sha256")
            if len(expected) != 64 or any(ch not in "0123456789abcdef" for ch in expected):
                raise DeriveError(f"independent {name} pin is malformed")
        base_bytes = bounded_file(args.base)
        tool_bytes = bounded_file(args.tools)
        spec = importlib.util.spec_from_file_location(
            "physical_verity_candidate", ROOT / "scripts/verify-physical-verity-candidate.py")
        if spec is None or spec.loader is None:
            raise DeriveError("physical manifest parser is unavailable")
        candidate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(candidate)
        try:
            manifest, _ = candidate.read_manifest(args.manifest)
            values = candidate.parse_manifest(manifest)
        except candidate.CandidateError as error:
            raise DeriveError(f"physical manifest is malformed: {error}") from error
        if args.service_trial and (values["slot"] != "B" or
                                   values["subvolume"] != "@physical-service-B"):
            raise DeriveError("physical service trial requires the reviewed B slot")
        if args.service_a_bootstrap and (values["slot"] != "A" or
                                         values["subvolume"] != "@physical-service-A"):
            raise DeriveError("physical A bootstrap requires its own slot manifest")
        if (sha(base_bytes) != args.base_sha256 or
                sha(tool_bytes) != args.tools_sha256 or
                sha(manifest) != args.manifest_sha256):
            raise DeriveError("source archive or manifest differs from its independent pin")
        base_check = subprocess.run(
            [sys.executable, str(ROOT / "scripts/verify-physical-initrd.py"),
             "--initrd", str(args.base), "--sha256", args.base_sha256,
             "--root-fs", "btrfs"], capture_output=True, text=True, check=False)
        if base_check.returncode:
            raise DeriveError("base initrd fails the normal physical Btrfs policy")
        base = decompress_zstd(base_bytes)
        tools = decompress_zstd(tool_bytes)
        expanded, report = derive(base, tools, manifest, args.service_trial,
                                  args.service_a_bootstrap)
        compressed = subprocess.run(["zstd", "-q", "-T1", "-3", "-c"],
                                    input=expanded, capture_output=True, check=False)
        if compressed.returncode or not 0 < len(compressed.stdout) <= MAX_COMPRESSED:
            raise DeriveError("derived initrd compression failed or exceeded the size cap")
        parent = args.output.parent.lstat()
        if (not stat.S_ISDIR(parent.st_mode) or parent.st_uid != os.geteuid() or
                stat.S_IMODE(parent.st_mode) != 0o700):
            raise DeriveError("output directory must be an owned private 0700 directory")
        fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(compressed.stdout)
            stream.flush()
            os.fsync(stream.fileno())
        print(json.dumps({**report, "initrd_sha256": sha(compressed.stdout),
                          "expanded_sha256": sha(expanded)}, sort_keys=True))
        return 0
    except (OSError, ValueError, InitrdError, DeriveError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
