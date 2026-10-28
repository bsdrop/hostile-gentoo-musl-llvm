#!/usr/bin/env python3
"""Read-only postboot gate for a signed physical-file-v1 service root.

Use independent manifest, firmware, command-line, kernel and module pins.
This checks the live dm-verity/LUKS chain and separate encrypted state; it
does not authorize a physical A/B promotion without the offline gates.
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
import zlib
from pathlib import Path


HERE = Path(__file__).resolve().parent
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z")
HEX = re.compile(r"[0-9a-f]{64}\Z")
LOOP = re.compile(r"/dev/loop[0-9]+\Z")
MAPPING = "gentooshit-physical-verified-root"
STORE = Path("/run/gentooshit-physical-verity-store")
STATE = Path("/mnt/gentooshit-state")
EXPECTED_FSTAB = (
    "/dev/mapper/gentooshit-physical-verified-root / ext4 ro,noload 0 0",
    "/mnt/gentooshit-state/var /var none bind,noauto,nosuid,nodev,noexec 0 0",
    "/mnt/gentooshit-state/home /home none bind,noauto,nosuid,nodev,noexec 0 0",
    "tmpfs /tmp tmpfs noauto,nosuid,nodev,noexec,mode=1777 0 0",
)
ORIGINAL_A_MANIFEST_SHA256 = "ba5145e7b5d3a23897a998aabdae3fd21ac6969dac6a3715029bcb9e010912b3"
ORIGINAL_ROOT_HASH = "e35b193c9e0ec37b100f2634da56b717a591057f159eff032628b116a4656e3c"
FORCEOFF_MANIFEST_SHA256 = {
    "A": "8bebe206b93fa50d011fb718daf29afc887dcf580fd31463aa8850b866941d28",
    "B": "586b20801493c61818184c535f21f03184feed33751051e0b0060d76d12ce240",
}
FORCEOFF_ROOT_HASH = "c34c00895e3bd0e0ed3434e3ecef14d726ace4c7b7a975b0bda853cdca62318a"
WATCHDOG_B_MANIFEST_SHA256 = "6b04036dc03379c5d4253fb820e78ca62ad030252178472d0877a2c012d71e34"
WATCHDOG_B_ROOT_HASH = "0f8a797434afd3c917c5b3671959dd9e112f3dc839037a5195c8a2fa311223e6"
WATCHDOG_B_RELEASE = "7.3.0-gentoo-u20261028PAMD4HVZCWDT-strict"
WATCHDOG_B_CONFIG_SHA256 = "3fd2edfbf8611a39e6bd23f679f36a55e591ff73a9d91c32f878d159628dc547"
WATCHDOG_B_CERT_SHA256 = "f8549ac0fb2d62d2724c8e53536e9042ffa26fbdeb434ab4b2af4bfbbe0a8526"


class LiveError(Exception):
    """The live verified-root service differs from independent inventory."""


def module(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    if spec is None or spec.loader is None:
        raise LiveError(f"required local verifier is absent: {filename}")
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


CANDIDATE = module("physical_candidate", "verify-physical-verity-candidate.py")
COMMON = module("normal_running_gate", "verify-physical-running-boot.py")
ESP = module("physical_esp_gate", "verify-physical-esp-slot.py")


def run(argv: list[str], label: str, timeout: int = 30) -> str:
    try:
        result = subprocess.run(argv, capture_output=True, text=True,
                                check=False, timeout=timeout)
    except subprocess.TimeoutExpired as error:
        raise LiveError(f"{label} timed out") from error
    if len(result.stdout) > 65536 or len(result.stderr) > 65536:
        raise LiveError(f"{label} produced excessive output")
    if result.returncode:
        raise LiveError(f"{label} failed: {(result.stderr or result.stdout).strip()[-300:]}")
    return result.stdout.strip()


def regular_bytes(path: Path, limit: int) -> bytes:
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        before = os.fstat(fd)
        if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or
                not 0 < before.st_size <= limit):
            raise LiveError(f"unsafe or oversized reference file: {path}")
        data = os.read(fd, limit + 1)
        after = os.fstat(fd)
        identity = lambda info: (info.st_dev, info.st_ino, info.st_size,
                                 info.st_mtime_ns, info.st_ctime_ns)
        if len(data) != before.st_size or identity(before) != identity(after):
            raise LiveError(f"reference file changed while reading: {path}")
        return data
    finally:
        os.close(fd)


def mount_record(path: Path) -> dict:
    try:
        records = json.loads(run(
            ["findmnt", "--json", "--mountpoint", str(path),
             "--output", "TARGET,SOURCE,FSTYPE,FSROOT,OPTIONS"],
            f"mount lookup {path}"))["filesystems"]
    except (ValueError, KeyError, TypeError) as error:
        raise LiveError(f"malformed mount inventory for {path}") from error
    if not isinstance(records, list) or len(records) != 1 or not isinstance(records[0], dict):
        raise LiveError(f"expected one mount at {path}")
    return records[0]


def check_mount(record: dict, path: Path, fstype: str, source: str,
                fsroot: str, flags: set[str]) -> None:
    options = record.get("options")
    raw_source = record.get("source")
    if (record.get("target") != str(path) or record.get("fstype") != fstype or
            record.get("fsroot") != fsroot or not isinstance(raw_source, str) or
            raw_source.split("[", 1)[0] != source or
            ("[" in raw_source and not raw_source.endswith(f"[{fsroot}]")) or
            not isinstance(options, str) or not flags <= set(options.split(","))):
        raise LiveError(f"running mount differs from the reviewed {path} layout")


def verity_fields(text: str, manifest: dict,
                  data_path: Path | None = None,
                  hash_path: Path | None = None) -> tuple[Path, Path]:
    wanted = {"type": "VERITY", "status": "verified", "mode": "readonly",
              "hash name": "sha256", "root hash": manifest["root_hash"],
              "hash type": "1", "data block": "4096", "hash block": "4096",
              "hash offset": "0", "salt": manifest["salt"]}
    fields: dict[str, str] = {}
    for line in text.splitlines():
        match = re.fullmatch(r"\s*([A-Za-z ]+):\s*(\S+)(?:\s+.*)?", line)
        if match:
            name = match[1].strip().lower()
            if name in fields:
                raise LiveError(f"duplicate dm-verity status field: {name}")
            fields[name] = match[2]
    if any(fields.get(name) != value for name, value in wanted.items()):
        raise LiveError("live dm-verity status or root hash differs from the signed manifest")
    data, tree = fields.get("data device", ""), fields.get("hash device", "")
    if not LOOP.fullmatch(data) or not LOOP.fullmatch(tree) or data == tree:
        raise LiveError("dm-verity data/hash devices are not distinct read-only loops")
    if (data_path is not None and fields.get("data loop") != str(data_path) or
            hash_path is not None and fields.get("hash loop") != str(hash_path)):
        raise LiveError("dm-verity loop files differ from the reviewed slot")
    return Path(data), Path(tree)


def loop_file(loop: Path, expected: Path, size: int, common) -> tuple[int, int]:
    if run(["blockdev", "--getro", str(loop)], "loop read-only status") != "1":
        raise LiveError(f"writable dm-verity loop: {loop}")
    if run(["blockdev", "--getsize64", str(loop)], "loop size") != str(size):
        raise LiveError(f"dm-verity loop size differs: {loop}")
    identity = common.block_id(loop)
    backing = Path(f"/sys/dev/block/{identity[0]}:{identity[1]}/loop/backing_file").read_text().strip()
    if backing != str(expected):
        raise LiveError(f"dm-verity loop backing file differs: {loop}")
    return identity


def validate(args: argparse.Namespace, manifest: dict) -> None:
    slot = getattr(args, "slot", "B")
    watchdog_b = getattr(args, "watchdog_b_trial", False)
    forceoff = getattr(args, "forceoff_service_trial", False)
    if watchdog_b and forceoff:
        raise LiveError("force-off and watchdog B live profiles are exclusive")
    if os.geteuid() != 0:
        raise LiveError("live boot gate requires root")
    for name in ("manifest_sha256", "cmdline_sha256", "config_sha256",
                 "build_cert_sha256", "pk_sha256", "kek_sha256", "db_sha256",
                 "uki_sha256"):
        if not HEX.fullmatch(getattr(args, name)):
            raise LiveError(f"independent {name} pin is malformed")
    for name in ("luks_uuid", "store_uuid", "root_uuid"):
        if not UUID.fullmatch(getattr(args, name)) or manifest[name] != getattr(args, name):
            raise LiveError(f"independent {name} differs from the signed manifest")
    if (slot not in ("A", "B") or manifest["release"] != args.release or
            manifest["slot"] != slot or
            manifest["subvolume"] != f"@physical-service-{slot}"):
        raise LiveError("manifest is not the reviewed physical service slot")
    if watchdog_b:
        if (slot != "B" or args.manifest_sha256 != WATCHDOG_B_MANIFEST_SHA256 or
                manifest["root_hash"] != WATCHDOG_B_ROOT_HASH or
                args.release != WATCHDOG_B_RELEASE or
                args.config_sha256 != WATCHDOG_B_CONFIG_SHA256 or
                args.build_cert_sha256 != WATCHDOG_B_CERT_SHA256):
            raise LiveError("watchdog B differs from its independently reviewed boot, manifest or module pins")
    elif forceoff:
        if (args.manifest_sha256 != FORCEOFF_MANIFEST_SHA256[slot] or
                manifest["root_hash"] != FORCEOFF_ROOT_HASH):
            raise LiveError("force-off service differs from its independently reviewed manifest and root")
    elif slot == "A" and (args.manifest_sha256 != ORIGINAL_A_MANIFEST_SHA256 or
                          manifest["root_hash"] != ORIGINAL_ROOT_HASH):
        raise LiveError("A bootstrap differs from its independently reviewed manifest and root")
    if (args.luks_device.parent != Path("/dev/disk/by-id") or
            not args.luks_device.is_symlink()):
        raise LiveError("LUKS device must be one inventoried by-id symlink")
    if (not UUID.fullmatch(args.esp_partuuid) or
            not re.fullmatch(r"[0-9A-Fa-f]{4}", args.boot_id)):
        raise LiveError("independent ESP PARTUUID or Boot#### pin is malformed")


def check_current_boot_state(state: str, boot_id: str, partuuid: str,
                             partition: str, geometry: tuple[int, int],
                             slot: str = "B") -> None:
    """Require BootCurrent to select this ESP's reviewed slot, without BootNext."""
    if slot not in ("A", "B"):
        raise LiveError("invalid physical service slot")
    if (len(re.findall(r"^BootCurrent:", state, re.MULTILINE | re.IGNORECASE)) != 1 or
            len(re.findall(r"^BootOrder:", state, re.MULTILINE | re.IGNORECASE)) != 1):
        raise LiveError("UEFI BootCurrent or BootOrder field is missing or duplicated")
    current = re.findall(r"^BootCurrent: ([0-9A-Fa-f]{4})$", state, re.MULTILINE)
    order = re.findall(r"^BootOrder: ([0-9A-Fa-f]{4}(?:,[0-9A-Fa-f]{4})*)$",
                       state, re.MULTILINE)
    if len(current) != 1 or len(order) != 1 or re.search(
            r"^BootNext:", state, re.MULTILINE | re.IGNORECASE):
        raise LiveError("UEFI BootCurrent, BootOrder or BootNext differs")
    selected = boot_id.upper()
    ids = [item.upper() for item in order[0].split(",")]
    if current[0].upper() != selected or ids.count(selected) != 1 or len(ids) != len(set(ids)):
        raise LiveError("current UEFI boot ID is absent, duplicated or differs")
    entries = re.findall(r"^Boot([0-9A-Fa-f]{4})(\*)?[ \t]+(.+)$", state, re.MULTILINE)
    selected_entries = [(active, body) for entry_id, active, body in entries
                        if entry_id.upper() == selected]
    if len(selected_entries) != 1 or selected_entries[0][0] != "*":
        raise LiveError("current UEFI boot entry is missing, inactive or duplicated")
    body = selected_entries[0][1]
    if len(re.findall(r"HD\(", body, re.IGNORECASE)) != 1:
        raise LiveError("current UEFI boot entry has no unique GPT partition path")
    path = rf"\\EFI\\Gentoo\\{slot}\.efi"
    match = re.search(r"(?:^|[\s/])HD\((?P<part>[0-9]+),GPT,"
                      r"(?P<uuid>[0-9a-fA-F-]{36}),"
                      r"(?P<start>0x[0-9a-fA-F]{1,16}|[0-9]{1,20}),"
                      r"(?P<size>0x[0-9a-fA-F]{1,16}|[0-9]{1,20})\)/"
                      rf"(?:{path}|File\({path}\))$", body, re.IGNORECASE)
    if (not match or match["part"] != partition or
            match["uuid"].lower() != partuuid or
            tuple(int(match[field], 16 if match[field].lower().startswith("0x") else 10)
                  for field in ("start", "size")) != geometry):
        raise LiveError("BootCurrent does not select the pinned ESP slot and GPT geometry")


def check_esp_boot(args: argparse.Namespace) -> tuple:
    slot = getattr(args, "slot", "B")
    if slot not in ("A", "B"):
        raise LiveError("invalid physical service ESP slot")
    topology = ESP.check_topology(args.esp, args.esp_device, args.esp_partuuid)
    uki = args.esp / "EFI/Gentoo" / f"{slot}.efi"
    for directory in (args.esp / "EFI", uki.parent):
        info = directory.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or
                info.st_mode & 0o077):
            raise LiveError(f"unsafe ESP UKI directory: {directory}")
    if ESP.file_sha256(uki) != args.uki_sha256:
        raise LiveError("selected ESP UKI differs from independent SHA-256 pin")
    state = run(["efibootmgr", "-v"], "current UEFI boot entry")
    check_current_boot_state(state, args.boot_id, args.esp_partuuid,
                             topology[2], topology[3], slot)
    return topology, state


def check_verity_config(compressed: bytes, approved_sha256: str) -> str:
    digest = COMMON.check_config(compressed, approved_sha256, "btrfs")
    resolved = zlib.decompress(compressed, wbits=31)
    for option in (b"CONFIG_DM_VERITY=y\n", b"CONFIG_DM_BUFIO=y\n",
                   b"CONFIG_BLK_DEV_LOOP=y\n", b"CONFIG_EXT4_FS=y\n"):
        if option not in resolved:
            raise LiveError(f"running kernel lacks physical verity facility: {option.decode().strip()}")
    return digest


def check_service_marker(os_release: str, *, forceoff: bool,
                         watchdog: bool = False) -> None:
    if forceoff and watchdog:
        raise LiveError("force-off and watchdog B markers are exclusive")
    value = "B-WDT-20261028" if watchdog else ("B-20261028" if forceoff else "B-20261027")
    expected = f'GENTOOSHIT_PHYSICAL_SERVICE_TRIAL="{value}"'
    markers = [line for line in os_release.splitlines()
               if line.startswith("GENTOOSHIT_PHYSICAL_SERVICE_TRIAL=")]
    if markers != [expected]:
        raise LiveError("running verified root lacks the reviewed content marker")
    if watchdog:
        releases = [line for line in os_release.splitlines()
                    if line.startswith("GENTOOSHIT_VERIFIED_RELEASE=")]
        if releases != ['GENTOOSHIT_VERIFIED_RELEASE="B-wdt-trial-20261028"']:
            raise LiveError("running watchdog B lacks its reviewed release marker")


def check_watchdog_identity(sysfs: Path = Path("/sys"),
                            node: Path = Path("/dev/watchdog0"),
                            node_info: os.stat_result | None = None) -> dict[str, str]:
    """Read identity without opening /dev/watchdog and arming NOWAYOUT."""
    info = node.lstat() if node_info is None else node_info
    if (not stat.S_ISCHR(info.st_mode) or info.st_uid != 0 or
            stat.S_IMODE(info.st_mode) != 0o600):
        raise LiveError("watchdog node is absent or has unsafe metadata")
    dev = (sysfs / "class/watchdog/watchdog0/dev").read_text().strip()
    if dev != f"{os.major(info.st_rdev)}:{os.minor(info.st_rdev)}":
        raise LiveError("watchdog character device differs from sysfs")
    matches = []
    for device in (sysfs / "bus/pci/devices").iterdir():
        if ((device / "vendor").read_text().strip() == "0x8086" and
                (device / "device").read_text().strip() == "0x25ab"):
            matches.append(device.name)
    if len(matches) != 1:
        raise LiveError("QEMU i6300esb PCI watchdog identity differs")
    return {"pci": matches[0], "node": str(node), "dev": dev}


def verify(args: argparse.Namespace) -> dict[str, object]:
    slot_name = getattr(args, "slot", "B")
    candidate = CANDIDATE
    common = COMMON
    try:
        manifest_bytes, _ = candidate.read_manifest(args.manifest)
        manifest = candidate.parse_manifest(manifest_bytes)
    except candidate.CandidateError as error:
        raise LiveError(str(error)) from error
    if hashlib.sha256(manifest_bytes).hexdigest() != args.manifest_sha256:
        raise LiveError("manifest differs from independent SHA-256 pin")
    validate(args, manifest)
    cert_command = [sys.executable, str(HERE / "verify-physical-secureboot.py")]
    for name in ("pk", "kek", "db"):
        cert_command += [f"--{name}-cert", str(getattr(args, f"{name}_cert")),
                         f"--{name}-sha256", getattr(args, f"{name}_sha256")]
    run(cert_command, "live own-key firmware anchors")
    efi_before = check_esp_boot(args)
    if os.uname().release != args.release or common.read_proc(Path("/proc/1/comm"), 128).strip() != b"init":
        raise LiveError("running kernel release or OpenRC PID 1 differs")
    expected_cmdline = regular_bytes(args.cmdline, 16384)
    if hashlib.sha256(expected_cmdline).hexdigest() != args.cmdline_sha256:
        raise LiveError("command-line reference differs from independent SHA-256 pin")
    actual_cmdline = common.read_proc(Path("/proc/cmdline"), 16384)
    if actual_cmdline.removesuffix(b"\n") != expected_cmdline.removesuffix(b"\n"):
        raise LiveError("running command line differs from the signed physical service profile")
    tokens = expected_cmdline.decode("ascii").split()
    for required in (f"rd.luks.uuid={args.luks_uuid}",
                     f"rd.luks.name={args.luks_uuid}=cryptroot",
                     f"root=UUID={args.store_uuid}", "rootfstype=ext4",
                     "rootflags=noload", "ro"):
        if tokens.count(required) != 1:
            raise LiveError(f"signed storage selector differs: {required}")
    config = common.read_proc(Path("/proc/config.gz"), common.MAX_CONFIG_GZ)
    config_hash = check_verity_config(config, args.config_sha256)
    watchdog = check_watchdog_identity() if getattr(args, "watchdog_b_trial", False) else None
    if b"[confidentiality]" not in common.read_proc(Path("/sys/kernel/security/lockdown"), 4096):
        raise LiveError("kernel confidentiality lockdown is not active")
    if run(["getenforce"], "SELinux mode") != "Enforcing" or not re.fullmatch(
            r"sysadm_u:sysadm_r:sysadm_t(?::.*)?", run(["id", "-Z"], "administrator context")):
        raise LiveError("strict confined SELinux enforcement is absent")
    if len(re.findall(r"^Loaded policy name:\s+strict$",
                      run(["sestatus"], "SELinux policy"), re.MULTILINE)) != 1:
        raise LiveError("loaded SELinux policy is not strict")
    audit = common.check_audit(run(["auditctl", "-s"], "audit counters"))

    root = mount_record(Path("/"))
    check_mount(root, Path("/"), "ext4", f"/dev/mapper/{MAPPING}", "/", {"ro", "norecovery"})
    root_id = common.block_id(Path(f"/dev/mapper/{MAPPING}"))
    if common.block_id(Path(root["source"])) != root_id:
        raise LiveError("running root mount differs from the dm-verity mapper")
    dm = Path(f"/sys/dev/block/{root_id[0]}:{root_id[1]}")
    if (dm / "dm/name").read_text().strip() != MAPPING:
        raise LiveError("running root mapper has a different device-mapper name")
    data_path = STORE / manifest["subvolume"] / "root.ext4"
    hash_path = STORE / manifest["subvolume"] / "root.hash"
    status = run(["veritysetup", "status", MAPPING], "dm-verity status")
    data_loop, hash_loop = verity_fields(status, manifest, data_path, hash_path)
    if run(["blockdev", "--getsize64", f"/dev/mapper/{MAPPING}"],
           "dm-verity mapping size") != str(manifest["data_bytes"]):
        raise LiveError("dm-verity mapping does not cover the complete signed data range")
    data_id = loop_file(data_loop, data_path, manifest["data_bytes"], common)
    hash_id = loop_file(hash_loop, hash_path, manifest["hash_bytes"], common)
    slaves = {(item / "dev").read_text().strip() for item in (dm / "slaves").iterdir()}
    if slaves != {f"{data_id[0]}:{data_id[1]}", f"{hash_id[0]}:{hash_id[1]}"}:
        raise LiveError("dm-verity mapper has unreviewed backing devices")
    if (run(["blkid", "-s", "TYPE", "-o", "value", f"/dev/mapper/{MAPPING}"],
            "verified root type") != "ext4" or
            run(["blkid", "-s", "UUID", "-o", "value", f"/dev/mapper/{MAPPING}"],
                "verified root UUID") != args.root_uuid):
        raise LiveError("running verified ext4 root identity differs")

    store = mount_record(STORE)
    check_mount(store, STORE, "btrfs", "/dev/mapper/cryptroot", "/", {"ro", "nosuid", "nodev", "noexec"})
    chain_args = argparse.Namespace(luks_device=args.luks_device,
                                    luks_uuid=args.luks_uuid, root_uuid=args.store_uuid,
                                    root_fs="btrfs")
    chain_before = common.check_chain(chain_args, store["source"])
    common.check_crypt_status(run(["cryptsetup", "status", "cryptroot"], "LUKS status"),
                              args.luks_device, args.luks_uuid)
    if run(["blkid", "-s", "UUID", "-o", "value", "/dev/mapper/cryptroot"],
           "Btrfs store UUID") != args.store_uuid:
        raise LiveError("unlocked Btrfs store UUID differs")
    slot = STORE / manifest["subvolume"]
    if (slot.is_symlink() or not slot.is_dir() or
            (slot.stat().st_uid, stat.S_IMODE(slot.stat().st_mode)) != (0, 0o700) or
            run(["btrfs", "property", "get", "-ts", str(slot), "ro"],
                "sealed Btrfs slot") != "ro=true"):
        raise LiveError("running B slot is not one private read-only subvolume")
    for path, size in ((data_path, manifest["data_bytes"]),
                       (hash_path, manifest["hash_bytes"])):
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_nlink != 1 or
                stat.S_IMODE(info.st_mode) != 0o600 or info.st_size != size):
            raise LiveError(f"signed image or tree metadata differs: {path}")
    tree_sha = run(["sha256sum", str(hash_path)], "complete hash-tree digest", 120).split()[0]
    if tree_sha != manifest["hash_sha256"]:
        raise LiveError("live hash tree differs from the signed manifest")

    state = ((STATE, "btrfs", "/dev/mapper/cryptroot", "/@verity-state-v1"),
             (Path("/var"), "btrfs", "/dev/mapper/cryptroot", "/@verity-state-v1/var"),
             (Path("/home"), "btrfs", "/dev/mapper/cryptroot", "/@verity-state-v1/home"),
             (Path("/var/lib/gentooshit-swap"), "btrfs", "/dev/mapper/cryptroot", "/@swap"),
             (Path("/etc/resolv.conf"), "btrfs", "/dev/mapper/cryptroot",
              "/@verity-state-v1/var/lib/gentooshit-resolver/resolv.conf"),
             (Path("/tmp"), "tmpfs", "tmpfs", "/"))
    mounts = {}
    for target, fstype, source, fsroot in state:
        record = mount_record(target)
        check_mount(record, target, fstype, source, fsroot, {"rw", "nosuid", "nodev", "noexec"})
        mounts[str(target)] = record["source"]
    resolver = STATE / "var/lib/gentooshit-resolver/resolv.conf"
    if (resolver.stat().st_dev, resolver.stat().st_ino) != (
            Path("/etc/resolv.conf").stat().st_dev, Path("/etc/resolv.conf").stat().st_ino):
        raise LiveError("running DNS bind is not the labeled encrypted state file")
    if run(["stat", "-c", "%u:%g:%a:%C", str(resolver)], "resolver metadata") != (
            "0:0:644:system_u:object_r:net_conf_t"):
        raise LiveError("running resolver label or mode differs")
    swaps = common.read_proc(Path("/proc/swaps"), 4096).decode("ascii").splitlines()
    if len(swaps) != 2 or swaps[1].split()[:2] != [
            "/var/lib/gentooshit-swap/swapfile", "file"]:
        raise LiveError("encrypted Btrfs swapfile is absent or an extra swap is active")
    fstab = regular_bytes(Path("/etc/fstab"), 4096).decode("utf-8").splitlines()
    if any(fstab.count(line) != 1 for line in EXPECTED_FSTAB):
        raise LiveError("verified fstab differs from the physical state mount plan")
    os_release = regular_bytes(Path("/usr/lib/os-release"), 4096).decode("utf-8")
    check_service_marker(os_release, forceoff=getattr(args, "forceoff_service_trial", False),
                         watchdog=getattr(args, "watchdog_b_trial", False))
    cert = Path(f"/usr/lib/modules/{args.release}/gentooshit-build.x509")
    if hashlib.sha256(regular_bytes(cert, 16384)).hexdigest() != args.build_cert_sha256:
        raise LiveError("installed module build certificate differs from independent pin")
    run([sys.executable, str(HERE / "verify-module-signatures.py"), args.release,
         str(cert), "--root", "/", "--allowlist", str(args.module_allowlist),
         "--build-cert-sha256", args.build_cert_sha256], "installed module signatures", 90)
    if (mount_record(Path("/")) != root or
            verity_fields(run(["veritysetup", "status", MAPPING], "verity recheck"),
                          manifest, data_path, hash_path) !=
            (data_loop, hash_loop) or common.check_chain(chain_args, mount_record(STORE)["source"]) != chain_before):
        raise LiveError("verified root or encrypted storage chain changed during inspection")
    if check_esp_boot(args) != efi_before:
        raise LiveError("selected ESP, UKI or UEFI boot entry changed during inspection")
    report = {"release": args.release, "slot": slot_name,
            "manifest_sha256": args.manifest_sha256,
            "root_hash": manifest["root_hash"], "root_uuid": args.root_uuid,
            "luks_uuid": args.luks_uuid, "store_uuid": args.store_uuid,
            "root_mapper": MAPPING, "root_mount": root["source"],
            "secureboot": "exact-pk-kek-db", "selinux": "strict-enforcing",
            "audit": audit, "state_mounts": mounts, "modules": "13-signed-in-tree",
            "hash_tree_sha256": tree_sha, "cmdline_sha256": args.cmdline_sha256,
            "config_sha256": config_hash, "boot_id": args.boot_id.upper(),
            "esp_partuuid": args.esp_partuuid, "uki_sha256": args.uki_sha256}
    if watchdog is not None:
        report["watchdog"] = watchdog
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--slot", choices=("A", "B"), default="B")
    generation = parser.add_mutually_exclusive_group()
    generation.add_argument("--forceoff-service-trial", action="store_true",
                            help="pin the new force-off A/B manifests, root hash and service marker")
    generation.add_argument("--watchdog-b-trial", action="store_true",
                            help="pin the QEMU watchdog B manifest, root, kernel and module identities")
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--release", required=True)
    parser.add_argument("--luks-uuid", required=True)
    parser.add_argument("--store-uuid", required=True)
    parser.add_argument("--root-uuid", required=True)
    parser.add_argument("--luks-device", type=Path, required=True)
    parser.add_argument("--esp", type=Path, required=True)
    parser.add_argument("--esp-device", type=Path, required=True)
    parser.add_argument("--esp-partuuid", required=True)
    parser.add_argument("--boot-id", required=True)
    parser.add_argument("--uki-sha256", required=True)
    parser.add_argument("--cmdline", type=Path, required=True)
    parser.add_argument("--cmdline-sha256", required=True)
    parser.add_argument("--config-sha256", required=True)
    parser.add_argument("--build-cert-sha256", required=True)
    parser.add_argument("--module-allowlist", type=Path, required=True)
    for name in ("pk", "kek", "db"):
        parser.add_argument(f"--{name}-cert", type=Path, required=True)
        parser.add_argument(f"--{name}-sha256", required=True)
    args = parser.parse_args()
    try:
        report = verify(args)
    except (LiveError, COMMON.BootError, CANDIDATE.CandidateError,
            ESP.EspError, ESP.MountIsolationError,
            OSError, ValueError, KeyError, TypeError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
