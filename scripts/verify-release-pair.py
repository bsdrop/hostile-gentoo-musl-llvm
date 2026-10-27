#!/usr/bin/env python3
"""Bind a signed UKI to one mounted, encrypted Gentoo root release.

The default physical gate checks the read-only mount and its LUKS2 backing
device. --file-only explicitly limits the check to a copied test tree.
"""

import argparse
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mount_isolation import MountIsolationError, check_exclusive_readonly_mount


ROOT = Path(__file__).resolve().parent.parent
RELEASE = re.compile(r"[A-Za-z0-9._+-]+-strict\Z")
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z")
SHA256 = re.compile(r"[0-9a-f]{64}\Z")
SUBVOL = re.compile(r"@[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")


class PairError(Exception):
    """The signed UKI and target root do not form one reviewed release."""


def root_path(root: Path, relative: str) -> Path:
    if Path(relative).is_absolute() or ".." in Path(relative).parts:
        raise PairError("root path must stay relative to the selected tree")
    # A merged-/usr Gentoo root uses these two fixed, in-root links. Resolve
    # only their exact targets; arbitrary symlinks in reviewed paths still fail.
    if relative.startswith("lib/") and (root / "lib").is_symlink():
        if os.readlink(root / "lib") != "usr/lib":
            raise PairError("unexpected merged-/usr lib link")
        for component in (root / "usr", root / "usr/lib"):
            if component.is_symlink():
                raise PairError(f"linked merged-/usr target: {component}")
        path = root / "usr/lib"
        components = Path(relative).parts[1:]
    elif relative == "etc/os-release" and (root / "etc/os-release").is_symlink():
        if os.readlink(root / "etc/os-release") != "../usr/lib/os-release":
            raise PairError("unexpected os-release link")
        for component in (root / "etc", root / "usr", root / "usr/lib",
                          root / "usr/lib/os-release"):
            if component.is_symlink():
                raise PairError(f"linked os-release target: {component}")
        return root / "usr/lib/os-release"
    else:
        path = root
        components = Path(relative).parts
    for component in components:
        path = path / component
        if path.is_symlink():
            raise PairError(f"linked root path: {path}")
    return path


def stable_file(path: Path, limit: int) -> bytes:
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or not 0 < before.st_size <= limit:
            raise PairError(f"{path}: expected a nonempty regular file <= {limit} bytes")
        chunks = []
        length = 0
        while block := os.read(fd, 1024 * 1024):
            length += len(block)
            if length > limit:
                raise PairError(f"{path}: exceeds size limit")
            chunks.append(block)
        after = os.fstat(fd)
        identity = lambda info: (info.st_dev, info.st_ino, info.st_size,
                                 info.st_mtime_ns, info.st_ctime_ns)
        if identity(before) != identity(after) or length != before.st_size:
            raise PairError(f"{path}: changed during inspection")
        return b"".join(chunks)
    finally:
        os.close(fd)


def check_fstab(data: bytes, root_uuid: str, root_fs: str,
                root_subvol: str | None) -> None:
    try:
        lines = data.decode("utf-8").splitlines()
    except UnicodeDecodeError as error:
        raise PairError("root fstab is not UTF-8") from error
    entries = [line.split() for line in lines
               if line.strip() and not line.lstrip().startswith("#")]
    roots = [fields for fields in entries if len(fields) >= 2 and fields[1] == "/"]
    if len(roots) != 1 or len(roots[0]) != 6:
        raise PairError("root fstab needs exactly one six-field / entry")
    source, _, filesystem, raw_options, _, _ = roots[0]
    if source != f"UUID={root_uuid}" or filesystem != root_fs:
        raise PairError("root fstab UUID or filesystem differs from signed UKI")
    options = raw_options.split(",")
    if any(not option for option in options) or len(options) != len(set(options)):
        raise PairError("root fstab has empty or duplicate mount options")
    if root_fs == "btrfs":
        selected = [option for option in options if option.startswith("subvol=")]
        if selected != [f"subvol={root_subvol}"] or any(
                option.startswith("subvolid=") for option in options):
            raise PairError("root fstab subvolume differs from signed UKI")
    elif any(option.startswith(("subvol=", "subvolid=")) for option in options):
        raise PairError("ext4 root fstab contains a Btrfs subvolume option")


def check_selinux(data: bytes) -> None:
    try:
        lines = data.decode("utf-8").splitlines()
    except UnicodeDecodeError as error:
        raise PairError("SELinux config is not UTF-8") from error
    settings = {}
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        key, separator, value = stripped.partition("=")
        if key in ("SELINUX", "SELINUXTYPE"):
            if not separator or key in settings:
                raise PairError(f"duplicate or malformed {key} setting")
            settings[key] = value.strip()
    if settings != {"SELINUX": "enforcing", "SELINUXTYPE": "strict"}:
        raise PairError("target root does not select enforcing strict SELinux")


def run(command: list[str], label: str) -> str:
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode:
        raise PairError(f"{label} failed: {(result.stderr or result.stdout).strip()[-500:]}")
    return result.stdout.strip()


def mount_record(root: Path) -> dict[str, str]:
    output = run(["findmnt", "--json", "--mountpoint", str(root),
                  "--output", "TARGET,SOURCE,FSTYPE,FSROOT,OPTIONS"],
                 "exact root mount lookup")
    try:
        records = json.loads(output)["filesystems"]
    except (KeyError, TypeError) as error:
        raise PairError("findmnt returned malformed mount JSON") from error
    if not isinstance(records, list) or len(records) != 1 or not isinstance(records[0], dict):
        raise PairError("expected exactly one root mount")
    return records[0]


def check_no_submounts(root: Path) -> None:
    output = run(["findmnt", "--json", "--mountpoint", str(root),
                  "--submounts", "--output", "TARGET"],
                 "target root submount lookup")
    try:
        records = json.loads(output)["filesystems"]
    except (ValueError, KeyError, TypeError) as error:
        raise PairError("findmnt returned malformed submount JSON") from error
    if (not isinstance(records, list) or len(records) != 1 or
            not isinstance(records[0], dict) or records[0].get("target") != str(root) or
            "children" in records[0]):
        raise PairError("target root contains nested mounts or an ambiguous mount tree")


def check_mount_record(record: dict[str, str], root: Path, root_fs: str,
                       root_subvol: str | None, *, require_ro: bool = True) -> Path:
    expected_root = "/" if root_fs == "ext4" else f"/{root_subvol}"
    if (record.get("target") != str(root) or record.get("fstype") != root_fs or
            record.get("fsroot") != expected_root):
        raise PairError("mount target, filesystem or selected root subvolume differs")
    options = record.get("options")
    if not isinstance(options, str) or (require_ro and "ro" not in options.split(",")):
        raise PairError("target root must be mounted read-only during verification")
    source = record.get("source")
    if not isinstance(source, str):
        raise PairError("findmnt did not identify the source device")
    device = source.split("[", 1)[0]
    if not device.startswith("/dev/") or ("[" in source and
                                            not source.endswith(f"[{expected_root}]")):
        raise PairError("mount source is not the selected block-device root")
    return Path(device)


def block_id(path: Path, label: str) -> tuple[int, int]:
    info = path.stat()
    if not stat.S_ISBLK(info.st_mode):
        raise PairError(f"{label} is not a block device: {path}")
    return os.major(info.st_rdev), os.minor(info.st_rdev)


def check_dm_uuid(name: str, value: str, luks_uuid: str) -> None:
    expected = f"CRYPT-LUKS2-{luks_uuid.replace('-', '')}-{name}"
    if value != expected:
        raise PairError("active device-mapper UUID is not the reviewed LUKS2 volume")


def check_device_chain(args: argparse.Namespace, mount_source: Path) -> tuple[int, int]:
    mapper = args.mapper_device
    luks = args.luks_device
    if mapper.parent != Path("/dev/mapper") or not re.fullmatch(r"[A-Za-z0-9._+-]+", mapper.name):
        raise PairError("mapper device must be one direct /dev/mapper/NAME path")
    if luks.parent != Path("/dev/disk/by-id") or luks.name in (".", ".."):
        raise PairError("LUKS backing device must use one direct /dev/disk/by-id/ path")
    mapper_id = block_id(mapper, "root mapper")
    luks_id = block_id(luks, "LUKS backing device")
    if block_id(mount_source, "mount source") != mapper_id:
        raise PairError("root mount is not sourced from the reviewed LUKS mapper")
    dm = Path(f"/sys/dev/block/{mapper_id[0]}:{mapper_id[1]}")
    name = (dm / "dm/name").read_text().strip()
    value = (dm / "dm/uuid").read_text().strip()
    if name != mapper.name:
        raise PairError("device-mapper name differs from the reviewed mapper")
    check_dm_uuid(name, value, args.luks_uuid)
    slaves = list((dm / "slaves").iterdir())
    if len(slaves) != 1:
        raise PairError("LUKS mapper does not have one reviewed backing device")
    if (slaves[0] / "dev").read_text().strip() != f"{luks_id[0]}:{luks_id[1]}":
        raise PairError("LUKS mapper is backed by a different physical device")
    if block_id(Path("/dev/disk/by-uuid") / args.luks_uuid, "LUKS UUID alias") != luks_id:
        raise PairError("LUKS UUID alias differs from the reviewed backing device")
    if block_id(Path("/dev/disk/by-uuid") / args.root_uuid, "root UUID alias") != mapper_id:
        raise PairError("root filesystem UUID alias differs from the reviewed mapper")
    if args.root_fs == "btrfs":
        devices = list((Path("/sys/fs/btrfs") / args.root_uuid / "devices").iterdir())
        if len(devices) != 1 or devices[0].name != mapper.resolve().name:
            raise PairError("Btrfs root spans an unreviewed or different device")
    return mapper_id


def check_topology(args: argparse.Namespace) -> tuple[dict[str, str], tuple[int, int], tuple]:
    root = args.root_tree
    if (not root.is_absolute() or root.is_symlink() or not root.is_dir() or
            root.resolve() != root):
        raise PairError("physical root tree must be an absolute, real mountpoint")
    record = mount_record(root)
    check_no_submounts(root)
    source = check_mount_record(record, root, args.root_fs, args.root_subvol)
    return (record, check_device_chain(args, source),
            check_exclusive_readonly_mount(root, args.root_fs))


def check_root(args: argparse.Namespace, release: str) -> bool:
    root = args.root_tree
    if not root.is_dir() or root.is_symlink():
        raise PairError("root tree must be a real directory")
    export = args.export_dir
    if not export.is_dir() or export.is_symlink():
        raise PairError("UKI export must be a real directory")
    check_fstab(stable_file(root_path(root, "etc/fstab"), 64 * 1024),
                args.root_uuid, args.root_fs, args.root_subvol)
    check_selinux(stable_file(root_path(root, "etc/selinux/config"), 16 * 1024))
    pairs = ((f"root/secure-boot/vmlinuz-{release}", "kernel", 64 * 1024 * 1024),
             (f"root/secure-boot/config-{release}", "kernel.config", 2 * 1024 * 1024),
             ("etc/os-release", "os-release", 16 * 1024))
    for in_root, exported, limit in pairs:
        if stable_file(root_path(root, in_root), limit) != stable_file(export / exported, limit):
            raise PairError(f"target root {in_root} differs from signed UKI export")
    release_dir = root_path(root, f"lib/modules/{release}")
    if not release_dir.is_dir():
        raise PairError("target root lacks the signed UKI's module release")
    config = stable_file(export / "kernel.config", 2 * 1024 * 1024)
    config_lines = set(config.splitlines())
    if (b"CONFIG_MODULES=y" in config_lines and
            b"# CONFIG_MODULES is not set" in config_lines):
        raise PairError("kernel config contains conflicting module modes")
    if b"CONFIG_MODULES=y" in config_lines:
        for required in (b"CONFIG_MODULE_SIG=y", b"CONFIG_MODULE_SIG_ALL=y",
                         b"CONFIG_MODULE_SIG_FORCE=y", b"CONFIG_MODULE_SIG_SHA256=y"):
            if required not in config_lines:
                raise PairError(f"kernel permits unsigned module extension: {required.decode()}")
        if not args.module_path_allowlist or not args.build_cert_sha256:
            raise PairError("modular release needs exact module paths and independent build cert pin")
        certificate = root_path(root, f"lib/modules/{release}/gentooshit-build.x509")
        command = [sys.executable, str(ROOT / "scripts/verify-module-signatures.py"),
                   release, str(certificate), "--root", str(root),
                   "--allowlist", str(args.module_path_allowlist),
                   "--build-cert-sha256", args.build_cert_sha256]
        if args.external_allowlist or args.external_certificate or args.external_cert_sha256:
            if not (args.external_allowlist and args.external_certificate and
                    args.external_cert_sha256):
                raise PairError("external module signer needs both path list and certificate pin")
            command.extend(("--external-allowlist", str(args.external_allowlist),
                            "--external-certificate", str(args.external_certificate),
                            "--external-cert-sha256", args.external_cert_sha256))
        run(command, "whole-release module signature/index gate")
        return True
    if b"# CONFIG_MODULES is not set" not in config_lines:
        raise PairError("kernel module mode is ambiguous")
    if any((args.module_path_allowlist, args.build_cert_sha256, args.external_allowlist,
            args.external_certificate, args.external_cert_sha256)):
        raise PairError("module-free release must not supply a module signer or allowlist")
    if any(path.is_symlink() or re.search(r"\.ko(?:\.|$)", path.name)
           for path in release_dir.rglob("*")):
        raise PairError("module-free release contains a linked or loadable module")
    return False


def verify(args: argparse.Namespace) -> dict[str, str]:
    db_der_pin = getattr(args, "db_cert_der_sha256", None)
    kernel_pin = getattr(args, "kernel_sha256", None)
    initrd_pin = getattr(args, "initrd_sha256", None)
    if (not RELEASE.fullmatch(args.release) or not SHA256.fullmatch(args.uki_sha256)
            or not SHA256.fullmatch(args.db_cert_sha256) or
            (db_der_pin is not None and not SHA256.fullmatch(db_der_pin)) or
            (kernel_pin is not None and not SHA256.fullmatch(kernel_pin)) or
            (initrd_pin is not None and not SHA256.fullmatch(initrd_pin)) or
            not UUID.fullmatch(args.luks_uuid) or not UUID.fullmatch(args.root_uuid)):
        raise PairError("release, digest or UUID input is malformed")
    if args.root_fs == "btrfs":
        if (not args.root_subvol or
                (args.root_subvol != "@" and not SUBVOL.fullmatch(args.root_subvol)) or
                args.root_subvol in ("@home", "@swap", "@snapshots")):
            raise PairError("expected Btrfs root slot is missing or reserved")
    elif args.root_subvol is not None:
        raise PairError("ext4 root must not name a Btrfs subvolume")
    if args.file_only:
        if args.mapper_device or args.luks_device:
            raise PairError("file-only inspection must not claim physical device inputs")
        topology = None
    else:
        if not args.mapper_device or not args.luks_device:
            raise PairError("physical verification needs both mapper and stable LUKS device paths")
        if kernel_pin is None or initrd_pin is None:
            raise PairError("physical verification needs independent kernel and initrd SHA-256 pins")
        topology = check_topology(args)
    export = args.export_dir
    release_data = stable_file(export / "uname", 128)
    if release_data not in (args.release.encode(), (args.release + "\n").encode()):
        raise PairError("UKI export release differs from expected root release")
    uki_command = [sys.executable, str(ROOT / "scripts/verify-signed-uki.py"),
                   "--uki", str(args.uki), "--uki-sha256", args.uki_sha256,
                   "--cert", str(args.db_cert), "--cert-sha256", args.db_cert_sha256,
                   "--kernel", str(export / "kernel"),
                   "--config", str(export / "kernel.config"),
                   "--initrd", str(export / "initramfs.img"),
                   "--cmdline", str(export / "boot.cmdline"),
                   "--os-release", str(export / "os-release"),
                   "--uname-file", str(export / "uname"),
                   "--luks-uuid", args.luks_uuid, "--root-uuid", args.root_uuid,
                   "--root-fs", args.root_fs]
    if db_der_pin is not None:
        uki_command.extend(("--cert-der-sha256", db_der_pin))
    if kernel_pin is not None:
        uki_command.extend(("--kernel-sha256", kernel_pin))
    if initrd_pin is not None:
        uki_command.extend(("--initrd-sha256", initrd_pin))
    if args.root_subvol:
        uki_command.extend(("--root-subvol", args.root_subvol))
    report = json.loads(run(uki_command, "signed UKI gate"))
    if report.get("release") != args.release:
        raise PairError("verified UKI release differs from root release")
    modular = check_root(args, args.release)
    if topology is not None and check_topology(args) != topology:
        raise PairError("root mount or LUKS device changed during verification")
    return {"release": args.release, "uki_sha256": report["uki_sha256"],
            "db_cert_der_sha256": report["db_cert_der_sha256"],
            "root_uuid": args.root_uuid, "root_subvol": args.root_subvol or "",
            "modules": "signed" if modular else "disabled",
            "topology": "mounted-luks2-ro" if topology is not None else "file-only"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--uki", type=Path, required=True)
    parser.add_argument("--uki-sha256", required=True)
    parser.add_argument("--db-cert", type=Path, required=True)
    parser.add_argument("--db-cert-sha256", required=True, help="SHA-256 of PEM file bytes")
    parser.add_argument("--db-cert-der-sha256",
                        help="independent DER SHA-256 shared with the enrolled firmware db gate")
    parser.add_argument("--initrd-sha256",
                        help="independent compressed initrd SHA-256 required in physical mode")
    parser.add_argument("--kernel-sha256",
                        help="independent bzImage SHA-256 required in physical mode")
    parser.add_argument("--export-dir", type=Path, required=True)
    parser.add_argument("--root-tree", type=Path, required=True)
    parser.add_argument("--file-only", action="store_true",
                        help="explicitly inspect a copied tree without mount or LUKS proof")
    parser.add_argument("--mapper-device", type=Path,
                        help="active /dev/mapper/NAME of the mounted target")
    parser.add_argument("--luks-device", type=Path,
                        help="stable /dev/disk/by-id/ path to its LUKS2 backing device")
    parser.add_argument("--release", required=True, help="independently reviewed kernel release")
    parser.add_argument("--luks-uuid", required=True)
    parser.add_argument("--root-uuid", required=True)
    parser.add_argument("--root-fs", choices=("ext4", "btrfs"), required=True)
    parser.add_argument("--root-subvol")
    parser.add_argument("--module-path-allowlist", type=Path,
                        help="exact installed in-tree .ko paths, distinct from Kconfig symbols")
    parser.add_argument("--build-cert-sha256", help="independent SHA-256 of build certificate bytes")
    parser.add_argument("--external-allowlist", type=Path)
    parser.add_argument("--external-certificate", type=Path)
    parser.add_argument("--external-cert-sha256")
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args), sort_keys=True))
    except (PairError, MountIsolationError, OSError, ValueError, UnicodeError,
            json.JSONDecodeError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
