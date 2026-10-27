#!/usr/bin/env python3
"""Inspect a pinned normal physical LUKS initrd before signing its UKI."""

import argparse
import hashlib
import json
import re
import stat
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from initrd_archive import InitrdError, bounded_file, decompress_zstd, parse_newc


HEX = re.compile(r"[0-9a-f]{64}\Z")
REQUIRED = (
    "init", "usr/bin/cryptsetup", "usr/bin/cryptroot-ask",
    "usr/bin/switch_root", "usr/bin/udevadm",
    "var/lib/dracut/hooks/cmdline/30-parse-crypt.sh",
    "var/lib/dracut/hooks/pre-pivot/50-selinux-loadpolicy.sh",
)
FORBIDDEN_MODULES = {"qemu", "qemu-net", "virtfs", "virtiofs", "resume"}


def inspect(archive: bytes, root_fs: str) -> dict[str, int | list[str]]:
    members = parse_newc(archive)
    for path in REQUIRED + (("usr/bin/btrfs",) if root_fs == "btrfs" else ()):
        member = members.get(path)
        if (member is None or not stat.S_ISREG(member.mode) or
                not stat.S_IMODE(member.mode) & 0o111 or
                member.uid != 0 or member.gid != 0 or member.nlink != 1 or
                member.size == 0):
            raise InitrdError(f"missing or unsafe boot-critical initrd member: {path}")
    modules = members.get("usr/lib/dracut/modules.txt")
    if (modules is None or not stat.S_ISREG(modules.mode) or
            modules.uid != 0 or modules.gid != 0 or modules.nlink != 1 or
            modules.size > 4096):
        raise InitrdError("missing or unsafe dracut module inventory")
    try:
        module_names = archive[modules.offset:modules.offset + modules.size].decode("ascii").splitlines()
    except UnicodeDecodeError as error:
        raise InitrdError("dracut module inventory is not ASCII") from error
    if (not module_names or len(module_names) != len(set(module_names)) or
            any(re.fullmatch(r"[a-z0-9][a-z0-9_-]*", name) is None for name in module_names)):
        raise InitrdError("dracut module inventory is malformed")
    required_modules = {"crypt", "selinux", "rootfs-block", "udev-rules"}
    if root_fs == "btrfs":
        required_modules.add("btrfs")
    if not required_modules.issubset(module_names):
        raise InitrdError("initrd lacks required LUKS, root or SELinux dracut modules")
    forbidden_modules = [name for name in module_names
                         if name in FORBIDDEN_MODULES or name.startswith(("systemd", "virtio"))]
    if forbidden_modules:
        raise InitrdError(f"physical initrd contains VM, resume or systemd modules: {forbidden_modules}")
    for path, member in members.items():
        if member.uid != 0 or member.gid != 0:
            raise InitrdError(f"physical initrd has a non-root-owned member: {path}")
        if (path.startswith("etc/gentooshit-verified-root/") or
                path.endswith("-trial.sh") or
                "gentooshit-verified-" in path or
                path.startswith("var/lib/dracut/hooks/pre-mount/99-mount-virt") or
                path.startswith("var/lib/dracut/hooks/cmdline/95-parse-virt")):
            raise InitrdError(f"physical initrd contains a VM trial or verified-root member: {path}")
    return {"members": len(members), "dracut_modules": module_names}


def verify(initrd: Path, approved_sha256: str, root_fs: str,
           inventory: bool = False) -> dict[str, object]:
    if not HEX.fullmatch(approved_sha256):
        raise InitrdError("independent initrd SHA-256 pin must be 64 lowercase hex digits")
    if root_fs not in ("ext4", "btrfs"):
        raise InitrdError("normal physical initrd root filesystem must be ext4 or btrfs")
    compressed = bounded_file(initrd)
    actual_sha256 = hashlib.sha256(compressed).hexdigest()
    if actual_sha256 != approved_sha256:
        raise InitrdError("initrd differs from the independent SHA-256 pin")
    archive = decompress_zstd(compressed)
    report: dict[str, object] = {"initrd_sha256": actual_sha256, "root_fs": root_fs,
                                 **inspect(archive, root_fs)}
    if inventory:
        report["inventory"] = [
            {"path": path, "mode": f"{member.mode:07o}", "uid": member.uid,
             "gid": member.gid, "nlink": member.nlink, "size": member.size,
             "sha256": hashlib.sha256(
                 memoryview(archive)[member.offset:member.offset + member.size]).hexdigest()}
            for path, member in sorted(parse_newc(archive).items())]
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--initrd", type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--root-fs", choices=("ext4", "btrfs"), required=True)
    parser.add_argument("--inventory", action="store_true",
                        help="include every member's type, mode, owner, size and SHA-256")
    args = parser.parse_args()
    try:
        report = verify(args.initrd, args.sha256, args.root_fs, args.inventory)
    except (OSError, ValueError, InitrdError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
