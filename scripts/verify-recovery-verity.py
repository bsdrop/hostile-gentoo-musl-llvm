#!/usr/bin/env python3
"""Authenticate paired root/home backups and their dm-verity sidecar.

This host-side check verifies signed data and hash files. Opening a read-time
dm-verity mapping in a rescue boot is a separate step.
"""

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
PAIR = Path(__file__).with_name("verify-recovery-pair.py")
BUNDLE = Path(__file__).with_name("verify-recovery-bundle.py")
DEFAULT_KEY = ROOT / "config/backup/recovery-ed25519.pub.pem"
DEFAULT_KEY_SHA256 = "4ebb3e37dc5ec1a0e506116825faf1cd0e938532cde940df21b528227c3d876c"
ROOT_PROFILE = ROOT / "config/backup/keyed-root-20261027.files"
HOME_PROFILE = ROOT / "config/backup/keyed-home-20261027.files"
SIDECAR_PROFILE = ROOT / "config/backup/keyed-verity-20261027.files"
METADATA = "VERITY-METADATA.json"
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z")
BLOCK_SIZE = 4096
ENTRY_KEYS = {
    "bundle_manifest_sha256", "payload", "stream_bytes", "stream_sha256",
    "data_file", "data_blocks", "disk_bytes", "data_sha256",
    "hash_file", "hash_bytes", "hash_sha256", "salt", "root_hash",
}


class VerityError(Exception):
    """Authenticated recovery inputs do not form a valid verity generation."""


def authenticated_report(command: list[str], description: str) -> dict:
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode:
        raise VerityError(f"{description} failed: {result.stderr.strip()[-500:]}")
    try:
        report = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise VerityError(f"{description} returned invalid JSON") from error
    if not isinstance(report, dict):
        raise VerityError(f"{description} returned a non-object")
    return report


def unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise VerityError(f"{METADATA}: duplicate key {key}")
        result[key] = value
    return result


def read_metadata(directory_fd: int, signed_digest: str) -> dict:
    fd = os.open(METADATA, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW,
                 dir_fd=directory_fd)
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or before.st_size > 16384:
            raise VerityError(f"{METADATA}: not a bounded regular file")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            raw = stream.read(16385)
        after = os.fstat(fd)
        if (len(raw) > 16384 or
                (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns,
                 before.st_ctime_ns) !=
                (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns,
                 after.st_ctime_ns)):
            raise VerityError(f"{METADATA}: changed during read")
    finally:
        os.close(fd)
    if hashlib.sha256(raw).hexdigest() != signed_digest:
        raise VerityError(f"{METADATA}: changed after signed bundle verification")
    try:
        metadata = json.loads(raw.decode("ascii"), object_pairs_hook=unique_object)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise VerityError(f"{METADATA}: invalid ASCII JSON") from error
    canonical = (json.dumps(metadata, sort_keys=True, indent=2) + "\n").encode("ascii")
    if raw != canonical:
        raise VerityError(f"{METADATA}: noncanonical JSON encoding")
    return metadata


def regular_size(directory_fd: int, name: str) -> int:
    fd = os.open(name, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW,
                 dir_fd=directory_fd)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise VerityError(f"{name}: not a regular file")
        return info.st_size
    finally:
        os.close(fd)


def verify_data_relation(directory_fd: int, entry: dict) -> None:
    name = entry["data_file"]
    fd = os.open(name, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW,
                 dir_fd=directory_fd)
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or before.st_size != entry["disk_bytes"]:
            raise VerityError(f"{name}: disk size differs from signed metadata")
        padded = hashlib.sha256()
        stream = hashlib.sha256()
        remaining = entry["stream_bytes"]
        while block := os.read(fd, 1024 * 1024):
            padded.update(block)
            prefix = block[:remaining]
            stream.update(prefix)
            remaining -= len(prefix)
            if any(block[len(prefix):]):
                raise VerityError(f"{name}: nonzero sector padding")
        after = os.fstat(fd)
        if remaining or (before.st_dev, before.st_ino, before.st_size,
                         before.st_mtime_ns, before.st_ctime_ns) != (
                             after.st_dev, after.st_ino, after.st_size,
                             after.st_mtime_ns, after.st_ctime_ns):
            raise VerityError(f"{name}: truncated or changed during read")
        if (stream.hexdigest() != entry["stream_sha256"] or
                padded.hexdigest() != entry["data_sha256"]):
            raise VerityError(f"{name}: padded data differs from signed source stream")
    finally:
        os.close(fd)


def validate_entry(kind: str, entry: dict, source: dict, sidecar: dict,
                   directory_fd: int) -> None:
    if (not isinstance(source, dict) or not isinstance(source.get("entries"), dict) or
            not isinstance(sidecar.get("entries"), dict)):
        raise VerityError(f"{kind}: malformed authenticated verifier report")
    if not isinstance(entry, dict) or set(entry) != ENTRY_KEYS:
        raise VerityError(f"{kind}: unexpected metadata fields")
    for name in ("bundle_manifest_sha256", "stream_sha256", "data_sha256",
                 "hash_sha256", "salt", "root_hash"):
        if not isinstance(entry[name], str) or not HEX64.fullmatch(entry[name]):
            raise VerityError(f"{kind}: invalid {name}")
    for name in ("payload", "data_file", "hash_file"):
        if not isinstance(entry[name], str) or not SAFE_NAME.fullmatch(entry[name]):
            raise VerityError(f"{kind}: invalid {name}")
    if (entry["data_file"] != f"{kind}.send.padded" or
            entry["hash_file"] != f"{kind}.hash" or
            not entry["payload"].endswith(".send")):
        raise VerityError(f"{kind}: unexpected stream or sidecar file name")
    for name in ("stream_bytes", "disk_bytes", "data_blocks", "hash_bytes"):
        if type(entry[name]) is not int or entry[name] <= 0:
            raise VerityError(f"{kind}: invalid {name}")
    if (entry["disk_bytes"] != ((entry["stream_bytes"] + BLOCK_SIZE - 1) // BLOCK_SIZE)
            * BLOCK_SIZE or entry["data_blocks"] != entry["disk_bytes"] // BLOCK_SIZE or
            entry["hash_bytes"] % BLOCK_SIZE):
        raise VerityError(f"{kind}: inconsistent block sizes")
    if (entry["bundle_manifest_sha256"] != source.get("manifest_sha256") or
            entry["stream_sha256"] != source.get("entries", {}).get(entry["payload"])):
        raise VerityError(f"{kind}: sidecar does not match authenticated source bundle")
    entries = sidecar.get("entries", {})
    if (entry["data_sha256"] != entries.get(entry["data_file"]) or
            entry["hash_sha256"] != entries.get(entry["hash_file"])):
        raise VerityError(f"{kind}: sidecar payload hashes differ")
    if (regular_size(directory_fd, entry["data_file"]) != entry["disk_bytes"] or
            regular_size(directory_fd, entry["hash_file"]) != entry["hash_bytes"]):
        raise VerityError(f"{kind}: sidecar file size differs")
    verify_data_relation(directory_fd, entry)


def verify_tree(sidecar_dir: Path, entry: dict) -> None:
    command = ["veritysetup", "--no-superblock", "--format=1", "--hash=sha256",
               f"--data-block-size={BLOCK_SIZE}", f"--hash-block-size={BLOCK_SIZE}",
               f"--data-blocks={entry['data_blocks']}", f"--salt={entry['salt']}",
               "verify", str(sidecar_dir / entry["data_file"]),
               str(sidecar_dir / entry["hash_file"]), entry["root_hash"]]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode:
        raise VerityError(f"{entry['data_file']}: dm-verity verification failed: "
                          f"{result.stderr.strip()[-400:]}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root_bundle", type=Path)
    parser.add_argument("home_bundle", type=Path)
    parser.add_argument("sidecar_bundle", type=Path)
    parser.add_argument("--root-profile", type=Path, default=ROOT_PROFILE)
    parser.add_argument("--home-profile", type=Path, default=HOME_PROFILE)
    parser.add_argument("--sidecar-profile", type=Path, default=SIDECAR_PROFILE)
    parser.add_argument("--trusted-key", type=Path, default=DEFAULT_KEY)
    parser.add_argument("--trusted-key-sha256", default=DEFAULT_KEY_SHA256)
    args = parser.parse_args()
    trust = ["--trusted-key", str(args.trusted_key),
             "--trusted-key-sha256", args.trusted_key_sha256]
    try:
        pair = authenticated_report(
            [sys.executable, str(PAIR), str(args.root_bundle), str(args.home_bundle),
             "--root-profile", str(args.root_profile),
             "--home-profile", str(args.home_profile), *trust, "--json"],
            "paired root/home verification")
        sidecar = authenticated_report(
            [sys.executable, str(BUNDLE), str(args.sidecar_bundle),
             "--profile", str(args.sidecar_profile), *trust,
             "--exact-directory", "--json"], "verity sidecar verification")
        directory_fd = os.open(args.sidecar_bundle, os.O_RDONLY | os.O_CLOEXEC |
                               os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            metadata = read_metadata(directory_fd,
                                     sidecar.get("entries", {}).get(METADATA, ""))
            if (not isinstance(metadata, dict) or
                    set(metadata) != {"version", "format", "algorithm", "block_size",
                                      "root", "home"} or
                    type(metadata["version"]) is not int or metadata["version"] != 1 or
                    type(metadata["format"]) is not int or metadata["format"] != 1 or
                    metadata["algorithm"] != "sha256" or
                    type(metadata["block_size"]) is not int or
                    metadata["block_size"] != BLOCK_SIZE):
                raise VerityError(f"{METADATA}: unsupported schema or format")
            if not isinstance(metadata["home"], dict):
                raise VerityError("home metadata is not an object")
            if metadata["home"].get("bundle_manifest_sha256") != pair.get(
                    "paired_home_manifest_sha256"):
                raise VerityError("sidecar home is not the signed paired generation")
            for kind in ("root", "home"):
                validate_entry(kind, metadata[kind], pair[kind], sidecar, directory_fd)
        finally:
            os.close(directory_fd)
        for kind in ("root", "home"):
            verify_tree(args.sidecar_bundle, metadata[kind])
    except (OSError, ValueError, KeyError, TypeError, VerityError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    print(json.dumps({"sidecar_manifest_sha256": sidecar["manifest_sha256"],
                      "root_hash": metadata["root"]["root_hash"],
                      "home_hash": metadata["home"]["root_hash"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
