#!/usr/bin/env python3
"""Seal a private payload-only recovery directory with a signed manifest."""

import argparse
import hashlib
import os
import re
import stat
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
VERIFY = Path(__file__).with_name("verify-recovery-bundle.py")
DEFAULT_KEY = ROOT / "config/backup/recovery-ed25519.pub.pem"
DEFAULT_KEY_SHA256 = "4ebb3e37dc5ec1a0e506116825faf1cd0e938532cde940df21b528227c3d876c"
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z", re.ASCII)
HEX_SHA256 = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)
MANIFEST = "SHA256SUMS"
SIGNATURE = "SHA256SUMS.ed25519"
MANIFEST_PART = ".SHA256SUMS.part"
SIGNATURE_PART = ".SHA256SUMS.ed25519.part"


class PublishError(Exception):
    """The requested publication violates a reviewed bundle invariant."""


def checked_file(path: Path, *, private: bool, maximum: int | None = None) -> int:
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    info = os.fstat(fd)
    if (not stat.S_ISREG(info.st_mode) or
            (private and (info.st_uid != os.geteuid() or
                          stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1)) or
            (maximum is not None and info.st_size > maximum)):
        os.close(fd)
        raise PublishError(f"untrusted file type, owner, mode or size: {path}")
    return fd


def read_profile(path: Path) -> list[str]:
    fd = checked_file(path, private=False, maximum=1024 * 1024)
    try:
        data = os.read(fd, 1024 * 1024 + 1)
    finally:
        os.close(fd)
    try:
        source = data.decode("ascii")
    except UnicodeDecodeError as error:
        raise PublishError("profile contains non-ASCII bytes") from error
    if not source.endswith("\n") or "\r" in source:
        raise PublishError("profile needs LF-terminated lines")
    names = source.splitlines()
    if (not names or len(set(names)) != len(names) or
            any(not NAME.fullmatch(name) for name in names) or
            {MANIFEST, SIGNATURE, MANIFEST_PART, SIGNATURE_PART}.intersection(names)):
        raise PublishError("profile has duplicate, unsafe or reserved names")
    return names


def payload_digest(directory_fd: int, name: str) -> str:
    fd = os.open(name, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW,
                 dir_fd=directory_fd)
    try:
        before = os.fstat(fd)
        if (not stat.S_ISREG(before.st_mode) or before.st_uid != os.geteuid() or
                stat.S_IMODE(before.st_mode) != 0o600 or before.st_nlink != 1):
            raise PublishError(f"payload must be one private regular file: {name}")
        digest = hashlib.sha256()
        while block := os.read(fd, 1024 * 1024):
            digest.update(block)
        after = os.fstat(fd)
        identity = lambda info: (info.st_dev, info.st_ino, info.st_size,
                                 info.st_mtime_ns, info.st_ctime_ns)
        if identity(before) != identity(after):
            raise PublishError(f"payload changed while hashing: {name}")
        return digest.hexdigest()
    finally:
        os.close(fd)


def stage_file(directory_fd: int, name: str, data: bytes) -> int:
    fd = os.open(name, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC |
                 os.O_NOFOLLOW, 0o600, dir_fd=directory_fd)
    try:
        while data:
            data = data[os.write(fd, data):]
        os.fsync(fd)
        os.lseek(fd, 0, os.SEEK_SET)
    except BaseException:
        os.close(fd)
        os.unlink(name, dir_fd=directory_fd)
        raise
    return fd


def openssl_signature(manifest_fd: int, signing_fd: int) -> bytes:
    result = subprocess.run(
        ["openssl", "pkeyutl", "-sign", "-rawin", "-inkey",
         f"/proc/self/fd/{signing_fd}", "-in", f"/proc/self/fd/{manifest_fd}"],
        capture_output=True, pass_fds=(manifest_fd, signing_fd), check=False)
    if result.returncode or len(result.stdout) != 64:
        raise PublishError("signing key did not produce an Ed25519 signature")
    return result.stdout


def verify_signature(manifest_fd: int, signature_fd: int, public_fd: int) -> None:
    result = subprocess.run(
        ["openssl", "pkeyutl", "-verify", "-rawin", "-pubin",
         "-inkey", f"/proc/self/fd/{public_fd}",
         "-in", f"/proc/self/fd/{manifest_fd}",
         "-sigfile", f"/proc/self/fd/{signature_fd}"],
        capture_output=True,
        pass_fds=(manifest_fd, signature_fd, public_fd), check=False)
    if result.returncode:
        raise PublishError("signing key does not match the pinned recovery public key")


def publish(args: argparse.Namespace) -> str:
    if not HEX_SHA256.fullmatch(args.trusted_key_sha256):
        raise PublishError("trusted public-key SHA-256 must be lowercase hex")
    bundle_path = args.bundle.resolve(strict=True)
    signer_path = args.signing_key.resolve(strict=True)
    if signer_path.is_relative_to(ROOT) or signer_path.is_relative_to(bundle_path):
        raise PublishError("private signer must be outside the repository and bundle")
    profile = read_profile(args.profile)
    public_fd = checked_file(args.trusted_key, private=False, maximum=16 * 1024)
    try:
        public = os.read(public_fd, 16 * 1024 + 1)
        if hashlib.sha256(public).hexdigest() != args.trusted_key_sha256:
            raise PublishError("trusted recovery public-key fingerprint differs")
        os.lseek(public_fd, 0, os.SEEK_SET)
        signer_fd = checked_file(args.signing_key, private=True, maximum=16 * 1024)
        try:
            directory_fd = os.open(args.bundle, os.O_RDONLY | os.O_CLOEXEC |
                                   os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                info = os.fstat(directory_fd)
                if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
                    raise PublishError("bundle directory must be owned and mode 0700")
                actual = set(os.listdir(directory_fd))
                if actual != set(profile):
                    raise PublishError(f"payload directory differs from profile; "
                                       f"missing={sorted(set(profile) - actual)}, "
                                       f"extra={sorted(actual - set(profile))}")
                lines = [f"{payload_digest(directory_fd, name)}  {name}\n"
                         for name in profile]
                manifest = "".join(lines).encode("ascii")
                manifest_fd = -1
                signature_fd = -1
                try:
                    manifest_fd = stage_file(directory_fd, MANIFEST_PART, manifest)
                    signature = openssl_signature(manifest_fd, signer_fd)
                    signature_fd = stage_file(directory_fd, SIGNATURE_PART, signature)
                    verify_signature(manifest_fd, signature_fd, public_fd)
                    # Both links refuse an existing final filename. Until both
                    # names exist and the .part names are gone, the exact-
                    # directory verifier rejects this bundle.
                    os.link(MANIFEST_PART, MANIFEST, src_dir_fd=directory_fd,
                            dst_dir_fd=directory_fd, follow_symlinks=False)
                    os.unlink(MANIFEST_PART, dir_fd=directory_fd)
                    os.link(SIGNATURE_PART, SIGNATURE, src_dir_fd=directory_fd,
                            dst_dir_fd=directory_fd, follow_symlinks=False)
                    os.unlink(SIGNATURE_PART, dir_fd=directory_fd)
                    os.fsync(directory_fd)
                finally:
                    if manifest_fd >= 0:
                        os.close(manifest_fd)
                    if signature_fd >= 0:
                        os.close(signature_fd)
                    for name in (MANIFEST_PART, SIGNATURE_PART):
                        try:
                            os.unlink(name, dir_fd=directory_fd)
                        except FileNotFoundError:
                            pass
            finally:
                os.close(directory_fd)
        finally:
            os.close(signer_fd)
    finally:
        os.close(public_fd)
    result = subprocess.run(
        [sys.executable, str(VERIFY), str(args.bundle),
         "--trusted-key", str(args.trusted_key),
         "--trusted-key-sha256", args.trusted_key_sha256,
         "--profile", str(args.profile), "--exact-directory", "--json"],
        capture_output=True, text=True, check=False)
    if result.returncode:
        if result.stderr:
            print(result.stderr, end="", file=sys.stderr)
        raise PublishError("published bundle failed post-publication verification")
    return hashlib.sha256(manifest).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path, help="private payload-only directory")
    parser.add_argument("--profile", type=Path, required=True,
                        help="reviewed exact payload name list outside the bundle")
    parser.add_argument("--signing-key", type=Path, required=True,
                        help="private Ed25519 recovery key outside the repository and bundle")
    parser.add_argument("--trusted-key", type=Path, default=DEFAULT_KEY)
    parser.add_argument("--trusted-key-sha256", default=DEFAULT_KEY_SHA256)
    args = parser.parse_args()
    try:
        digest = publish(args)
    except (OSError, PublishError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    print(f"Published authenticated recovery bundle: SHA256SUMS {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
