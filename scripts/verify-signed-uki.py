#!/usr/bin/env python3
"""Recheck a normal signed UKI against pinned cert and reviewed inputs.

The exact PE file, certificate and expected inputs are copied from open file
descriptors before running external tools, so those tools inspect one stable
set of bytes. This is a read-only predeployment or postcopy gate.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import ssl
import stat
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
LIMITS = {"uki": 512 * 1024 * 1024, "cert": 16 * 1024,
          "kernel": 64 * 1024 * 1024, "config": 2 * 1024 * 1024,
          "initrd": 384 * 1024 * 1024, "cmdline": 16 * 1024,
          "osrel": 16 * 1024, "uname": 128}
SECTIONS = {"kernel": "linux", "initrd": "initrd", "cmdline": "cmdline",
            "osrel": "osrel", "uname": "uname"}
HEX = re.compile(r"[0-9a-f]{64}\Z")
SINGLE_PEM = re.compile(r"\s*-----BEGIN CERTIFICATE-----\s+([A-Za-z0-9+/=\s]+)"
                        r"-----END CERTIFICATE-----\s*\Z")
RELEASE = re.compile(rb"[A-Za-z0-9._+-]+-strict\n?\Z")
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z")
ROOT_SUBVOL = re.compile(r"@[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
ORIGINAL_A_MANIFEST_SHA256 = "ba5145e7b5d3a23897a998aabdae3fd21ac6969dac6a3715029bcb9e010912b3"
FORCEOFF_A_MANIFEST_SHA256 = "8bebe206b93fa50d011fb718daf29afc887dcf580fd31463aa8850b866941d28"
FORCEOFF_B_MANIFEST_SHA256 = "586b20801493c61818184c535f21f03184feed33751051e0b0060d76d12ce240"
WATCHDOG_B_MANIFEST_SHA256 = "6b04036dc03379c5d4253fb820e78ca62ad030252178472d0877a2c012d71e34"


class UkiError(Exception):
    """The signed UKI or one of its reviewed inputs is invalid."""


def identity(info: os.stat_result) -> tuple[int, int, int, int, int]:
    return (info.st_dev, info.st_ino, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns)


def snapshot(path: Path, target: Path, limit: int, label: str) -> str:
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or not 0 < before.st_size <= limit:
            raise UkiError(f"{label}: expected a nonempty regular file of at most {limit} bytes")
        digest = hashlib.sha256()
        target_fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o600)
        with os.fdopen(target_fd, "wb") as output:
            while block := os.read(fd, 1024 * 1024):
                digest.update(block)
                output.write(block)
                if output.tell() > limit:
                    raise UkiError(f"{label}: exceeds its size limit")
        if identity(before) != identity(os.fstat(fd)) or target.stat().st_size != before.st_size:
            raise UkiError(f"{label}: changed while being copied")
        return digest.hexdigest()
    finally:
        os.close(fd)


def run(command: list[str], label: str) -> str:
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode:
        detail = (result.stderr or result.stdout).strip()[-400:]
        raise UkiError(f"{label} failed: {detail}")
    return result.stdout.strip()


def equal_files(actual: Path, expected: Path, label: str) -> None:
    try:
        with actual.open("rb") as left, expected.open("rb") as right:
            while True:
                a, b = left.read(1024 * 1024), right.read(1024 * 1024)
                if a != b:
                    raise UkiError(f"signed UKI .{label} differs from reviewed input")
                if not a:
                    return
    except FileNotFoundError as error:
        raise UkiError(f"signed UKI lacks .{label} section") from error


def hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while block := source.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def cert_der_sha256(data: bytes) -> str:
    """Identify the one X.509 certificate that must match the enrolled db."""
    try:
        pem = data.decode("ascii")
        if not SINGLE_PEM.fullmatch(pem):
            raise ValueError("expected exactly one PEM X.509 certificate")
        der = ssl.PEM_cert_to_DER_cert(pem)
    except (UnicodeError, ValueError) as error:
        raise UkiError(f"db certificate is not one PEM X.509 certificate: {error}") from error
    if not der:
        raise UkiError("db certificate has an empty DER value")
    return hashlib.sha256(der).hexdigest()


def check_cmdline(data: bytes, expected_luks: str, expected_root: str,
                  root_fs: str, root_subvol: str | None,
                  verified_root_trial: bool = False,
                  physical_verity_probe: bool = False,
                  physical_verity_service_trial: bool = False,
                  physical_verity_a_bootstrap: bool = False) -> None:
    physical_verity = (physical_verity_probe or physical_verity_service_trial or
                       physical_verity_a_bootstrap)
    if not UUID.fullmatch(expected_luks) or not UUID.fullmatch(expected_root):
        raise UkiError("expected LUKS and root UUIDs must be canonical lowercase UUIDs")
    if root_fs not in ("ext4", "btrfs"):
        raise UkiError("expected root filesystem must be ext4 or btrfs")
    if root_fs == "ext4" and root_subvol is not None:
        raise UkiError("ext4 does not have a root subvolume")
    if root_fs == "btrfs" and (root_subvol != "@" and
                               (root_subvol is None or not ROOT_SUBVOL.fullmatch(root_subvol) or
                                root_subvol in ("@home", "@swap", "@snapshots"))):
        raise UkiError("expected Btrfs root subvolume is malformed or reserved")
    if verified_root_trial and (root_fs != "btrfs" or root_subvol != "@restored"):
        raise UkiError("verified-root trial requires the fixed Btrfs image store")
    if physical_verity and (root_fs != "ext4" or root_subvol is not None):
        raise UkiError("physical verity requires a verified ext4 image")
    if b"\0" in data or b"\r" in data or not data.endswith(b"\n") or data.count(b"\n") != 1:
        raise UkiError("kernel command line must be one LF-terminated line without NUL")
    try:
        tokens = data.decode("ascii").split()
    except UnicodeDecodeError as error:
        raise UkiError("kernel command line contains non-ASCII bytes") from error
    if any(token.startswith(("init=", "rd.break", "selinux=", "enforcing=")) or
           token == "rw" for token in tokens):
        raise UkiError("normal UKI contains a recovery, write or SELinux bypass")
    for required in ("lsm=landlock,lockdown,yama,selinux",
                     "lockdown=confidentiality", "ro", "noresume", "debugfs=off"):
        if tokens.count(required) != 1:
            raise UkiError(f"kernel command line lacks one exact {required}")
    for key in ("lsm", "lockdown", "root", "rootfstype", "rootflags",
                "rd.luks.uuid", "rd.luks.name"):
        found = [token.split("=", 1)[1] for token in tokens
                 if token.startswith(key + "=")]
        expected_count = 1 if key != "rootflags" else 0
        if key == "rootflags" and (root_fs == "btrfs" or verified_root_trial or
                                   physical_verity):
            expected_count = 1
        if len(found) != expected_count:
            raise UkiError(f"kernel command line has an unexpected {key} count")
    luks = next(token.split("=", 1)[1] for token in tokens
                if token.startswith("rd.luks.uuid="))
    root = next(token.split("=", 1)[1] for token in tokens if token.startswith("root="))
    if luks != expected_luks or f"rd.luks.name={expected_luks}=cryptroot" not in tokens:
        raise UkiError("kernel command line LUKS identity is malformed or inconsistent")
    if root != f"UUID={expected_root}":
        raise UkiError("kernel command line root UUID differs from the target")
    expected_mount_fs = "ext4" if verified_root_trial or physical_verity else root_fs
    if f"rootfstype={expected_mount_fs}" not in tokens:
        raise UkiError("kernel command line root filesystem differs from the target")
    if verified_root_trial or physical_verity:
        if tokens.count("rootflags=noload") != 1:
            raise UkiError("verified root must make the Btrfs store unmountable as root")
    elif root_fs == "btrfs":
        rootflags = next(token.split("=", 1)[1] for token in tokens
                         if token.startswith("rootflags="))
        if not rootflags.startswith("subvol="):
            raise UkiError("Btrfs root must select one direct subvolume")
        subvol = rootflags.removeprefix("subvol=")
        if subvol != root_subvol:
            raise UkiError("Btrfs root subvolume differs from the target")
    if physical_verity:
        expected = (ROOT / "config/verified-root/full-v1.cmdline.template").read_bytes()
        expected = expected.replace(b"__LUKS_UUID__", expected_luks.encode()).replace(
            b"__ROOT_UUID__", expected_root.encode())
        if data != expected:
            raise UkiError("physical verity command line differs from the reviewed exact template")


def verify(args: argparse.Namespace) -> dict[str, str]:
    if not HEX.fullmatch(args.cert_sha256) or not HEX.fullmatch(args.uki_sha256):
        raise UkiError("UKI and certificate pins must be 64 lowercase SHA-256 hex digits")
    if args.cert_der_sha256 is not None and not HEX.fullmatch(args.cert_der_sha256):
        raise UkiError("enrolled db DER pin must be 64 lowercase SHA-256 hex digits")
    kernel_pin = getattr(args, "kernel_sha256", None)
    if kernel_pin is not None and not HEX.fullmatch(kernel_pin):
        raise UkiError("independent kernel pin must be 64 lowercase SHA-256 hex digits")
    initrd_pin = getattr(args, "initrd_sha256", None)
    if initrd_pin is not None and not HEX.fullmatch(initrd_pin):
        raise UkiError("independent initrd pin must be 64 lowercase SHA-256 hex digits")
    physical_verity_probe = getattr(args, "physical_verity_probe", False)
    forceoff_b = getattr(args, "physical_forceoff_b_trial", False)
    watchdog_b = getattr(args, "physical_watchdog_b_trial", False)
    forceoff_a = getattr(args, "physical_forceoff_a_bootstrap", False)
    if forceoff_b and watchdog_b:
        raise UkiError("force-off and watchdog B postcopy profiles are exclusive")
    physical_verity_service_trial = (getattr(args, "physical_verity_service_trial", False) or
                                     forceoff_b or watchdog_b)
    physical_verity_a_bootstrap = (getattr(args, "physical_verity_service_a_bootstrap", False) or
                                   forceoff_a)
    physical_verity = (physical_verity_probe or physical_verity_service_trial or
                       physical_verity_a_bootstrap)
    manifest_args = ("verity_manifest", "verity_manifest_sha256", "verity_slot",
                     "verity_image_uuid")
    if physical_verity:
        if (kernel_pin is None or initrd_pin is None or args.cert_der_sha256 is None or
                any(getattr(args, name, None) is None for name in manifest_args) or
                not HEX.fullmatch(args.verity_manifest_sha256) or
                args.verity_slot not in ("A", "B") or
                not UUID.fullmatch(args.verity_image_uuid)):
            raise UkiError("physical verity requires independent payload, cert and manifest pins")
        if physical_verity_a_bootstrap and (
                args.verity_slot != "A" or args.verity_manifest_sha256 !=
                (FORCEOFF_A_MANIFEST_SHA256 if forceoff_a else
                 ORIGINAL_A_MANIFEST_SHA256)):
            raise UkiError("physical A bootstrap requires its independent A slot and manifest pin")
        if forceoff_b and (args.verity_slot != "B" or
                           args.verity_manifest_sha256 != FORCEOFF_B_MANIFEST_SHA256):
            raise UkiError("force-off B requires its independent B slot and manifest pin")
        if watchdog_b and (args.verity_slot != "B" or
                           args.verity_manifest_sha256 != WATCHDOG_B_MANIFEST_SHA256 or
                           kernel_pin != "84f6087f33bf11513c36f4a4bc4606f51dceee168d181b91c3f9f69239c24487" or
                           initrd_pin != "3ee101dc46787d45e297414fd2eb30bb6b5866d08f211aa49ed0bcc0050286f9"):
            raise UkiError("watchdog B requires its independent B slot, manifest, kernel and initrd pins")
    elif any(getattr(args, name, None) is not None for name in manifest_args):
        raise UkiError("physical verity manifest options require the physical probe profile")
    if shutil.which("sbverify") is None:
        raise UkiError("sbverify is unavailable; source scripts/secure-tool-env.sh or install sbsigntools")
    with tempfile.TemporaryDirectory(prefix="gentooshit-uki-") as temporary:
        work = Path(temporary)
        input_dir = work / "inputs"
        section_dir = work / "sections"
        input_dir.mkdir()
        section_dir.mkdir()
        inputs = {"uki": args.uki, "cert": args.cert, "kernel": args.kernel,
                  "config": args.config, "initrd": args.initrd,
                  "cmdline": args.cmdline, "osrel": args.os_release,
                  "uname": args.uname_file}
        hashes = {name: snapshot(inputs[name], input_dir / name, LIMITS[name], name)
                  for name in ("uki", "cert")}
        if hashes["uki"] != args.uki_sha256:
            raise UkiError("signed UKI differs from the independent SHA-256 pin")
        if hashes["cert"] != args.cert_sha256:
            raise UkiError("db certificate differs from the independent SHA-256 pin")
        der_sha256 = cert_der_sha256((input_dir / "cert").read_bytes())
        if args.cert_der_sha256 is not None and der_sha256 != args.cert_der_sha256:
            raise UkiError("db certificate DER differs from the enrolled db pin")
        hashes.update({name: snapshot(inputs[name], input_dir / name, LIMITS[name], name)
                       for name in ("kernel", "config", "initrd", "cmdline", "osrel", "uname")})
        if kernel_pin is not None and hashes["kernel"] != kernel_pin:
            raise UkiError("reviewed kernel differs from the independent SHA-256 pin")
        if initrd_pin is not None and hashes["initrd"] != initrd_pin:
            raise UkiError("reviewed initrd differs from the independent SHA-256 pin")
        if watchdog_b and (hashes["config"] != "3fd2edfbf8611a39e6bd23f679f36a55e591ff73a9d91c32f878d159628dc547" or
                           hashes["osrel"] != "c20ce80a46f47bca85c0b4273c90a1a77c24cf629fbc1d30426d24375b839172"):
            raise UkiError("watchdog B config or OS marker differs from the reviewed candidate")
        release_data = (input_dir / "uname").read_bytes()
        if not RELEASE.fullmatch(release_data):
            raise UkiError("reviewed kernel release is malformed")
        trial_profile = ("service-v2" if args.verified_root_service_v2_trial else
                         "service-v1" if args.verified_root_service_trial else
                         "full-v1" if args.verified_root_trial else None)
        check_cmdline((input_dir / "cmdline").read_bytes(), args.luks_uuid,
                      args.root_uuid, args.root_fs, args.root_subvol,
                      trial_profile is not None, physical_verity_probe,
                      physical_verity_service_trial, physical_verity_a_bootstrap)
        verity_report = None
        if trial_profile is not None:
            run([sys.executable, str(ROOT / "scripts/verify-verified-root-initrd.py"),
                 "--initrd", str(input_dir / "initrd"), "--profile", trial_profile,
                 "--luks-uuid", args.luks_uuid,
                 "--filesystem-uuid", args.root_uuid],
                "reviewed verified-root initrd")
        elif initrd_pin is not None:
            physical_command = [sys.executable, str(ROOT / "scripts/verify-physical-initrd.py"),
                                "--initrd", str(input_dir / "initrd"), "--sha256", initrd_pin,
                                "--root-fs", "btrfs" if physical_verity else args.root_fs]
            if physical_verity:
                physical_command += ["--verity-manifest", str(args.verity_manifest),
                                     "--manifest-sha256", args.verity_manifest_sha256,
                                     "--release", release_data.decode("ascii").rstrip("\n"),
                                     "--slot", args.verity_slot,
                                     "--luks-uuid", args.luks_uuid,
                                     "--store-uuid", args.root_uuid,
                                     "--image-uuid", args.verity_image_uuid]
                if physical_verity_service_trial:
                    physical_command.append("--verity-service-trial")
                if physical_verity_a_bootstrap:
                    physical_command.append("--verity-service-a-bootstrap")
            physical_output = run(physical_command, "reviewed physical initrd")
            if physical_verity:
                try:
                    verity_report = json.loads(physical_output)
                except ValueError as error:
                    raise UkiError("physical verity initrd report is malformed") from error
                if (not isinstance(verity_report, dict) or
                        not HEX.fullmatch(str(verity_report.get("verity_root_hash", ""))) or
                        verity_report.get("manifest_sha256") != args.verity_manifest_sha256 or
                        verity_report.get("verity_slot") != args.verity_slot or
                        verity_report.get("image_uuid") != args.verity_image_uuid or
                        verity_report.get("verity_profile") != (
                            "service-a-bootstrap" if physical_verity_a_bootstrap else
                            "service-trial" if physical_verity_service_trial else
                            "pre-pivot-probe")):
                    raise UkiError("physical verity initrd report differs from independent pins")
        run(["sbverify", "--cert", str(input_dir / "cert"), str(input_dir / "uki")],
            "UKI PE signature")
        sections = [f"--dump-section=.{section}={section_dir / section}"
                    for section in SECTIONS.values()]
        run(["objcopy", *sections, str(input_dir / "uki"), str(work / "inspection.efi")],
            "UKI section extraction")
        for source, section in SECTIONS.items():
            if source == "uname":
                expected = release_data.removesuffix(b"\n")
                actual_uname = section_dir / section
                if (not actual_uname.exists() or actual_uname.stat().st_size != len(expected) or
                        actual_uname.read_bytes() != expected):
                    raise UkiError("signed UKI .uname differs from reviewed release")
            else:
                equal_files(section_dir / section, input_dir / source, section)
        if kernel_pin is not None and hash_file(section_dir / "linux") != kernel_pin:
            raise UkiError("signed UKI .linux differs from the independent SHA-256 pin")
        if initrd_pin is not None and hash_file(section_dir / "initrd") != initrd_pin:
            raise UkiError("signed UKI .initrd differs from the independent SHA-256 pin")
        run([sys.executable, str(ROOT / "scripts/verify-bzimage-config.py"),
             "--kernel", str(section_dir / "linux"), "--config", str(input_dir / "config"),
             "--uname", str(input_dir / "uname")], "embedded bzImage config/release")
        if hash_file(input_dir / "uki") != hashes["uki"]:
            raise UkiError("signed UKI snapshot changed during inspection")
        report = {"uki_sha256": hashes["uki"], "db_cert_sha256": hashes["cert"],
                  "db_cert_der_sha256": der_sha256,
                  "kernel_config_sha256": hashes["config"],
                  "release": release_data.decode("ascii").rstrip("\n")}
        if verity_report is not None:
            report.update({"verity_manifest_sha256": verity_report["manifest_sha256"],
                           "verity_root_hash": verity_report["verity_root_hash"],
                           "verity_slot": verity_report["verity_slot"],
                           "verity_image_uuid": verity_report["image_uuid"],
                           "verity_profile": verity_report["verity_profile"]})
        return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("uki", "cert", "kernel", "config", "initrd", "cmdline"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--os-release", type=Path, required=True)
    parser.add_argument("--uname-file", type=Path, required=True)
    parser.add_argument("--cert-sha256", required=True,
                        help="db.crt SHA-256 retained outside the candidate disk")
    parser.add_argument("--cert-der-sha256",
                        help="independent DER SHA-256 also used for the enrolled firmware db")
    parser.add_argument("--uki-sha256", required=True,
                        help="signed UKI SHA-256 retained outside the target ESP")
    parser.add_argument("--initrd-sha256",
                        help="independent compressed initrd SHA-256 retained outside the export")
    parser.add_argument("--kernel-sha256",
                        help="independent bzImage SHA-256 retained outside the export")
    parser.add_argument("--luks-uuid", required=True,
                        help="independently inventoried encrypted-root LUKS UUID")
    parser.add_argument("--root-uuid", required=True,
                        help="independently inventoried root filesystem UUID")
    parser.add_argument("--root-fs", choices=("ext4", "btrfs"), required=True)
    parser.add_argument("--root-subvol", help="required for Btrfs: expected direct @NAME slot")
    trial = parser.add_mutually_exclusive_group()
    trial.add_argument("--verified-root-trial", action="store_true",
                       help="approved full-v1 pre-pivot VM trial")
    trial.add_argument("--verified-root-service-trial", action="store_true",
                       help="approved service-v1 VM trial with encrypted writable state")
    trial.add_argument("--verified-root-service-v2-trial", action="store_true",
                       help="approved service-v2 VM A/B candidate trial")
    trial.add_argument("--physical-verity-probe", action="store_true",
                       help="physical-file-v1 root integrity probe that stops before init")
    trial.add_argument("--physical-verity-service-trial", action="store_true",
                       help="physical-file-v1 B root with reviewed encrypted writable state")
    trial.add_argument("--physical-verity-service-a-bootstrap", action="store_true",
                       help="fixed physical A recovery bootstrap with identical reviewed B data")
    trial.add_argument("--physical-forceoff-b-trial", action="store_true",
                       help="force-off physical B with its independently pinned manifest")
    trial.add_argument("--physical-watchdog-b-trial", action="store_true",
                       help="fixed QEMU watchdog B with pinned manifest, kernel and initrd")
    trial.add_argument("--physical-forceoff-a-bootstrap", action="store_true",
                       help="force-off physical A with its independently pinned manifest")
    parser.add_argument("--verity-manifest", type=Path)
    parser.add_argument("--verity-manifest-sha256")
    parser.add_argument("--verity-slot")
    parser.add_argument("--verity-image-uuid")
    args = parser.parse_args()
    try:
        report = verify(args)
    except (OSError, UkiError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
