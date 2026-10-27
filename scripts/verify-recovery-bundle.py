#!/usr/bin/env python3
"""Authenticate the pinned off-device bundle, then hash every listed file."""

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
DEFAULT_KEY = ROOT / "config/backup/recovery-ed25519.pub.pem"
DEFAULT_KEY_SHA256 = "4ebb3e37dc5ec1a0e506116825faf1cd0e938532cde940df21b528227c3d876c"
DEFAULT_PROFILE = ROOT / "config/backup/offdevice-20261026.files"
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z", re.ASCII)
LINE = re.compile(r"([0-9a-f]{64})  ([A-Za-z0-9][A-Za-z0-9._-]*)\Z", re.ASCII)
HEX_SHA256 = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)
MAX_MANIFEST = 1024 * 1024
MAX_KEY = 16 * 1024


class BundleError(Exception):
    """A bundle or its trust inputs failed validation."""


def regular_file(fd: int, description: str) -> os.stat_result:
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode):
        raise BundleError(f"{description}: not a regular file")
    return info


def file_identity(info: os.stat_result) -> tuple[int, int, int, int, int]:
    return (info.st_dev, info.st_ino, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns)


def read_bounded_file(path: Path, limit: int, description: str) -> bytes:
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        info = regular_file(fd, description)
        if info.st_size > limit:
            raise BundleError(f"{description}: larger than {limit} bytes")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            data = stream.read(limit + 1)
        if len(data) > limit:
            raise BundleError(f"{description}: larger than {limit} bytes")
        return data
    finally:
        os.close(fd)


def read_bundle_file(directory_fd: int, name: str, limit: int) -> bytes:
    fd = os.open(name, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW, dir_fd=directory_fd)
    try:
        info = regular_file(fd, name)
        if info.st_size > limit:
            raise BundleError(f"{name}: larger than {limit} bytes")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            data = stream.read(limit + 1)
        if len(data) > limit:
            raise BundleError(f"{name}: larger than {limit} bytes")
        return data
    finally:
        os.close(fd)


def parse_names(data: bytes, description: str) -> list[str]:
    try:
        source = data.decode("ascii")
    except UnicodeDecodeError as error:
        raise BundleError(f"{description}: non-ASCII bytes") from error
    if not source.endswith("\n") or "\r" in source:
        raise BundleError(f"{description}: expected LF-terminated lines")
    names = source.splitlines()
    if not names or any(not NAME.fullmatch(name) for name in names):
        raise BundleError(f"{description}: unsafe or empty filename")
    if len(set(names)) != len(names):
        raise BundleError(f"{description}: duplicate filename")
    return names


def parse_manifest(data: bytes) -> dict[str, str]:
    try:
        source = data.decode("ascii")
    except UnicodeDecodeError as error:
        raise BundleError("SHA256SUMS: non-ASCII bytes") from error
    if not source.endswith("\n") or "\r" in source:
        raise BundleError("SHA256SUMS: expected LF-terminated lines")
    entries: dict[str, str] = {}
    for line in source.splitlines():
        match = LINE.fullmatch(line)
        if not match:
            raise BundleError("SHA256SUMS: malformed digest or unsafe filename")
        digest, name = match.groups()
        if name in entries:
            raise BundleError(f"SHA256SUMS: duplicate filename {name}")
        entries[name] = digest
    if not entries:
        raise BundleError("SHA256SUMS: empty manifest")
    return entries


def verify_signature(manifest: bytes, signature: bytes, key: bytes) -> None:
    if len(signature) != 64:
        raise BundleError("SHA256SUMS.ed25519: expected a 64-byte Ed25519 signature")
    # The subprocess reads the exact bytes already checked above, rather than
    # reopening mutable paths from the backup disk after signature validation.
    with tempfile.TemporaryFile() as key_file, tempfile.TemporaryFile() as sig_file, \
            tempfile.TemporaryFile() as manifest_file:
        key_file.write(key)
        sig_file.write(signature)
        manifest_file.write(manifest)
        key_file.flush()
        sig_file.flush()
        manifest_file.flush()
        key_file.seek(0)
        sig_file.seek(0)
        manifest_file.seek(0)
        result = subprocess.run(
            ["openssl", "pkeyutl", "-verify", "-rawin", "-pubin",
             "-inkey", f"/proc/self/fd/{key_file.fileno()}",
             "-in", f"/proc/self/fd/{manifest_file.fileno()}",
             "-sigfile", f"/proc/self/fd/{sig_file.fileno()}"],
            capture_output=True,
            pass_fds=(key_file.fileno(), sig_file.fileno(), manifest_file.fileno()),
            check=False,
        )
    if result.returncode:
        detail = result.stderr.decode("utf-8", "replace").strip()[-300:]
        raise BundleError(f"SHA256SUMS: Ed25519 signature verification failed ({detail})")


def verify_payload(directory_fd: int, name: str, expected: str) -> None:
    fd = os.open(name, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW, dir_fd=directory_fd)
    try:
        before = regular_file(fd, name)
        digest = hashlib.sha256()
        with os.fdopen(fd, "rb", closefd=False) as stream:
            while block := stream.read(1024 * 1024):
                digest.update(block)
        after = os.fstat(fd)
        if file_identity(before) != file_identity(after):
            raise BundleError(f"{name}: changed during verification")
        if digest.hexdigest() != expected:
            raise BundleError(f"{name}: SHA-256 mismatch")
    finally:
        os.close(fd)


def stream_payload(directory_fd: int, name: str, expected: str) -> None:
    """Hash the exact bytes written to stdout, with no verification/use gap."""
    fd = os.open(name, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW, dir_fd=directory_fd)
    try:
        before = regular_file(fd, name)
        digest = hashlib.sha256()
        while block := os.read(fd, 1024 * 1024):
            digest.update(block)
            remaining = memoryview(block)
            while remaining:
                written = os.write(1, remaining)
                if written == 0:
                    raise BundleError(f"{name}: stdout stopped accepting data")
                remaining = remaining[written:]
        after = os.fstat(fd)
        if file_identity(before) != file_identity(after):
            raise BundleError(f"{name}: changed during streaming")
        if digest.hexdigest() != expected:
            raise BundleError(f"{name}: streamed bytes differ from signed SHA-256")
    finally:
        os.close(fd)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path, help="encrypted off-device bundle directory")
    parser.add_argument("--trusted-key", type=Path, default=DEFAULT_KEY)
    parser.add_argument("--trusted-key-sha256", default=DEFAULT_KEY_SHA256,
                        help="pin for the public PEM bytes, obtained independently")
    parser.add_argument("--profile", type=Path, default=DEFAULT_PROFILE,
                        help="trusted exact filename list (not from the bundle)")
    parser.add_argument("--exact-directory", action="store_true",
                        help="reject any directory entry outside the signed profile and signature files")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true",
                        help="emit authenticated manifest digests as one JSON object on success")
    output.add_argument("--stream-payload", metavar="NAME",
                        help="write one signed payload to stdout and hash those exact bytes")
    args = parser.parse_args()
    if args.stream_payload is not None:
        if not NAME.fullmatch(args.stream_payload):
            parser.error("--stream-payload requires a safe nonempty filename")
        if not args.exact_directory:
            parser.error("--stream-payload requires --exact-directory")
    try:
        if not HEX_SHA256.fullmatch(args.trusted_key_sha256):
            raise BundleError("trusted key SHA-256 must be 64 lowercase hex digits")
        key = read_bounded_file(args.trusted_key, MAX_KEY, "trusted public key")
        if hashlib.sha256(key).hexdigest() != args.trusted_key_sha256:
            raise BundleError("trusted public key SHA-256 mismatch")
        profile = parse_names(read_bounded_file(args.profile, MAX_MANIFEST, "profile"),
                              "profile")
        directory_fd = os.open(args.bundle, os.O_RDONLY | os.O_CLOEXEC |
                               os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            manifest = read_bundle_file(directory_fd, "SHA256SUMS", MAX_MANIFEST)
            signature = read_bundle_file(directory_fd, "SHA256SUMS.ed25519", 64)
            verify_signature(manifest, signature, key)
            entries = parse_manifest(manifest)
            if set(entries) != set(profile):
                missing = sorted(set(profile) - set(entries))
                extra = sorted(set(entries) - set(profile))
                raise BundleError(f"SHA256SUMS: profile mismatch; missing={missing}, extra={extra}")
            if args.exact_directory:
                expected = set(profile) | {"SHA256SUMS", "SHA256SUMS.ed25519"}
                actual = set(os.listdir(directory_fd))
                if actual != expected:
                    missing = sorted(expected - actual)
                    extra = sorted(actual - expected)
                    raise BundleError(f"bundle directory mismatch; missing={missing}, extra={extra}")
            if args.stream_payload is not None:
                if args.stream_payload not in entries:
                    raise BundleError("stream payload is absent from the signed profile")
                stream_payload(directory_fd, args.stream_payload,
                               entries[args.stream_payload])
            else:
                for name in profile:
                    verify_payload(directory_fd, name, entries[name])
                    if not args.json:
                        print(f"{name}: OK", flush=True)
        finally:
            os.close(directory_fd)
    except (BundleError, OSError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    if args.stream_payload is not None:
        return 0
    if args.json:
        print(json.dumps({"manifest_sha256": hashlib.sha256(manifest).hexdigest(),
                          "entries": entries}, sort_keys=True))
    else:
        print(f"Authenticated {len(profile)} files with pinned Ed25519 key and SHA-256.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
