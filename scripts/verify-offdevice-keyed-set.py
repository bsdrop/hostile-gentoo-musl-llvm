#!/usr/bin/env python3
"""Authenticate the sealed, cross-device keyed root/home/verity recovery set."""

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tarfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CATALOG_PROFILE = ROOT / "config/backup/offdevice-keyed-20261027.files"
CATALOG_METADATA = ROOT / "config/backup/offdevice-keyed-20261027.catalog.json"
SOURCE_LIST = ROOT / "config/backup/offdevice-keyed-20261027.sources"
CATALOG_PIN = ROOT / "config/backup/offdevice-keyed-20261027.catalog.pin"
TRUSTED_KEY = ROOT / "config/backup/recovery-ed25519.pub.pem"
KEY_SHA256 = "4ebb3e37dc5ec1a0e506116825faf1cd0e938532cde940df21b528227c3d876c"
CHILDREN = {"root", "home", "verity", "catalog"}
METADATA_FIELDS = {"version", "generation", "root_manifest_sha256",
                   "home_manifest_sha256", "verity_manifest_sha256",
                   "root_root_hash", "home_root_hash", "uki_sha256",
                   "db_cert_sha256", "recovery_key_sha256"}
IDENTITY_FIELDS = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns")


class SetError(Exception):
    """The recovery set does not match its reviewed signed generation."""


def identity(info: os.stat_result) -> tuple[int, ...]:
    return tuple(getattr(info, field) for field in IDENTITY_FIELDS)


def private_directory(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise SetError(f"directory is not owned and private: {path}")
    finally:
        os.close(fd)


def bounded_file(directory: Path, name: str, limit: int) -> bytes:
    dir_fd = os.open(directory, os.O_RDONLY | os.O_CLOEXEC |
                     os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fd = os.open(name, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW,
                     dir_fd=dir_fd)
        try:
            before = os.fstat(fd)
            if (not stat.S_ISREG(before.st_mode) or before.st_size > limit or
                    before.st_uid != os.geteuid() or
                    stat.S_IMODE(before.st_mode) != 0o600 or before.st_nlink != 1):
                raise SetError(f"not a bounded regular file: {directory / name}")
            data = bytearray()
            while len(data) <= limit:
                block = os.read(fd, min(65536, limit + 1 - len(data)))
                if not block:
                    break
                data.extend(block)
            if len(data) > limit or identity(before) != identity(os.fstat(fd)):
                raise SetError(f"file changed during read: {directory / name}")
            return bytes(data)
        finally:
            os.close(fd)
    finally:
        os.close(dir_fd)


def authenticated_report(command: list[str], label: str) -> dict:
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode:
        raise SetError(f"{label} failed: {result.stderr.strip()[-500:]}")
    try:
        report = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise SetError(f"{label} returned invalid JSON") from error
    if not isinstance(report, dict):
        raise SetError(f"{label} returned a non-object")
    return report


def require_sealed(path: Path) -> None:
    result = subprocess.run(["btrfs", "property", "get", "-ts", str(path), "ro"],
                            capture_output=True, text=True, check=False)
    if result.returncode or result.stdout.strip() != "ro=true":
        raise SetError(f"recovery subvolume is not Btrfs read-only: {path}")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check_manifest_copy(set_dir: Path, catalog_name: str, bundle_name: str,
                        expected_digest: str) -> None:
    catalog_copy = bounded_file(set_dir / "catalog", catalog_name, 1024 * 1024)
    actual = bounded_file(set_dir / bundle_name, "SHA256SUMS", 1024 * 1024)
    if catalog_copy != actual or sha256(actual) != expected_digest:
        raise SetError(f"{catalog_name}: catalog and bundle manifests differ")


def signed_uki(path: Path, cert: Path, expected_digest: str) -> None:
    uki_fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        cert_fd = os.open(cert, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
        try:
            before = os.fstat(uki_fd)
            cert_before = os.fstat(cert_fd)
            if (not stat.S_ISREG(before.st_mode) or before.st_size > 128 * 1024 * 1024 or
                    not stat.S_ISREG(cert_before.st_mode) or cert_before.st_size > 16 * 1024 or
                    any(info.st_uid != os.geteuid() or
                        stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1
                        for info in (before, cert_before))):
                raise SetError("UKI or certificate has an unsafe type, owner, mode or size")
            digest = hashlib.sha256()
            while block := os.read(uki_fd, 1024 * 1024):
                digest.update(block)
            if digest.hexdigest() != expected_digest or identity(before) != identity(os.fstat(uki_fd)):
                raise SetError("rescue UKI differs from the reviewed generation")
            os.lseek(uki_fd, 0, os.SEEK_SET)
            result = subprocess.run(
                ["sbverify", "--cert", f"/proc/self/fd/{cert_fd}",
                 f"/proc/self/fd/{uki_fd}"],
                capture_output=True, text=True, check=False,
                pass_fds=(cert_fd, uki_fd),
            )
            if result.returncode or identity(before) != identity(os.fstat(uki_fd)) or \
                    identity(cert_before) != identity(os.fstat(cert_fd)):
                raise SetError("rescue UKI PE signature failed the pinned db certificate")
        finally:
            os.close(cert_fd)
    finally:
        os.close(uki_fd)


def check_source_archive(path: Path) -> None:
    source = SOURCE_LIST.read_text(encoding="ascii")
    names = source.splitlines()
    if (not source.endswith("\n") or not names or names != sorted(set(names)) or
            any(not re.fullmatch(r"[A-Za-z0-9_./-]+", name) or
                any(part in ("", ".", "..") for part in name.split("/"))
                for name in names)):
        raise SetError("trusted source list is not sorted, unique and safe")
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_size > 32 * 1024 * 1024 or
                info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o600 or
                info.st_nlink != 1):
            raise SetError("SOURCE.tar is not a bounded regular archive")
        with os.fdopen(fd, "rb", closefd=False) as source_file:
            with tarfile.open(fileobj=source_file, mode="r:") as archive:
                members = archive.getmembers()
                if [member.name for member in members] != names:
                    raise SetError("SOURCE.tar differs from the trusted source list")
                if any(not member.isfile() or member.mode != 0o644 or
                       member.uid != 0 or member.gid != 0 or member.mtime != 0 or
                       member.size > 16 * 1024 * 1024 for member in members):
                    raise SetError("SOURCE.tar contains an unsafe member")
        if identity(info) != identity(os.fstat(fd)):
            raise SetError("SOURCE.tar changed during inspection")
    finally:
        os.close(fd)


def catalog_pin(explicit: str | None) -> str:
    recorded = None
    if CATALOG_PIN.is_symlink():
        raise SetError("trusted catalog pin must be a regular file")
    if CATALOG_PIN.exists():
        if not CATALOG_PIN.is_file():
            raise SetError("trusted catalog pin must be a regular file")
        source = CATALOG_PIN.read_text(encoding="ascii")
        if re.fullmatch(r"[0-9a-f]{64}\n", source) is None:
            raise SetError("trusted catalog manifest pin is malformed")
        recorded = source.strip()
    if explicit is not None and re.fullmatch(r"[0-9a-f]{64}", explicit) is None:
        raise SetError("catalog manifest pin must be 64 lowercase hex digits")
    if recorded is not None and explicit is not None and recorded != explicit:
        raise SetError("explicit catalog pin differs from the trusted checkout")
    result = recorded or explicit
    if result is None:
        raise SetError("supply an independently retained catalog manifest SHA-256")
    return result


def verify(set_dir: Path, expected_catalog_sha256: str) -> dict:
    private_directory(set_dir)
    if set(os.listdir(set_dir)) != CHILDREN:
        raise SetError("recovery set must contain exactly root, home, verity and catalog")
    for name in sorted(CHILDREN):
        child = set_dir / name
        private_directory(child)
        require_sealed(child)

    catalog = set_dir / "catalog"
    manifest = bounded_file(catalog, "SHA256SUMS", 1024 * 1024)
    if sha256(manifest) != expected_catalog_sha256:
        raise SetError("catalog manifest differs from the independent generation pin")
    catalog_report = authenticated_report(
        [sys.executable, str(ROOT / "scripts/verify-recovery-bundle.py"), str(catalog),
         "--profile", str(CATALOG_PROFILE), "--trusted-key", str(TRUSTED_KEY),
         "--trusted-key-sha256", KEY_SHA256, "--exact-directory", "--json"],
        "catalog signature and exact payload verification",
    )
    trusted_metadata = CATALOG_METADATA.read_bytes()
    if bounded_file(catalog, "CATALOG.json", 16 * 1024) != trusted_metadata:
        raise SetError("signed catalog metadata differs from the reviewed generation")
    metadata = json.loads(trusted_metadata)
    if (not isinstance(metadata, dict) or set(metadata) != METADATA_FIELDS or
            (json.dumps(metadata, sort_keys=True, indent=2) + "\n").encode() != trusted_metadata or
            type(metadata["version"]) is not int or metadata["version"] != 1 or
            metadata["generation"] != "keyed-verity-20261027" or
            metadata["recovery_key_sha256"] != KEY_SHA256 or
            any(not isinstance(metadata[field], str) or
                re.fullmatch(r"[0-9a-f]{64}", metadata[field]) is None
                for field in METADATA_FIELDS - {"version", "generation"})):
        raise SetError("unsupported or unpinned catalog generation")
    if catalog_report.get("entries", {}).get("CATALOG.json") != sha256(trusted_metadata):
        raise SetError("catalog manifest does not bind the reviewed metadata")

    for catalog_name, bundle_name, field in (
            ("ROOT.SHA256SUMS", "root", "root_manifest_sha256"),
            ("HOME.SHA256SUMS", "home", "home_manifest_sha256"),
            ("VERITY.SHA256SUMS", "verity", "verity_manifest_sha256")):
        check_manifest_copy(set_dir, catalog_name, bundle_name, metadata[field])
    public = bounded_file(catalog, "recovery-ed25519.pub.pem", 16 * 1024)
    if public != TRUSTED_KEY.read_bytes() or sha256(public) != KEY_SHA256:
        raise SetError("catalog public key differs from the independent pin")
    cert = bounded_file(catalog, "db.crt", 16 * 1024)
    if (cert != bounded_file(set_dir / "root", "db.crt", 16 * 1024) or
            sha256(cert) != metadata["db_cert_sha256"]):
        raise SetError("catalog db certificate differs from the signed root bundle")
    signed_uki(catalog / "Rescue-Keyed-Receive.efi", catalog / "db.crt",
               metadata["uki_sha256"])
    check_source_archive(catalog / "SOURCE.tar")

    verity_report = authenticated_report(
        [sys.executable, str(ROOT / "scripts/verify-recovery-verity.py"),
         str(set_dir / "root"), str(set_dir / "home"), str(set_dir / "verity"),
         "--trusted-key", str(TRUSTED_KEY), "--trusted-key-sha256", KEY_SHA256],
        "paired source and dm-verity sidecar verification",
    )
    if (verity_report.get("sidecar_manifest_sha256") != metadata["verity_manifest_sha256"] or
            verity_report.get("root_hash") != metadata["root_root_hash"] or
            verity_report.get("home_hash") != metadata["home_root_hash"]):
        raise SetError("authenticated sidecar parameters differ from the catalog")
    return {"catalog_manifest_sha256": catalog_report["manifest_sha256"],
            "root_hash": verity_report["root_hash"],
            "home_hash": verity_report["home_hash"],
            "uki_sha256": metadata["uki_sha256"]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("set_dir", type=Path,
                        help="private directory holding the four read-only Btrfs subvolumes")
    parser.add_argument("--catalog-manifest-sha256",
                        help="independent pin, required when the trusted checkout lacks its pin file")
    args = parser.parse_args()
    try:
        result = verify(args.set_dir, catalog_pin(args.catalog_manifest_sha256))
    except (OSError, ValueError, TypeError, KeyError, tarfile.TarError, SetError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
