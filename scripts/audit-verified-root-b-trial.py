#!/usr/bin/env python3
"""Audit the exact A-to-B VM root change on read-only dm-verity mounts.

Use normal SELinux mounts for metadata and separate, context-overridden
dm-verity mounts for byte comparison.  The latter make shadow_t readable
without relaxing the installed SELinux policy.  This is a VM trial audit,
not a production signing or reproducible-build attestation.
"""

import argparse
import hashlib
import json
import re
import stat
import subprocess
import sys
from pathlib import Path


A_HASH = "0008a8098c16a499d47bb977e15288bcf553405b41138ef267b8da22a233de64"
B_HASH = "4621f49468f62ac5c38dcdb7fcafaabd4e0f8842df4b8743cd6a5dc6bb58a441"
CHANGED = "usr/lib/os-release"
APPEND = b'\nGENTOOSHIT_VERIFIED_RELEASE="B-trial-20261027"\n'
EXPECTED_METADATA = f">f.st...... {CHANGED}\n"


class AuditError(Exception):
    """A mount, tool, or comparison did not match the reviewed trial."""


def run(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, check=False)


def checked_mount(root: Path, expected_hash: str, *, neutral: bool) -> dict[str, str]:
    if not root.is_dir() or root.is_symlink() or not root.is_absolute():
        raise AuditError(f"not an absolute real directory: {root}")
    result = run(["findmnt", "-J", "-R", "-M", str(root),
                  "-o", "TARGET,SOURCE,FSTYPE,OPTIONS"])
    if result.returncode:
        raise AuditError(f"findmnt failed for {root}: {result.stderr.strip()}")
    filesystems = json.loads(result.stdout).get("filesystems", [])
    if len(filesystems) != 1 or "children" in filesystems[0]:
        raise AuditError(f"root is not one mount without submounts: {root}")
    record = filesystems[0]
    source = record.get("source", "")
    options = set(record.get("options", "").split(","))
    required = {"ro", "nosuid", "nodev", "noexec", "norecovery"}
    if (record.get("target") != str(root) or record.get("fstype") != "ext4" or
            not source.startswith("/dev/mapper/") or not required <= options):
        raise AuditError(f"unsafe ext4 audit mount: {root}")
    contexts = [option for option in options if option.startswith("context=")]
    if contexts != (["context=system_u:object_r:mnt_t"] if neutral else []):
        raise AuditError(f"unexpected SELinux mount context: {root}")
    mapper = source.removeprefix("/dev/mapper/")
    status = run(["veritysetup", "status", mapper])
    if status.returncode:
        raise AuditError(f"dm-verity status failed for {mapper}")
    checks = (r"^\s*type:\s+VERITY\s*$", r"^\s*status:\s+verified\s*$",
              r"^\s*mode:\s+readonly\s*$", r"^\s*hash name:\s+sha256\s*$",
              rf"^\s*root hash:\s+{expected_hash}\s*$")
    if any(not re.search(pattern, status.stdout, re.MULTILINE) for pattern in checks):
        raise AuditError(f"dm-verity mapping differs from pinned {expected_hash}: {mapper}")
    return {"mount": str(root), "mapper": mapper, "root_hash": expected_hash}


def audit(old_labeled: Path, new_labeled: Path,
          old_content: Path, new_content: Path) -> dict:
    enforced = run(["getenforce"])
    if enforced.returncode or enforced.stdout.strip() != "Enforcing":
        raise AuditError("SELinux must remain Enforcing during the audit")
    mounts = [checked_mount(old_labeled, A_HASH, neutral=False),
              checked_mount(new_labeled, B_HASH, neutral=False),
              checked_mount(old_content, A_HASH, neutral=True),
              checked_mount(new_content, B_HASH, neutral=True)]
    if len({mount["mapper"] for mount in mounts}) != 4:
        raise AuditError("four independent dm-verity mappings are required")

    contents: list[bytes] = []
    for root in (old_labeled, new_labeled, old_content, new_content):
        path = root / CHANGED
        if not stat.S_ISREG(path.lstat().st_mode):
            raise AuditError(f"expected a regular os-release file: {path}")
    for root in (old_content, new_content):
        contents.append((root / CHANGED).read_bytes())
    if contents[1] != contents[0] + APPEND:
        raise AuditError("B os-release is not precisely the reviewed A content plus marker")

    difference = run(["diff", "-qr", "--no-dereference", "--",
                      str(old_content), str(new_content)])
    expected_difference = (f"Files {old_content / CHANGED} and "
                           f"{new_content / CHANGED} differ\n")
    if difference.returncode != 1 or difference.stdout != expected_difference or difference.stderr:
        raise AuditError("complete byte/tree comparison differs from the one-file trial: "
                         f"exit={difference.returncode}, out={difference.stdout[:500]!r}, "
                         f"err={difference.stderr[:500]!r}")

    metadata = run(["rsync", "-aHAXn", "--delete", "--numeric-ids",
                    "--itemize-changes", "--", f"{old_labeled}/", f"{new_labeled}/"])
    if metadata.returncode or metadata.stdout != EXPECTED_METADATA or metadata.stderr:
        raise AuditError("SELinux/xattr/ACL/ownership/hardlink metadata differs from the "
                         f"one-file trial: exit={metadata.returncode}, "
                         f"out={metadata.stdout[:500]!r}, err={metadata.stderr[:500]!r}")
    return {"result": "verified-one-file-change", "mounts": mounts,
            "changed_path": CHANGED,
            "old_file_sha256": hashlib.sha256(contents[0]).hexdigest(),
            "new_file_sha256": hashlib.sha256(contents[1]).hexdigest(),
            "old_file_bytes": len(contents[0]), "new_file_bytes": len(contents[1]),
            "content_comparison": "diff -qr --no-dereference, exact one-file output",
            "metadata_comparison": "rsync -aHAXn --delete, exact one-file output"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("old-labeled", "new-labeled", "old-content", "new-content"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = audit(args.old_labeled, args.new_labeled,
                       args.old_content, args.new_content)
        print(json.dumps(result, sort_keys=True))
        return 0
    except (AuditError, OSError, ValueError, KeyError, TypeError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
