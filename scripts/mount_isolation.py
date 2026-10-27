"""Check that a reviewed filesystem has one genuinely read-only mount.

Linux exposes separate VFS mount and filesystem superblock flags in
/proc/self/mountinfo. A read-only bind can leave the superblock writable.
This check is limited to the caller's mount namespace.
"""

import os
import re
from pathlib import Path
from typing import Iterable


class MountIsolationError(ValueError):
    """The selected mount is writable or has another visible mount alias."""


ESCAPE = re.compile(r"\\([0-7]{3})")


def _path(value: str) -> str:
    if re.search(r"\\(?![0-7]{3})", value):
        raise MountIsolationError("mountinfo contains a malformed escaped path")
    return ESCAPE.sub(lambda match: chr(int(match[1], 8)), value)


def inspect_mountinfo(lines: Iterable[str], target: Path,
                      device: tuple[int, int], fstype: str) -> tuple:
    """Return the sole matching mount's identity, or fail closed."""
    matches = []
    for number, line in enumerate(lines, 1):
        if number > 100000 or len(line) > 65536:
            raise MountIsolationError("mountinfo exceeds inspection limit")
        before, separator, after = line.rstrip("\n").partition(" - ")
        fields, tail = before.split(), after.split()
        if not separator or len(fields) < 6 or len(tail) != 3:
            raise MountIsolationError(f"malformed mountinfo record {number}")
        if not fields[0].isdigit() or not re.fullmatch(r"[0-9]+:[0-9]+", fields[2]):
            raise MountIsolationError(f"malformed mountinfo device at record {number}")
        major, minor = (int(item) for item in fields[2].split(":"))
        if (major, minor) != device:
            continue
        mountpoint = _path(fields[4])
        root = _path(fields[3])
        matches.append((int(fields[0]), mountpoint, root, tail[0], fields[5],
                        tail[2], tail[1]))
    if len(matches) != 1 or matches[0][1] != str(target):
        raise MountIsolationError("filesystem has another mount in this namespace")
    record = matches[0]
    if record[3] != fstype:
        raise MountIsolationError("mountinfo filesystem differs from reviewed mount")
    vfs_options, super_options = set(record[4].split(",")), set(record[5].split(","))
    if ({"ro", "rw"} & vfs_options) != {"ro"}:
        raise MountIsolationError("reviewed mount is not read-only at the VFS layer")
    if ({"ro", "rw"} & super_options) != {"ro"}:
        raise MountIsolationError("filesystem superblock remains writable")
    return record


def check_exclusive_readonly_mount(target: Path, fstype: str) -> tuple:
    identity = target.stat().st_dev
    device = (os.major(identity), os.minor(identity))
    with Path("/proc/self/mountinfo").open(encoding="utf-8", errors="surrogateescape") as stream:
        return inspect_mountinfo(stream, target, device, fstype)
