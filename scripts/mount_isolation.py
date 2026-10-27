"""Check that a reviewed filesystem has one genuinely read-only mount.

Linux exposes separate VFS mount and filesystem superblock flags in
/proc/self/mountinfo. A read-only bind can leave the superblock writable.
This check is limited to the caller's mount namespace.
"""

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


def inspect_mountinfo(lines: Iterable[str], target: Path, fstype: str) -> tuple:
    """Return the sole matching mount's identity, or fail closed."""
    records = []
    for number, line in enumerate(lines, 1):
        if number > 100000 or len(line) > 65536:
            raise MountIsolationError("mountinfo exceeds inspection limit")
        before, separator, after = line.rstrip("\n").partition(" - ")
        fields, tail = before.split(), after.split()
        if not separator or len(fields) < 6 or len(tail) != 3:
            raise MountIsolationError(f"malformed mountinfo record {number}")
        if not fields[0].isdigit() or not re.fullmatch(r"[0-9]+:[0-9]+", fields[2]):
            raise MountIsolationError(f"malformed mountinfo device at record {number}")
        mountpoint = _path(fields[4])
        root = _path(fields[3])
        major, minor = (int(item) for item in fields[2].split(":"))
        records.append((int(fields[0]), mountpoint, root, tail[0], fields[5],
                        tail[2], tail[1], (major, minor)))
    selected = [record for record in records if record[1] == str(target)]
    if len(selected) != 1:
        raise MountIsolationError("expected exactly one target mount in this namespace")
    record = selected[0]
    aliases = [item for item in records if item[7] == record[7]]
    if len(aliases) != 1:
        raise MountIsolationError("filesystem has another mount in this namespace")
    child_prefix = str(target).rstrip("/") + "/"
    if any(item[1].startswith(child_prefix) for item in records):
        raise MountIsolationError("reviewed mount has a submount in this namespace")
    if record[3] != fstype:
        raise MountIsolationError("mountinfo filesystem differs from reviewed mount")
    vfs_options, super_options = set(record[4].split(",")), set(record[5].split(","))
    if ({"ro", "rw"} & vfs_options) != {"ro"}:
        raise MountIsolationError("reviewed mount is not read-only at the VFS layer")
    if ({"ro", "rw"} & super_options) != {"ro"}:
        raise MountIsolationError("filesystem superblock remains writable")
    return record


def check_exclusive_readonly_mount(target: Path, fstype: str) -> tuple:
    with Path("/proc/self/mountinfo").open(encoding="utf-8", errors="surrogateescape") as stream:
        return inspect_mountinfo(stream, target, fstype)
