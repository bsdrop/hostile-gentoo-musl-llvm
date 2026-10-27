#!/usr/bin/env python3
"""Check that candidate loadable modules advertise reviewed PCI devices.

Read modules.alias from the *candidate* installed kernel, not the running
host's kernel unless that is the candidate. This does not load any module.
"""

import argparse
import fnmatch
import os
import re
import stat
import sys
from pathlib import Path


BDF = re.compile(r"[0-9a-fA-F]{4}:[0-9a-fA-F]{2}:[0-9a-fA-F]{2}\.[0-7]\Z")
MODALIAS = re.compile(
    r"pci:v[0-9a-fA-F]{8}d[0-9a-fA-F]{8}sv[0-9a-fA-F]{8}"
    r"sd[0-9a-fA-F]{8}bc[0-9a-fA-F]{2}sc[0-9a-fA-F]{2}i[0-9a-fA-F]{2}\Z"
)
MODULE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\Z")
EXACT_DEVICE = re.compile(r"PCI:V[0-9A-F]{8}D[0-9A-F]{8}SV")
MAX_ALIASES = 32 * 1024 * 1024


class AliasError(Exception):
    """The candidate alias file or requested device is invalid."""


def read_alias_file(path: Path) -> list[tuple[str, str]]:
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or before.st_size > MAX_ALIASES:
            raise AliasError("modules.alias must be a regular file of at most 32 MiB")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            data = stream.read(MAX_ALIASES + 1)
        if len(data) > MAX_ALIASES:
            raise AliasError("modules.alias exceeds 32 MiB")
        after = os.fstat(fd)
        identity = lambda info: (info.st_dev, info.st_ino, info.st_size,
                                 info.st_mtime_ns, info.st_ctime_ns)
        if identity(before) != identity(after):
            raise AliasError("modules.alias changed while reading")
    finally:
        os.close(fd)
    try:
        source = data.decode("ascii")
    except UnicodeDecodeError as error:
        raise AliasError("modules.alias contains non-ASCII bytes") from error
    patterns = []
    for number, line in enumerate(source.splitlines(), 1):
        if not line.startswith("alias pci:"):
            continue
        parts = line.split()
        if len(parts) != 3 or not MODULE.fullmatch(parts[2]):
            raise AliasError(f"modules.alias:{number}: malformed PCI alias")
        patterns.append((parts[1].upper(), parts[2].replace("-", "_").lower()))
    if not patterns:
        raise AliasError("modules.alias contains no PCI module aliases")
    return patterns


def read_sysfs_modalias(bdf: str) -> str:
    path = Path("/sys/bus/pci/devices") / bdf / "modalias"
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        raw = os.read(fd, 513)
    finally:
        os.close(fd)
    if len(raw) > 512:
        raise AliasError(f"{bdf}: PCI modalias exceeds 512 bytes")
    try:
        value = raw.decode("ascii").removesuffix("\n")
    except UnicodeDecodeError as error:
        raise AliasError(f"{bdf}: non-ASCII PCI modalias") from error
    if not MODALIAS.fullmatch(value):
        raise AliasError(f"{bdf}: malformed PCI modalias")
    return value


def parse_request(raw: str, *, device: bool) -> tuple[str, str, str]:
    if "=" not in raw:
        raise AliasError("expected BDF=MODULE or MODALIAS=MODULE")
    label, module = raw.rsplit("=", 1)
    if not MODULE.fullmatch(module):
        raise AliasError(f"invalid module name: {module}")
    if device:
        if not BDF.fullmatch(label):
            raise AliasError(f"invalid PCI address: {label}")
        return label.lower(), read_sysfs_modalias(label.lower()), module.replace("-", "_").lower()
    if not MODALIAS.fullmatch(label):
        raise AliasError("invalid supplied PCI modalias")
    return label, label, module.replace("-", "_").lower()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--alias-file", type=Path, required=True,
                        help="modules.alias from the installed candidate kernel")
    parser.add_argument("--device", action="append", default=[], metavar="BDF=MODULE",
                        help="currently visible PCI address and expected loadable module")
    parser.add_argument("--modalias", action="append", default=[], metavar="ALIAS=MODULE",
                        help="saved exact PCI modalias and expected loadable module")
    args = parser.parse_args()
    if not args.device and not args.modalias:
        parser.error("provide at least one --device or --modalias")
    try:
        patterns = read_alias_file(args.alias_file)
        requests = [parse_request(item, device=True) for item in args.device]
        requests += [parse_request(item, device=False) for item in args.modalias]
        if len({label for label, _, _ in requests}) != len(requests):
            raise AliasError("duplicate PCI device or modalias request")
    except (AliasError, OSError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    failed = False
    for label, modalias, expected in requests:
        matching = [(pattern, module) for pattern, module in patterns
                    if fnmatch.fnmatchcase(modalias.upper(), pattern)]
        matches = sorted({module for _, module in matching})
        if expected in matches:
            exact = any(module == expected and EXACT_DEVICE.match(pattern)
                        for pattern, module in matching)
            scope = "exact-device-id" if exact else "wildcard-device-id"
            print(f"OK {label}: {expected} has a matching PCI alias "
                  f"(claim={scope}); "
                  f"candidates={','.join(matches)}")
        else:
            print(f"FAIL {label}: {expected} has no matching loadable-module alias; "
                  f"candidates={','.join(matches) or 'none'}")
            failed = True
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
