#!/usr/bin/env python3
"""Authenticate both keyed recovery bundles and their signed generation link."""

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
VERIFY = Path(__file__).with_name("verify-recovery-bundle.py")
TRUSTED_KEY = ROOT / "config/backup/recovery-ed25519.pub.pem"
TRUSTED_KEY_SHA256 = "4ebb3e37dc5ec1a0e506116825faf1cd0e938532cde940df21b528227c3d876c"
ROOT_PROFILE = ROOT / "config/backup/keyed-root-20261027.files"
HOME_PROFILE = ROOT / "config/backup/keyed-home-20261027.files"
PAIR_PREFIX = b"Paired separately signed home SHA256SUMS: "
HEX_SHA256 = re.compile(rb"[0-9a-f]{64}\Z")


class PairError(Exception):
    """A signed bundle pair failed validation."""


def read_regular_at(directory: Path, name: str, maximum: int) -> bytes:
    directory_fd = os.open(directory, os.O_RDONLY | os.O_CLOEXEC |
                           os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fd = os.open(name, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW,
                     dir_fd=directory_fd)
        try:
            before = os.fstat(fd)
            if not stat.S_ISREG(before.st_mode) or before.st_size > maximum:
                raise PairError(f"{name}: not a bounded regular file")
            data = bytearray()
            while len(data) <= maximum:
                chunk = os.read(fd, min(65536, maximum + 1 - len(data)))
                if not chunk:
                    break
                data.extend(chunk)
            after = os.fstat(fd)
            identity = lambda info: (info.st_dev, info.st_ino, info.st_size,
                                     info.st_mtime_ns, info.st_ctime_ns)
            if len(data) > maximum or identity(before) != identity(after):
                raise PairError(f"{name}: oversized or changed during read")
            return bytes(data)
        finally:
            os.close(fd)
    finally:
        os.close(directory_fd)


def signed_pair_digest(metadata: bytes) -> bytes:
    if b"\r" in metadata or not metadata.endswith(b"\n"):
        raise PairError("ROOT-METADATA.txt: malformed line endings")
    pairs = [line[len(PAIR_PREFIX):] for line in metadata.splitlines()
             if line.startswith(PAIR_PREFIX)]
    if len(pairs) != 1 or not HEX_SHA256.fullmatch(pairs[0]):
        raise PairError("ROOT-METADATA.txt: require one canonical paired home digest")
    return pairs[0]


def authenticate(bundle: Path, profile: Path, args: argparse.Namespace) -> dict:
    command = [sys.executable, str(VERIFY), str(bundle),
               "--trusted-key", str(args.trusted_key),
               "--trusted-key-sha256", args.trusted_key_sha256,
               "--profile", str(profile), "--exact-directory", "--json"]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode:
        if result.stderr:
            print(result.stderr, end="", file=sys.stderr)
        raise PairError(f"signed bundle verification failed: {bundle}")
    try:
        authenticated = json.loads(result.stdout)
        if (not isinstance(authenticated, dict) or
                not isinstance(authenticated.get("entries"), dict) or
                not isinstance(authenticated.get("manifest_sha256"), str) or
                not HEX_SHA256.fullmatch(authenticated["manifest_sha256"].encode("ascii"))):
            raise ValueError("malformed verifier result")
    except (ValueError, UnicodeEncodeError) as error:
        raise PairError(f"malformed verifier result: {bundle}") from error
    if not args.json:
        print(f"Authenticated {len(authenticated['entries'])} files: {bundle}", flush=True)
    return authenticated


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root_bundle", type=Path)
    parser.add_argument("home_bundle", type=Path)
    parser.add_argument("--trusted-key", type=Path, default=TRUSTED_KEY)
    parser.add_argument("--trusted-key-sha256", default=TRUSTED_KEY_SHA256)
    parser.add_argument("--root-profile", type=Path, default=ROOT_PROFILE)
    parser.add_argument("--home-profile", type=Path, default=HOME_PROFILE)
    parser.add_argument("--json", action="store_true",
                        help="emit authenticated root/home digests and pairing as JSON")
    args = parser.parse_args()
    try:
        root = authenticate(args.root_bundle, args.root_profile, args)
        home = authenticate(args.home_bundle, args.home_profile, args)
        metadata = read_regular_at(args.root_bundle, "ROOT-METADATA.txt", 64 * 1024)
        metadata_digest = hashlib.sha256(metadata).hexdigest()
        if root["entries"].get("ROOT-METADATA.txt") != metadata_digest:
            raise PairError("ROOT-METADATA.txt changed after authentication")
        expected = signed_pair_digest(metadata)
        actual = home["manifest_sha256"].encode("ascii")
        if expected != actual:
            raise PairError("signed root metadata pairs a different home manifest")
    except (OSError, PairError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps({"root": root, "home": home,
                          "paired_home_manifest_sha256": actual.decode()}, sort_keys=True))
    else:
        print(f"Authenticated paired root/home recovery generation: {actual.decode()}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
