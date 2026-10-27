#!/usr/bin/env python3
"""Bind selected firmware paths to a pinned WHENCE license, without blobs."""

import argparse
import hashlib
import re
from pathlib import Path


def regular_input(path: Path, max_bytes: int) -> bytes:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > max_bytes:
        raise ValueError(f"missing, linked or oversized input: {path}")
    return path.read_bytes()


def verify(whence: Path, manifest: Path, license_file: Path,
           driver: str, license_name: str, license_sha256: str) -> int:
    whence_text = regular_input(whence, 8 * 1024 * 1024).decode("utf-8")
    manifest_text = regular_input(manifest, 64 * 1024).decode("utf-8")
    license_bytes = regular_input(license_file, 1024 * 1024)
    if license_file.name != license_name:
        raise ValueError(f"license filename differs from {license_name}")
    actual_hash = hashlib.sha256(license_bytes).hexdigest()
    if actual_hash != license_sha256:
        raise ValueError(f"license text SHA-256 changed: {actual_hash}")

    paths = [line.strip() for line in manifest_text.splitlines()
             if line.strip() and not line.lstrip().startswith("#")]
    if not paths or len(paths) != len(set(paths)):
        raise ValueError("manifest is empty or has duplicate paths")
    for path in paths:
        if (not re.fullmatch(r"[A-Za-z0-9_./+-]+", path)
                or path.startswith("/") or path != Path(path).as_posix()
                or ".." in Path(path).parts):
            raise ValueError(f"unsafe firmware path: {path}")

    occurrences: dict[str, list[tuple[str, str]]] = {path: [] for path in paths}
    for block in re.split(r"(?m)^-{10,}\s*$", whence_text):
        file_lines = re.findall(r"(?m)^File: (\S+)\s*$", block)
        selected = [path for path in file_lines if path in occurrences]
        if not selected:
            continue
        drivers = re.findall(r"(?m)^Driver: (\S+)", block)
        if len(drivers) != 1:
            raise ValueError("selected firmware is in an ambiguous WHENCE block")
        expected_license = f"Licence: Redistributable. See {license_name} for details."
        expected_spdx = f"SPDX-License-Identifier: LicenseRef-{license_name}"
        if (block.splitlines().count(expected_license) != 1
                or block.splitlines().count(expected_spdx) != 1):
            raise ValueError(f"WHENCE license markers changed for {drivers[0]}")
        for path in selected:
            occurrences[path].append((drivers[0], license_name))

    for path, matches in occurrences.items():
        if matches != [(driver, license_name)]:
            raise ValueError(f"{path}: expected one {driver}/{license_name} mapping, got {matches}")
    return len(paths)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--whence", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--license-file", type=Path, required=True)
    parser.add_argument("--driver", required=True)
    parser.add_argument("--license-name", required=True)
    parser.add_argument("--license-sha256", required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9-]+", args.driver):
        parser.error("invalid driver name")
    if not re.fullmatch(r"LICENSE\.[A-Za-z0-9._-]+", args.license_name):
        parser.error("invalid license name")
    if not re.fullmatch(r"[0-9a-f]{64}", args.license_sha256):
        parser.error("invalid SHA-256 digest")
    try:
        count = verify(args.whence, args.manifest, args.license_file,
                       args.driver, args.license_name, args.license_sha256)
    except (OSError, UnicodeError, ValueError) as error:
        parser.exit(1, f"firmware license gate: {error}\n")
    print(f"PASS: {count} selected paths map to {args.driver}/{args.license_name}; "
          f"license SHA-256 {args.license_sha256}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
