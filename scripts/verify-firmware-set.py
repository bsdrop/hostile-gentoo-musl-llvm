#!/usr/bin/env python3
"""Check a reviewed firmware subset against a module and resolved kernel config."""

import argparse
import hashlib
import re
import subprocess
import sys
from pathlib import Path


FIRMWARE = re.compile(r"[A-Za-z0-9_+-]+/[A-Za-z0-9_.+-]+\.bin\Z")
COMPRESSED = {
    ".zst": "CONFIG_FW_LOADER_COMPRESS_ZSTD=y",
    ".xz": "CONFIG_FW_LOADER_COMPRESS_XZ=y",
}
HASH_LINE = re.compile(r"([0-9a-f]{64})  ([A-Za-z0-9_+-]+/[A-Za-z0-9_.+-]+\.bin(?:\.zst|\.xz)?)\Z")


def manifest_paths(path: Path) -> list[str]:
    entries: list[str] = []
    for line_number, line in enumerate(path.read_text().splitlines(), 1):
        entry = line.split("#", 1)[0].strip()
        if not entry:
            continue
        if not FIRMWARE.fullmatch(entry) or entry in entries:
            raise ValueError(f"{path}:{line_number}: invalid or duplicate firmware path")
        entries.append(entry)
    if not entries:
        raise ValueError(f"empty firmware manifest: {path}")
    return entries


def hash_manifest_paths(path: Path, entries: list[str]) -> dict[str, tuple[str, str]]:
    """Require exactly one pinned installed-file hash per requested firmware."""
    expected = set(entries)
    hashes: dict[str, tuple[str, str]] = {}
    for line_number, line in enumerate(path.read_text().splitlines(), 1):
        if not line or line.startswith("#"):
            continue
        match = HASH_LINE.fullmatch(line)
        if not match:
            raise ValueError(f"{path}:{line_number}: invalid SHA-256 manifest line")
        digest, filename = match.groups()
        entry = filename.removesuffix(".zst").removesuffix(".xz")
        if entry not in expected or entry in hashes:
            raise ValueError(f"{path}:{line_number}: extra or duplicate firmware hash")
        hashes[entry] = (digest, filename)
    if set(hashes) != expected:
        raise ValueError(f"{path}: expected exactly {len(expected)} firmware hashes")
    return hashes


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def compressed_file_valid(path: Path, suffix: str) -> bool:
    command = ["zstd", "-t", "-q", str(path)] if suffix == ".zst" else ["xz", "-t", str(path)]
    try:
        result = subprocess.run(command, capture_output=True, check=False, timeout=30)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def trusted_root_file(path: Path, root: Path) -> bool:
    """Reject writable or linked paths between the trusted root and file."""
    relative = path.relative_to(root)
    for part in (*reversed(root.parents), root,
                 *(root / Path(*relative.parts[:index])
                          for index in range(1, len(relative.parts) + 1))):
        if part.is_symlink():
            return False
        metadata = part.stat()
        if metadata.st_uid != 0 or metadata.st_mode & 0o022:
            return False
    return True


def exact_vendor_failures(root: Path, hashes: dict[str, tuple[str, str]]) -> list[str]:
    """Reject unreviewed entries in each vendor directory named by the manifest."""
    expected_by_vendor: dict[str, set[str]] = {}
    for _, filename in hashes.values():
        vendor, basename = filename.split("/", 1)
        expected_by_vendor.setdefault(vendor, set()).add(basename)

    failures: list[str] = []
    for vendor, expected in sorted(expected_by_vendor.items()):
        directory = root / vendor
        if directory.is_symlink() or not directory.is_dir():
            failures.append(f"{vendor}: expected a real firmware directory")
            continue
        for item in sorted(directory.iterdir()):
            if item.name not in expected:
                failures.append(f"{vendor}/{item.name}: unreviewed firmware directory entry")
            elif item.is_symlink() or not item.is_file():
                failures.append(f"{vendor}/{item.name}: expected a regular firmware file")
    return failures


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--module", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--release", required=True, help="exact kernel release for the module and config")
    parser.add_argument("--firmware-dir", type=Path, default=Path("/lib/firmware"))
    parser.add_argument("--sha256-manifest", type=Path,
                        help="pin the exact installed bytes and compression suffix for every entry")
    parser.add_argument("--require-root-owned", action="store_true",
                        help="reject symlinks below the resolved firmware root and non-root-owned or group/world-writable paths")
    parser.add_argument("--exact-vendor-directories", action="store_true",
                        help="reject every extra file, link or subdirectory in manifest-named vendor directories; requires --sha256-manifest")
    args = parser.parse_args()
    if args.exact_vendor_directories and not args.sha256_manifest:
        parser.error("--exact-vendor-directories requires --sha256-manifest")
    for path in (args.manifest, args.module, args.config):
        if not path.is_file() or not path.stat().st_size:
            parser.error(f"missing or empty input: {path}")
    if not args.firmware_dir.is_dir():
        parser.error(f"missing firmware directory: {args.firmware_dir}")
    entries = manifest_paths(args.manifest)
    hashes = hash_manifest_paths(args.sha256_manifest, entries) if args.sha256_manifest else {}
    config = set(args.config.read_text().splitlines())
    if "CONFIG_FW_LOADER=y" not in config:
        raise ValueError("resolved config does not build the firmware loader")
    localversion = next((line.removeprefix('CONFIG_LOCALVERSION="').removesuffix('"')
                         for line in config if line.startswith('CONFIG_LOCALVERSION="')), None)
    if not localversion or not args.release.endswith(localversion):
        raise ValueError("kernel release does not match the resolved config localversion")
    vermagic = subprocess.run(["modinfo", "-F", "vermagic", str(args.module)],
                              capture_output=True, text=True, check=False)
    if vermagic.returncode or not vermagic.stdout.split() or vermagic.stdout.split()[0] != args.release:
        raise ValueError("module vermagic does not match the exact kernel release")
    metadata = subprocess.run(["modinfo", "-F", "firmware", str(args.module)],
                              capture_output=True, text=True, check=False)
    if metadata.returncode:
        raise ValueError(f"cannot read module firmware declarations: {metadata.stderr.strip()}")
    declared = set(metadata.stdout.splitlines())
    root = args.firmware_dir.resolve()
    if args.require_root_owned and not trusted_root_file(root, root):
        raise ValueError("firmware root is linked, not root-owned, or writable by non-root")
    failures: list[str] = []
    for entry in entries:
        if entry not in declared:
            failures.append(f"module does not declare {entry}")
        variants = [(suffix, root / (entry + suffix)) for suffix in ("", ".zst", ".xz")]
        existing = [(suffix, path) for suffix, path in variants if path.exists() or path.is_symlink()]
        if len(existing) != 1:
            failures.append(f"{entry}: expected exactly one plain/xz/zstd file, found {len(existing)}")
            continue
        suffix, path = existing[0]
        resolved = path.resolve()
        if not resolved.is_relative_to(root) or not resolved.is_file() or resolved.stat().st_size == 0:
            failures.append(f"{entry}: missing, empty, or escaping firmware file")
            continue
        if args.require_root_owned and not trusted_root_file(path, root):
            failures.append(f"{entry}: firmware path is linked, not root-owned, or writable by non-root")
        if hashes:
            actual_name = str(path.relative_to(root))
            expected_hash, expected_name = hashes[entry]
            if actual_name != expected_name:
                failures.append(f"{entry}: installed compression suffix differs from the pinned hash")
            elif sha256_file(path) != expected_hash:
                failures.append(f"{entry}: SHA-256 differs from the pinned file")
        if suffix:
            if "CONFIG_FW_LOADER_COMPRESS=y" not in config or COMPRESSED[suffix] not in config:
                failures.append(f"{entry}: {suffix} is unsupported by the resolved kernel config")
            if not compressed_file_valid(path, suffix):
                failures.append(f"{entry}: {suffix} payload is invalid, slow, or its decoder is unavailable")
    if args.exact_vendor_directories:
        failures.extend(exact_vendor_failures(root, hashes))
    if failures:
        for failure in failures:
            print(f"FAIL {failure}")
        return 1
    checks = "names, formats and compressed payloads"
    if hashes:
        checks += ", exact SHA-256 bytes"
    if args.require_root_owned:
        checks += ", root-owned paths"
    if args.exact_vendor_directories:
        checks += ", exact vendor directories"
    print(f"Verified {len(entries)} firmware files ({checks}) for {args.module.name}.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, UnicodeError, ValueError) as error:
        print(error, file=sys.stderr)
        sys.exit(1)
