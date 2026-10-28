#!/usr/bin/env python3
"""Read-only binding of two pinned UKIs to one physical ESP and UEFI A/B entries."""

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mount_isolation import MountIsolationError, check_exclusive_readonly_mount


UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z")
SHA256 = re.compile(r"[0-9a-f]{64}\Z")
BOOT_ID = re.compile(r"[0-9A-Fa-f]{4}\Z")
ESP_TYPE = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b"
MAX_UKI = 512 * 1024 * 1024
SEED_SIZE = 32


class EspError(Exception):
    """The reviewed UKIs, ESP and UEFI boot paths do not agree."""


def run(command: list[str]) -> str:
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode:
        raise EspError(f"{' '.join(command[:2])} failed: {(result.stderr or result.stdout).strip()[-400:]}")
    return result.stdout.strip()


def block_id(path: Path) -> tuple[int, int]:
    info = path.stat()
    if not stat.S_ISBLK(info.st_mode):
        raise EspError(f"not a block device: {path}")
    return os.major(info.st_rdev), os.minor(info.st_rdev)


def partition_geometry(identity: tuple[int, int], partuuid: str,
                       sys_root: Path = Path("/sys")) -> tuple[int, int]:
    """Bind the GPT signature to one visible partition and its LBA range."""
    matches = []
    for entry in (sys_root / "class/block").iterdir():
        values = [line[9:] for line in (entry / "uevent").read_text().splitlines()
                  if line.startswith("PARTUUID=")]
        if len(values) > 1:
            raise EspError(f"duplicate PARTUUID field in sysfs: {entry}")
        if values and values[0].lower() == partuuid:
            device = (entry / "dev").read_text().strip()
            if not re.fullmatch(r"[0-9]+:[0-9]+", device):
                raise EspError(f"malformed sysfs block identity: {entry}")
            matches.append(tuple(int(item) for item in device.split(":")))
    if matches != [identity]:
        raise EspError("ESP PARTUUID is absent, duplicated, or belongs to another partition")

    partition = (sys_root / f"dev/block/{identity[0]}:{identity[1]}").resolve(strict=True)
    if not (partition / "partition").is_file():
        raise EspError("reviewed ESP block device is not a partition")

    def number(path: Path) -> int:
        value = path.read_text().strip()
        if not re.fullmatch(r"[0-9]{1,20}", value):
            raise EspError(f"invalid partition geometry: {path}")
        return int(value)

    start = number(partition / "start")
    size = number(partition / "size")
    logical = number(partition.parent / "queue/logical_block_size")
    if (not start or not size or logical < 512 or logical % 512 or
            start * 512 % logical or size * 512 % logical):
        raise EspError("ESP partition geometry is not aligned to logical blocks")
    return start * 512 // logical, size * 512 // logical


def mount_record(esp: Path) -> dict:
    try:
        records = json.loads(run(["findmnt", "--json", "--mountpoint", str(esp),
                                  "--output", "TARGET,SOURCE,FSTYPE,FSROOT,OPTIONS"]))["filesystems"]
    except (ValueError, KeyError, TypeError) as error:
        raise EspError("malformed ESP mount lookup") from error
    if not isinstance(records, list) or len(records) != 1 or not isinstance(records[0], dict):
        raise EspError("expected exactly one ESP mount")
    return records[0]


def check_topology(esp: Path, device: Path, partuuid: str) -> tuple:
    if not esp.is_absolute() or esp.is_symlink() or not esp.is_dir() or esp.resolve() != esp:
        raise EspError("ESP must be an absolute, real mountpoint")
    if device.parent != Path("/dev/disk/by-id") or device.name in (".", ".."):
        raise EspError("ESP device must use one direct /dev/disk/by-id/ path")
    record = mount_record(esp)
    if (record.get("target") != str(esp) or record.get("fstype") != "vfat" or
            record.get("fsroot") != "/"):
        raise EspError("ESP mount target, filesystem or root differs")
    options = record.get("options")
    if not isinstance(options, str) or "ro" not in options.split(","):
        raise EspError("ESP must be mounted read-only during postcopy verification")
    source = record.get("source")
    if not isinstance(source, str) or not source.startswith("/dev/") or "[" in source:
        raise EspError("ESP mount source is not one block partition")
    identity = block_id(device)
    if block_id(Path(source)) != identity:
        raise EspError("mounted ESP is not the reviewed by-id partition")
    if block_id(Path("/dev/disk/by-partuuid") / partuuid) != identity:
        raise EspError("ESP PARTUUID alias is not the reviewed partition")
    fields = run(["lsblk", "--nodeps", "--noheadings", "--raw", "--output",
                  "PARTTYPE,PARTN", str(device)]).split()
    if len(fields) != 2 or fields[0].lower() != ESP_TYPE or not fields[1].isdigit():
        raise EspError("partition is not a GPT EFI System Partition")
    geometry = partition_geometry(identity, partuuid)
    return record, identity, fields[1], geometry, check_exclusive_readonly_mount(esp, "vfat")


def file_sha256(path: Path) -> str:
    if path.is_symlink():
        raise EspError(f"linked UKI path: {path}")
    digest = hashlib.sha256()
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        before = os.fstat(fd)
        if (not stat.S_ISREG(before.st_mode) or not 0 < before.st_size <= MAX_UKI or
                before.st_uid != 0 or before.st_mode & 0o077):
            raise EspError(f"unsafe or oversized ESP UKI: {path}")
        length = 0
        while block := os.read(fd, 1024 * 1024):
            length += len(block)
            if length > MAX_UKI:
                raise EspError(f"ESP UKI exceeds size limit: {path}")
            digest.update(block)
        after = os.fstat(fd)
        def identity(info):
            return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
        if identity(before) != identity(after) or length != before.st_size:
            raise EspError(f"ESP UKI changed during inspection: {path}")
    finally:
        os.close(fd)
    return digest.hexdigest()


def check_inventory(esp: Path, owner_uid: int = 0) -> None:
    """Reject EFI loaders and stub companions outside the reviewed direct-UKI layout."""
    def directory(relative: str, required: dict[str, str],
                  optional: dict[str, str] | None = None) -> None:
        optional = optional or {}
        path = esp / relative
        info = path.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != owner_uid or
                info.st_mode & 0o077):
            raise EspError(f"unsafe ESP directory: {path}")
        entries = []
        with os.scandir(path) as stream:
            for entry in stream:
                entries.append(entry)
                if len(entries) > len(required) + len(optional):
                    raise EspError(f"unexpected ESP entry in {path}")
        names = [entry.name for entry in entries]
        allowed = required | optional
        if (len(names) != len(set(names)) or not required.keys() <= set(names) or
                set(names) - allowed.keys()):
            raise EspError(f"unexpected or missing ESP entry in {path}")
        for entry in entries:
            kind = allowed[entry.name]
            metadata = entry.stat(follow_symlinks=False)
            if (metadata.st_uid != owner_uid or metadata.st_mode & 0o077 or
                    (kind == "dir" and not stat.S_ISDIR(metadata.st_mode)) or
                    (kind == "file" and not stat.S_ISREG(metadata.st_mode))):
                raise EspError(f"unsafe ESP entry: {entry.path}")
            if (entry.name in ("random-seed", "boot-secret-mixin") and
                    metadata.st_size != SEED_SIZE):
                raise EspError(f"unexpected ESP seed size: {entry.path}")

    directory(".", {"EFI": "dir"}, {"loader": "dir"})
    directory("EFI", {"Gentoo": "dir", "BOOT": "dir"})
    directory("EFI/Gentoo", {"A.efi": "file", "B.efi": "file"})
    directory("EFI/BOOT", {"BOOTX64.EFI": "file"})
    if (esp / "loader").exists():
        directory("loader", {}, {"random-seed": "file", "boot-secret-mixin": "file"})


def check_boot_state(state: str, partuuid: str, partition: str,
                     geometry: tuple[int, int], known_slot: str,
                     known_id: str, candidate_id: str) -> None:
    def one(pattern: str, label: str) -> str:
        matches = re.findall(pattern, state, re.MULTILINE | re.IGNORECASE)
        if len(matches) != 1:
            raise EspError(f"missing or duplicate {label}")
        return matches[0]

    for label in ("BootCurrent", "BootOrder"):
        if len(re.findall(rf"^{label}:", state,
                          re.MULTILINE | re.IGNORECASE)) != 1:
            raise EspError(f"missing or duplicate {label}")
    if re.search(r"^BootNext:", state, re.MULTILINE | re.IGNORECASE):
        raise EspError("pending BootNext must be cleared before verification")
    current = one(r"^BootCurrent: ([0-9a-f]{4})$", "BootCurrent").upper()
    order = one(r"^BootOrder: ([0-9a-f]{4}(?:,[0-9a-f]{4})*)$", "BootOrder")
    ids = [item.upper() for item in order.split(",")]
    if (current != known_id or ids[0] != known_id or
            ids.count(known_id) != 1 or ids.count(candidate_id) != 1 or
            len(ids) != len(set(ids))):
        raise EspError("current/default boot and unique A/B entries differ from reviewed IDs")
    entries = {}
    for line in state.splitlines():
        match = re.fullmatch(r"Boot([0-9A-Fa-f]{4})(\*)?[ \t]+(.+)", line)
        if match:
            boot_id = match[1].upper()
            if boot_id in entries:
                raise EspError(f"duplicate Boot{boot_id} entry")
            entries[boot_id] = (bool(match[2]), match[3])
    for boot_id, slot in ((known_id, known_slot),
                          (candidate_id, "B" if known_slot == "A" else "A")):
        active, body = entries.get(boot_id, (False, ""))
        if not active or len(re.findall(r"HD\(", body, re.IGNORECASE)) != 1:
            raise EspError(f"Boot{boot_id} is inactive or has an ambiguous device path")
        # efibootmgr prints either HD(...)/\\EFI\\... or HD(...)/File(\\EFI\\...).
        path = rf"\\EFI\\Gentoo\\{slot}\.efi"
        match = re.search(r"(?:^|[\s/])HD\((?P<part>[0-9]+),GPT,"
                          r"(?P<uuid>[0-9a-fA-F-]{36}),"
                          r"(?P<start>0x[0-9a-fA-F]{1,16}|[0-9]{1,20}),"
                          r"(?P<size>0x[0-9a-fA-F]{1,16}|[0-9]{1,20})\)/"
                          rf"(?:{path}|File\({path}\))$", body, re.IGNORECASE)
        if (not match or match["part"] != partition or
                not UUID.fullmatch(match["uuid"].lower()) or
                match["uuid"].lower() != partuuid or
                tuple(int(match[field], 16 if match[field].lower().startswith("0x") else 10)
                      for field in ("start", "size")) != geometry):
            raise EspError(f"Boot{boot_id} does not select the reviewed ESP and {slot} slot")


def verify(args: argparse.Namespace) -> None:
    for label in ("known_sha256", "candidate_sha256"):
        if not SHA256.fullmatch(getattr(args, label)):
            raise EspError(f"invalid {label}")
    if args.known_sha256 == args.candidate_sha256:
        raise EspError("known and candidate UKIs must differ")
    if not UUID.fullmatch(args.esp_partuuid):
        raise EspError("invalid ESP PARTUUID")
    if (args.known_slot not in ("A", "B") or not BOOT_ID.fullmatch(args.known_boot_id) or
            not BOOT_ID.fullmatch(args.candidate_boot_id)):
        raise EspError("invalid A/B slot or Boot#### ID")
    known_id, candidate_id = args.known_boot_id.upper(), args.candidate_boot_id.upper()
    if known_id == candidate_id:
        raise EspError("known and candidate boot IDs must differ")
    topology = check_topology(args.esp, args.esp_device, args.esp_partuuid)
    check_inventory(args.esp)
    known = args.esp / "EFI/Gentoo" / f"{args.known_slot}.efi"
    candidate_slot = "B" if args.known_slot == "A" else "A"
    candidate = args.esp / "EFI/Gentoo" / f"{candidate_slot}.efi"
    fallback = args.esp / "EFI/BOOT/BOOTX64.EFI"
    for directory in (known.parent, fallback.parent):
        if directory.is_symlink() or not directory.is_dir():
            raise EspError(f"unsafe ESP directory: {directory}")
    for path, expected in ((known, args.known_sha256),
                           (candidate, args.candidate_sha256),
                           (fallback, args.known_sha256)):
        if file_sha256(path) != expected:
            raise EspError(f"reviewed SHA-256 differs from ESP copy: {path}")
    first_state = run(["efibootmgr", "-v"])
    check_boot_state(first_state, args.esp_partuuid, topology[2], topology[3],
                     args.known_slot, known_id, candidate_id)
    if check_topology(args.esp, args.esp_device, args.esp_partuuid) != topology:
        raise EspError("ESP mount or block identity changed during verification")
    check_inventory(args.esp)
    if run(["efibootmgr", "-v"]) != first_state:
        raise EspError("UEFI boot state changed during verification")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--esp", type=Path, required=True)
    parser.add_argument("--esp-device", type=Path, required=True)
    parser.add_argument("--esp-partuuid", required=True)
    parser.add_argument("--known-slot", required=True, choices=("A", "B"))
    parser.add_argument("--known-boot-id", required=True)
    parser.add_argument("--candidate-boot-id", required=True)
    parser.add_argument("--known-sha256", required=True)
    parser.add_argument("--candidate-sha256", required=True)
    args = parser.parse_args()
    try:
        verify(args)
    except (EspError, MountIsolationError, OSError) as error:
        print(f"ESP/boot-entry gate failed: {error}", file=sys.stderr)
        return 1
    print("ESP/boot-entry gate passed: pinned A/B UKIs, strict ESP inventory, "
          "read-only GPT ESP, and UEFI entries agree")
    return 0


if __name__ == "__main__":
    sys.exit(main())
