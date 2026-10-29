#!/usr/bin/env python3
"""Reject temporary or missing SELinux labels on a stopped, read-only source.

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
MAX_DEPTH = 256
EXAMPLE_LIMIT = 8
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


def child_paths(stream):
    for child in stream:
        yield Path(child.path)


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

    entries = 0
    unlabeled = stale = 0
    unlabeled_examples: list[str] = []
    stale_examples: list[str] = []
    # Keep one scandir iterator per directory depth. A directory with very
    # many children never becomes a giant pending-path list in live ISO RAM.
    stack = [(iter(roots), None)]
    try:
        while stack:
            paths, stream = stack[-1]
            try:
                path = next(paths)
            except StopIteration:
                stack.pop()
                if stream is not None:
                    stream.close()
                continue
            entry = path.lstat()
            if entry.st_dev != device:
                raise LabelAuditError(f"installed tree crosses another filesystem: {path}")
            entries += 1
            if entries > MAX_ENTRIES:
                raise LabelAuditError("installed tree exceeds reviewed entry limit")
            kind = label_type(path)
            if kind is None:
                unlabeled += 1
                if len(unlabeled_examples) < EXAMPLE_LIMIT:
                    unlabeled_examples.append(str(path.relative_to(root)))
            elif kind == b"portage_tmp_t":
                stale += 1
                if len(stale_examples) < EXAMPLE_LIMIT:
                    stale_examples.append(str(path.relative_to(root)))
            if stat.S_ISDIR(entry.st_mode):
                if len(stack) >= MAX_DEPTH:
                    raise LabelAuditError("installed tree exceeds reviewed directory depth")
                child_stream = os.scandir(path)
                stack.append((child_paths(child_stream), child_stream))
    finally:
        for _, stream in stack:
            if stream is not None:
                stream.close()
    problems = []
    if stale:
        problems.append(
            f"{stale} installed paths retain portage_tmp_t; first paths: "
            + json.dumps(stale_examples, ensure_ascii=True)
        )
    if unlabeled:
        problems.append(
            f"{unlabeled} installed paths lack security.selinux labels; first paths: "
            + json.dumps(unlabeled_examples, ensure_ascii=True)
        )
    if problems:
        raise LabelAuditError("; ".join(problems))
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
