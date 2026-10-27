#!/usr/bin/env python3
"""Read-only acceptance gate for a booted physical-profile LUKS Gentoo root.

The caller supplies independently retained identities. Run from a confined
administrator session after boot; use the separate offline release-pair and
ESP gates before changing BootNext or retiring the known-good slot.
"""

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import zlib
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z")
SHA256 = re.compile(r"[0-9a-f]{64}\Z")
RELEASE = re.compile(r"[A-Za-z0-9._+-]+-strict\Z")
SUBVOL = re.compile(r"@[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
ZERO_UUID = "00000000-0000-0000-0000-000000000000"
MAX_CONFIG_GZ = 2 * 1024 * 1024
MAX_CONFIG = 4 * 1024 * 1024


class BootError(Exception):
    """The running boot differs from independently reviewed identities."""


def run(argv: list[str], label: str) -> str:
    try:
        result = subprocess.run(argv, capture_output=True, text=True,
                                check=False, timeout=30)
    except subprocess.TimeoutExpired as error:
        raise BootError(f"{label} timed out") from error
    if len(result.stdout) > 65536 or len(result.stderr) > 65536:
        raise BootError(f"{label} produced excessive output")
    if result.returncode:
        raise BootError(f"{label} failed: {(result.stderr or result.stdout).strip()[-300:]}")
    return result.stdout.strip()


def read_proc(path: Path, limit: int) -> bytes:
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode):
            raise BootError(f"expected a regular kernel state file: {path}")
        data = bytearray()
        while block := os.read(fd, min(65536, limit + 1 - len(data))):
            data.extend(block)
            if len(data) > limit:
                raise BootError(f"kernel state file exceeds its size cap: {path}")
        after = os.fstat(fd)
        if (before.st_dev, before.st_ino) != (after.st_dev, after.st_ino):
            raise BootError(f"kernel state file changed while reading: {path}")
        return bytes(data)
    finally:
        os.close(fd)


def validate_inputs(args: argparse.Namespace) -> None:
    if not RELEASE.fullmatch(args.release):
        raise BootError("expected release must be a final -strict kernel")
    if (not UUID.fullmatch(args.luks_uuid) or not UUID.fullmatch(args.root_uuid) or
            args.luks_uuid == ZERO_UUID or args.root_uuid == ZERO_UUID or
            args.luks_uuid == args.root_uuid):
        raise BootError("independent LUKS and root UUIDs must be distinct canonical values")
    if not SHA256.fullmatch(args.config_sha256):
        raise BootError("independent kernel config SHA-256 is malformed")
    for name in ("pk", "kek", "db"):
        if not SHA256.fullmatch(getattr(args, f"{name}_sha256")):
            raise BootError(f"independent {name} DER SHA-256 is malformed")
    if args.root_fs == "ext4" and args.root_subvol is not None:
        raise BootError("ext4 does not have a root subvolume")
    if args.root_fs == "btrfs" and (args.root_subvol is None or
            (args.root_subvol != "@" and not SUBVOL.fullmatch(args.root_subvol)) or
            args.root_subvol in ("@home", "@swap", "@snapshots")):
        raise BootError("Btrfs needs a non-reserved direct root subvolume")
    device = args.luks_device
    if (device.parent != Path("/dev/disk/by-id") or device.name in (".", "..") or
            not device.is_symlink()):
        raise BootError("LUKS device must be one direct /dev/disk/by-id/ symlink")


def check_cmdline(data: bytes, luks_uuid: str, root_uuid: str,
                  root_fs: str, root_subvol: str | None) -> None:
    template = ROOT / "config" / ("secure-boot-btrfs.cmdline.template"
                                   if root_fs == "btrfs" else "secure-boot.cmdline.template")
    expected = template.read_bytes().replace(b"__LUKS_UUID__", luks_uuid.encode()).replace(
        b"__ROOT_UUID__", root_uuid.encode())
    if root_fs == "btrfs":
        expected = expected.replace(b"rootflags=subvol=@ ro",
                                    f"rootflags=subvol={root_subvol} ro".encode())
    if (b"\0" in data or b"\r" in data or
            data.removesuffix(b"\n") != expected.removesuffix(b"\n")):
        raise BootError("running kernel command line differs from the reviewed template and UUIDs")


def check_config(compressed: bytes, approved_sha256: str, root_fs: str) -> str:
    try:
        decoder = zlib.decompressobj(wbits=31)
        config = decoder.decompress(compressed, MAX_CONFIG + 1)
        if len(config) > MAX_CONFIG:
            raise BootError("running kernel embedded config exceeds its size cap")
        config += decoder.flush(MAX_CONFIG + 1 - len(config))
    except zlib.error as error:
        raise BootError("running kernel embedded config is not valid gzip") from error
    if len(config) > MAX_CONFIG or not decoder.eof or decoder.unused_data:
        raise BootError("running kernel embedded config exceeds its bound or has trailing data")
    digest = hashlib.sha256(config).hexdigest()
    if digest != approved_sha256:
        raise BootError("running kernel config differs from the independent SHA-256 pin")
    try:
        lines = config.decode("ascii").splitlines()
    except UnicodeDecodeError as error:
        raise BootError("running kernel config is not ASCII") from error
    required = {"CONFIG_DM_CRYPT=y", "CONFIG_SECURITY_SELINUX=y",
                "CONFIG_IKCONFIG_PROC=y", "CONFIG_CMDLINE=\"\"",
                "# CONFIG_SECURITY_SELINUX_BOOTPARAM is not set",
                "# CONFIG_SECURITY_SELINUX_DEVELOP is not set",
                "CONFIG_BTRFS_FS=y" if root_fs == "btrfs" else "CONFIG_EXT4_FS=y"}
    if (not required.issubset(lines) or
            not ({"CONFIG_MODULE_SIG_FORCE=y", "# CONFIG_MODULES is not set"} & set(lines))):
        raise BootError("running kernel lacks the strict root or module trust configuration")
    return digest


def check_mount(record: dict, root_fs: str, root_subvol: str | None) -> str:
    expected_root = f"/{root_subvol}" if root_fs == "btrfs" else "/"
    source = record.get("source")
    if (record.get("target") != "/" or record.get("fstype") != root_fs or
            record.get("fsroot") != expected_root or
            not isinstance(source, str) or
            source.split("[", 1)[0] != "/dev/mapper/cryptroot" or
            (root_fs == "ext4" and "[" in source) or
            ("[" in source and not source.endswith(f"[{expected_root}]"))):
        raise BootError("running root mount is not the reviewed cryptroot filesystem/slot")
    return source


def parse_mount(output: str, root_fs: str, root_subvol: str | None) -> str:
    try:
        records = json.loads(output)["filesystems"]
    except (ValueError, KeyError, TypeError) as error:
        raise BootError("root mount inventory is malformed") from error
    if not isinstance(records, list) or len(records) != 1 or not isinstance(records[0], dict):
        raise BootError("expected exactly one running root mount")
    return check_mount(records[0], root_fs, root_subvol)


def block_id(path: Path) -> tuple[int, int]:
    info = path.stat()
    if not stat.S_ISBLK(info.st_mode):
        raise BootError(f"expected a block device: {path}")
    return os.major(info.st_rdev), os.minor(info.st_rdev)


def check_chain(args: argparse.Namespace, mount_source: str) -> tuple[tuple[int, int], tuple[int, int]]:
    mapper = Path("/dev/mapper/cryptroot")
    mapper_id = block_id(mapper)
    luks_id = block_id(args.luks_device)
    if block_id(Path(mount_source.split("[", 1)[0])) != mapper_id:
        raise BootError("root mount differs from the active LUKS mapper")
    dm = Path(f"/sys/dev/block/{mapper_id[0]}:{mapper_id[1]}")
    if (dm / "dm/name").read_text().strip() != "cryptroot":
        raise BootError("active device-mapper name differs from cryptroot")
    expected_dm_uuid = f"CRYPT-LUKS2-{args.luks_uuid.replace('-', '')}-cryptroot"
    if (dm / "dm/uuid").read_text().strip() != expected_dm_uuid:
        raise BootError("active device-mapper UUID differs from the reviewed LUKS2 volume")
    slaves = list((dm / "slaves").iterdir())
    if (len(slaves) != 1 or
            (slaves[0] / "dev").read_text().strip() != f"{luks_id[0]}:{luks_id[1]}"):
        raise BootError("root mapper has a different or multiple backing devices")
    for uuid, expected in ((args.luks_uuid, luks_id), (args.root_uuid, mapper_id)):
        if block_id(Path("/dev/disk/by-uuid") / uuid) != expected:
            raise BootError(f"UUID alias does not identify the reviewed root chain: {uuid}")
    if args.root_fs == "btrfs":
        devices = list((Path("/sys/fs/btrfs") / args.root_uuid / "devices").iterdir())
        if len(devices) != 1 or devices[0].name != mapper.resolve().name:
            raise BootError("Btrfs root spans an unreviewed or different device")
    return mapper_id, luks_id


def check_crypt_status(text: str, luks_device: Path,
                       expected_luks: str) -> None:
    fields = {}
    for line in text.splitlines():
        match = re.fullmatch(r"\s*(type|device):\s*(\S+)\s*", line)
        if match:
            if match[1] in fields:
                raise BootError("cryptsetup status contains duplicate boot-critical fields")
            fields[match[1]] = match[2]
    if fields.get("type") != "LUKS2" or "device" not in fields:
        raise BootError("active root mapper is not one LUKS2 device")
    if block_id(Path(fields["device"])) != block_id(luks_device):
        raise BootError("cryptsetup status points at a different LUKS device")
    if run(["cryptsetup", "luksUUID", str(luks_device)], "LUKS UUID") != expected_luks:
        raise BootError("LUKS header UUID differs from the independent record")


def check_audit(text: str) -> dict[str, int]:
    values = {}
    for line in text.splitlines():
        match = re.fullmatch(r"(enabled|lost|backlog) ([0-9]+)", line)
        if match:
            if match[1] in values:
                raise BootError("duplicate audit status field")
            values[match[1]] = int(match[2])
    if values != {"enabled": 1, "lost": 0, "backlog": 0}:
        raise BootError("audit is disabled, lost records, or has a pending backlog")
    return values


def verify(args: argparse.Namespace) -> dict[str, object]:
    validate_inputs(args)
    if os.geteuid() != 0:
        raise BootError("running boot gate requires root")
    cert_command = [sys.executable, str(ROOT / "scripts/verify-physical-secureboot.py")]
    for name in ("pk", "kek", "db"):
        cert_command += [f"--{name}-cert", str(getattr(args, f"{name}_cert")),
                         f"--{name}-sha256", getattr(args, f"{name}_sha256")]
    run(cert_command, "active firmware certificate gate")
    if os.uname().release != args.release:
        raise BootError("running kernel release differs from the independent record")
    if read_proc(Path("/proc/1/comm"), 128).strip() != b"init":
        raise BootError("OpenRC init is not PID 1")
    check_cmdline(read_proc(Path("/proc/cmdline"), 16384),
                  args.luks_uuid, args.root_uuid, args.root_fs, args.root_subvol)
    config_hash = check_config(read_proc(Path("/proc/config.gz"), MAX_CONFIG_GZ),
                               args.config_sha256, args.root_fs)
    if b"[confidentiality]" not in read_proc(Path("/sys/kernel/security/lockdown"), 4096):
        raise BootError("kernel confidentiality lockdown is not active")
    if run(["getenforce"], "SELinux mode") != "Enforcing":
        raise BootError("SELinux is not Enforcing")
    if not re.fullmatch(r"sysadm_u:sysadm_r:sysadm_t(?::.*)?",
                        run(["id", "-Z"], "administrator SELinux context")):
        raise BootError("running boot gate is not executing as confined sysadm_t")
    sestatus = run(["sestatus"], "SELinux policy status")
    if len(re.findall(r"^Loaded policy name:\s+strict$", sestatus, re.MULTILINE)) != 1:
        raise BootError("loaded SELinux policy is not strict")
    audit = check_audit(run(["auditctl", "-s"], "audit status"))
    mount_command = ["findmnt", "--json", "--mountpoint", "/", "--output",
                     "TARGET,SOURCE,FSTYPE,FSROOT,OPTIONS"]
    mount_before = run(mount_command, "root mount")
    source = parse_mount(mount_before, args.root_fs, args.root_subvol)
    chain_before = check_chain(args, source)
    check_crypt_status(run(["cryptsetup", "status", "cryptroot"], "cryptroot status"),
                       args.luks_device, args.luks_uuid)
    if run(["blkid", "-s", "UUID", "-o", "value", "/dev/mapper/cryptroot"],
           "root filesystem UUID") != args.root_uuid:
        raise BootError("root filesystem UUID differs from the independent record")
    mount_after = run(mount_command, "root mount recheck")
    if json.loads(mount_after) != json.loads(mount_before):
        raise BootError("running root mount changed during verification")
    if check_chain(args, parse_mount(mount_after, args.root_fs,
                                     args.root_subvol)) != chain_before:
        raise BootError("LUKS/root device chain changed during verification")
    return {"release": args.release, "luks_uuid": args.luks_uuid,
            "root_uuid": args.root_uuid, "root_fs": args.root_fs,
            "root_subvol": args.root_subvol or "", "config_sha256": config_hash,
            "secureboot": "exact-pk-kek-db", "selinux": "strict-enforcing",
            "audit": audit, "root_mapper": "cryptroot",
            "luks_device": str(args.luks_device)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", required=True)
    parser.add_argument("--luks-uuid", required=True)
    parser.add_argument("--root-uuid", required=True)
    parser.add_argument("--root-fs", choices=("ext4", "btrfs"), required=True)
    parser.add_argument("--root-subvol")
    parser.add_argument("--luks-device", type=Path, required=True,
                        help="independently inventoried /dev/disk/by-id/ LUKS partition")
    parser.add_argument("--config-sha256", required=True,
                        help="independently reviewed decompressed running kernel config SHA-256")
    for name in ("pk", "kek", "db"):
        parser.add_argument(f"--{name}-cert", type=Path, required=True)
        parser.add_argument(f"--{name}-sha256", required=True)
    args = parser.parse_args()
    try:
        report = verify(args)
    except (BootError, OSError, ValueError, KeyError, TypeError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
