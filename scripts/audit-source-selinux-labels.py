#!/usr/bin/env python3
"""Reject installed Portage temporary labels on a stopped, read-only source root.

This is a narrow migration preflight, not a replacement for the booted source
guest's full SELinux verifier. It reads saved security.selinux xattrs directly,
so it does not depend on the live ISO loading the source policy.
"""

import argparse
import errno
import json
import os
import stat
import sys
from pathlib import Path


MAX_ENTRIES = 2_000_000
XATTR = "security.selinux"


class LabelAuditError(Exception):
    """The source tree cannot be safely accepted for encrypted migration."""


def label_type(path: Path) -> bytes | None:
    try:
        raw = os.getxattr(path, XATTR, follow_symlinks=False)
    except OSError as error:
        if error.errno == errno.ENODATA:
            return None
        raise LabelAuditError(f"cannot read SELinux label on {path}: {error}") from error
    parts = raw.rstrip(b"\x00").split(b":", 3)
    if len(parts) < 3 or not all(parts[:3]):
        raise LabelAuditError(f"malformed SELinux label on {path}")
    return parts[2]


def audit(root: Path) -> dict[str, int]:
    info = root.lstat()
    if not stat.S_ISDIR(info.st_mode) or root.is_symlink():
        raise LabelAuditError("source root is not a real directory")
    device = info.st_dev
    roots = [root / "etc", root / "usr"]
    opt = root / "opt"
    if opt.exists() or opt.is_symlink():
        roots.append(opt)
    for path in roots:
        child = path.lstat()
        if (not stat.S_ISDIR(child.st_mode) or path.is_symlink() or
                child.st_dev != device or label_type(path) is None):
            raise LabelAuditError(f"installed root is missing, linked, mounted or unlabeled: {path}")

    pending = roots[:]
    entries = 0
    unlabeled = 0
    stale: list[str] = []
    while pending:
        path = pending.pop()
        entry = path.lstat()
        if entry.st_dev != device:
            raise LabelAuditError(f"installed tree crosses another filesystem: {path}")
        entries += 1
        if entries > MAX_ENTRIES:
            raise LabelAuditError("installed tree exceeds reviewed entry limit")
        kind = label_type(path)
        if kind is None:
            unlabeled += 1
        elif kind == b"portage_tmp_t":
            stale.append(str(path.relative_to(root)))
        if stat.S_ISDIR(entry.st_mode):
            with os.scandir(path) as stream:
                pending.extend(Path(child.path) for child in stream)
    if stale:
        raise LabelAuditError(
            f"{len(stale)} installed paths retain portage_tmp_t; first paths: "
            + json.dumps(stale[:8], ensure_ascii=True)
        )
    if unlabeled:
        raise LabelAuditError(f"{unlabeled} installed paths lack security.selinux labels")
    return {"checked_entries": entries, "unlabeled_entries": unlabeled,
            "portage_tmp_entries": 0}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="read-only mounted source root")
    args = parser.parse_args()
    try:
        print(json.dumps(audit(args.root), sort_keys=True))
    except (LabelAuditError, OSError) as error:
        print(f"Source SELinux label audit failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
