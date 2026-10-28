#!/usr/bin/env python3
"""Inspect a pinned normal physical LUKS initrd before signing its UKI."""

import argparse
import hashlib
import importlib.util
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
DEVICES = {"dev/console": (5, 1), "dev/null": (1, 3),
           "dev/kmsg": (1, 11), "dev/random": (1, 8), "dev/urandom": (1, 9)}
SENSITIVE_NAME = re.compile(
    r"(?:^|/)(?:authorized_keys|luks-key|luks-test-key|signing_key\.pem|"
    r"ssh_host_[^/]*_key(?:\.pub)?|(?:pk|kek|db)\.key)(?:$|/)", re.I)
ROOT = Path(__file__).resolve().parent.parent
PHYSICAL_VERITY = {
    "etc/gentooshit-physical-verity/physical-file-v1.manifest": None,
    "usr/bin/open-physical-verity-root.sh": ROOT / "scripts/physical-verity/open-root.sh",
    "var/lib/dracut/hooks/pre-mount/10-gentooshit-physical-verity.sh":
        ROOT / "scripts/physical-verity/pre-mount.sh",
    "var/lib/dracut/hooks/pre-pivot/99-gentooshit-physical-verity.sh":
        ROOT / "scripts/physical-verity/pre-pivot-probe.sh",
}
PHYSICAL_VERITY_SERVICE = {
    **PHYSICAL_VERITY,
    "var/lib/dracut/hooks/pre-pivot/99-gentooshit-physical-verity.sh":
        ROOT / "scripts/physical-verity/pre-pivot-service.sh",
    "usr/bin/prepare-physical-verity-resolver-service.sh":
        ROOT / "scripts/physical-verity/prepare-resolver-service.sh",
    "usr/bin/mount-physical-verity-state-service.sh":
        ROOT / "scripts/physical-verity/mount-state-service.sh",
    "var/lib/dracut/hooks/pre-pivot/40-gentooshit-physical-resolver.sh":
        ROOT / "scripts/physical-verity/resolver-pre-pivot-service.sh",
}
PHYSICAL_VERITY_SERVICE_A = {
    **PHYSICAL_VERITY_SERVICE,
    "usr/bin/prepare-physical-verity-resolver-service.sh":
        ROOT / "scripts/physical-verity/prepare-resolver-service-a.sh",
    "usr/bin/mount-physical-verity-state-service.sh":
        ROOT / "scripts/physical-verity/mount-state-service-a.sh",
}
PHYSICAL_VERITY_DIR = "etc/gentooshit-physical-verity"
PHYSICAL_VERITY_BINARIES = ("usr/bin/veritysetup", "usr/bin/sha256sum",
                            "usr/bin/losetup", "usr/bin/blockdev", "usr/bin/grep")


def inspect(archive: bytes, root_fs: str,
            physical_verity: bool = False,
            service_trial: bool = False,
            service_a_bootstrap: bool = False) -> dict[str, int | list[str]]:
    if service_trial and service_a_bootstrap:
        raise InitrdError("A bootstrap and reviewed B service modes are exclusive")
    members = parse_newc(archive)
    approved_verity = (PHYSICAL_VERITY_SERVICE_A if service_a_bootstrap else
                       PHYSICAL_VERITY_SERVICE if service_trial else PHYSICAL_VERITY)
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
    if root_fs == "ext4" and "btrfs" in module_names:
        raise InitrdError("ext4 physical initrd unexpectedly contains the Btrfs dracut module")
    forbidden_modules = [name for name in module_names
                         if name in FORBIDDEN_MODULES or name.startswith(("systemd", "virtio"))]
    if forbidden_modules:
        raise InitrdError(f"physical initrd contains VM, resume or systemd modules: {forbidden_modules}")
    for path, (major, minor) in DEVICES.items():
        member = members.get(path)
        if (member is None or not stat.S_ISCHR(member.mode) or
                stat.S_IMODE(member.mode) != 0o600 or
                member.uid != 0 or member.gid != 0 or member.nlink != 1 or
                member.size != 0 or
                (member.rdev_major, member.rdev_minor) != (major, minor)):
            raise InitrdError(f"missing or unsafe initrd device node: {path}")
    for path, member in members.items():
        if member.uid != 0 or member.gid != 0:
            raise InitrdError(f"physical initrd has a non-root-owned member: {path}")
        if path.endswith((".ko", ".ko.zst", ".ko.xz", ".ko.gz")):
            raise InitrdError(f"physical initrd unexpectedly embeds a kernel module: {path}")
        if path in ("etc/crypttab", "etc/fstab") or path.startswith("etc/cmdline.d/"):
            raise InitrdError(f"physical initrd contains an embedded boot override: {path}")
        if SENSITIVE_NAME.search(path) or path.startswith("secure-migrate/"):
            raise InitrdError(f"physical initrd contains a sensitive key or login path: {path}")
        if (path.startswith("etc/gentooshit-verified-root/") or
                path.endswith("-trial.sh") or
                "gentooshit-verified-" in path or
                path.startswith("var/lib/dracut/hooks/pre-mount/99-mount-virt") or
                path.startswith("var/lib/dracut/hooks/cmdline/95-parse-virt")):
            raise InitrdError(f"physical initrd contains a VM trial or verified-root member: {path}")
        if ("physical-verity" in path or "physical-resolver" in path) and (
                not physical_verity or
                (path not in approved_verity and path != PHYSICAL_VERITY_DIR)):
            raise InitrdError(f"physical initrd contains an unapproved verity member: {path}")
    if physical_verity:
        directory = members.get(PHYSICAL_VERITY_DIR)
        if (directory is None or not stat.S_ISDIR(directory.mode) or
                stat.S_IMODE(directory.mode) != 0o700 or directory.uid != 0 or
                directory.gid != 0 or directory.nlink != 2 or directory.size != 0):
            raise InitrdError("physical verity manifest directory is unsafe")
        for path in (*approved_verity, *PHYSICAL_VERITY_BINARIES):
            member = members.get(path)
            mode = 0o600 if path.endswith(".manifest") else 0o755
            if (member is None or not stat.S_ISREG(member.mode) or
                    stat.S_IMODE(member.mode) != mode or member.uid != 0 or
                    member.gid != 0 or member.nlink != 1 or member.size == 0):
                raise InitrdError(f"missing or unsafe physical verity member: {path}")
    return {"members": len(members), "dracut_modules": module_names}


def verify(initrd: Path, approved_sha256: str, root_fs: str,
           inventory: bool = False, verity_manifest: Path | None = None,
           manifest_sha256: str | None = None,
           release: str | None = None, slot: str | None = None,
           luks_uuid: str | None = None, store_uuid: str | None = None,
           image_uuid: str | None = None,
           service_trial: bool = False,
           service_a_bootstrap: bool = False) -> dict[str, object]:
    if service_trial and service_a_bootstrap:
        raise InitrdError("A bootstrap and reviewed B service modes are exclusive")
    if not HEX.fullmatch(approved_sha256):
        raise InitrdError("independent initrd SHA-256 pin must be 64 lowercase hex digits")
    if root_fs not in ("ext4", "btrfs"):
        raise InitrdError("normal physical initrd root filesystem must be ext4 or btrfs")
    physical_verity = verity_manifest is not None
    if (service_trial or service_a_bootstrap) and not physical_verity:
        raise InitrdError("physical service trial requires the signed manifest")
    if physical_verity:
        if (root_fs != "btrfs" or not all((manifest_sha256, release, slot,
                                            luks_uuid, store_uuid, image_uuid)) or
                not HEX.fullmatch(manifest_sha256)):
            raise InitrdError("physical verity requires Btrfs store and all independent manifest identities")
    elif any((manifest_sha256, release, slot, luks_uuid, store_uuid, image_uuid)):
        raise InitrdError("physical verity identities require a manifest")
    compressed = bounded_file(initrd)
    actual_sha256 = hashlib.sha256(compressed).hexdigest()
    if actual_sha256 != approved_sha256:
        raise InitrdError("initrd differs from the independent SHA-256 pin")
    archive = decompress_zstd(compressed)
    report: dict[str, object] = {"initrd_sha256": actual_sha256, "root_fs": root_fs,
                                 **inspect(archive, root_fs, physical_verity, service_trial,
                                           service_a_bootstrap)}
    if physical_verity:
        spec = importlib.util.spec_from_file_location(
            "physical_verity_candidate", ROOT / "scripts/verify-physical-verity-candidate.py")
        if spec is None or spec.loader is None:
            raise InitrdError("physical verity manifest parser is unavailable")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        try:
            manifest_bytes, _ = module.read_manifest(verity_manifest)
        except module.CandidateError as error:
            raise InitrdError(str(error)) from error
        if hashlib.sha256(manifest_bytes).hexdigest() != manifest_sha256:
            raise InitrdError("physical verity manifest differs from the independent SHA-256 pin")
        try:
            values = module.parse_manifest(manifest_bytes)
        except module.CandidateError as error:
            raise InitrdError(str(error)) from error
        for name, wanted in (("release", release), ("slot", slot),
                             ("luks_uuid", luks_uuid), ("store_uuid", store_uuid),
                             ("root_uuid", image_uuid)):
            if values[name] != wanted:
                raise InitrdError(f"physical verity manifest {name} differs from independent inventory")
        if service_trial and (values["slot"] != "B" or
                              values["subvolume"] != "@physical-service-B"):
            raise InitrdError("physical service trial manifest selects a different slot")
        if service_a_bootstrap and (values["slot"] != "A" or
                                    values["subvolume"] != "@physical-service-A"):
            raise InitrdError("physical A bootstrap manifest selects a different slot")
        members = parse_newc(archive)
        approved_verity = (PHYSICAL_VERITY_SERVICE_A if service_a_bootstrap else
                           PHYSICAL_VERITY_SERVICE if service_trial else PHYSICAL_VERITY)
        for path, source in approved_verity.items():
            member = members[path]
            payload = memoryview(archive)[member.offset:member.offset + member.size]
            expected = manifest_bytes if source is None else source.read_bytes()
            if payload != expected:
                raise InitrdError(f"physical verity initrd member differs from reviewed source: {path}")
        report.update({"verity_slot": slot, "verity_root_hash": values["root_hash"],
                       "manifest_sha256": manifest_sha256, "image_uuid": image_uuid,
                       "verity_profile": ("service-a-bootstrap" if service_a_bootstrap else
                                          "service-trial" if service_trial else
                                          "pre-pivot-probe")})
    if inventory:
        report["inventory"] = [
            {"path": path, "mode": f"{member.mode:07o}", "uid": member.uid,
             "gid": member.gid, "nlink": member.nlink, "size": member.size,
             "rdev_major": member.rdev_major, "rdev_minor": member.rdev_minor,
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
    parser.add_argument("--verity-manifest", type=Path)
    parser.add_argument("--manifest-sha256")
    parser.add_argument("--release")
    parser.add_argument("--slot")
    parser.add_argument("--luks-uuid")
    parser.add_argument("--store-uuid")
    parser.add_argument("--image-uuid")
    parser.add_argument("--verity-service-trial", action="store_true")
    parser.add_argument("--verity-service-a-bootstrap", action="store_true")
    args = parser.parse_args()
    try:
        report = verify(args.initrd, args.sha256, args.root_fs, args.inventory,
                        args.verity_manifest, args.manifest_sha256, args.release,
                        args.slot, args.luks_uuid, args.store_uuid, args.image_uuid,
                        args.verity_service_trial, args.verity_service_a_bootstrap)
    except (OSError, ValueError, InitrdError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
