#!/usr/bin/env python3
"""Full signer-host audit of the fixed i6300esb watchdog B candidate.

Reuse the hash-pinned force-off auditor's sealed-media, dm-verity, module,
SELinux metadata and FUSE checks. Only the independently reviewed generation
pins and the exact B content delta differ. No signature is made here.
"""

import argparse
import hashlib
import json
import os
import stat
import sys
import tarfile
import types
from pathlib import Path


HERE = Path(__file__).resolve().parent
REVIEWED_AUDITOR_SHA256 = "6b1a4e31282e10baa1ac41235957ee3b98af94903166c2527480dc7ba6a2fe41"
RELEASE = "7.3.0-gentoo-u20261028PAMD4HVZCWDT-strict"
MANIFEST_SHA256 = "6b04036dc03379c5d4253fb820e78ca62ad030252178472d0877a2c012d71e34"
MODULE_ARCHIVE_SHA256 = "bd3980b3ae0a8df9faa3b776023fc3fae76f8b696a5a1bc4abe4dc4f51d9fa42"
MODULE_CERT_SHA256 = "f8549ac0fb2d62d2724c8e53536e9042ffa26fbdeb434ab4b2af4bfbbe0a8526"
COMMON_ENTRIES = 742246
PROFILES = {
    "old": {
        "data_sha256": "78391e152575faf3bba9e43f542f27991e5fa5e4bd2dfa2f670af39133f1c0ee",
        "tree_sha256": "e66c84cee881d085f75ed674bff682e2a5352ec228a1223961d055df8c45f1bc",
        "salt": "8de12966e1d971edb02018352c728a6d6fcc22c7ce74bcc79f50a6fc59028396",
        "root_hash": "c34c00895e3bd0e0ed3434e3ecef14d726ace4c7b7a975b0bda853cdca62318a",
    },
    "new": {
        "data_sha256": "d4a8cd5eb660c3e5e6f41cb24a3f44348822a698e6406d4ab334e3c9a86c0c90",
        "tree_sha256": "00df368e45b62c9d64546810c3a9b78544aa7067d61c0a2c156599dfa639f8d1",
        "salt": "2eead880ad3bf266f089f280fddbb0efef752b9844c10562c7a049dcf81113b5",
        "root_hash": "0f8a797434afd3c917c5b3671959dd9e112f3dc839037a5195c8a2fa311223e6",
    },
}
FSVERITY_MEASUREMENTS = {
    "old.hash": "7e7d413687b5182d9a7729702a1620dafc984aba2f7f18e142017cf36abbce32",
    "new.hash": "a6533e31b19cda5ce5eb234f2d5ad40cb304e6ccbec01ede82cfb7ba735d8074",
    "modules.tar": "49cf81775d4f9ebde37c35bcc5abbe9e6986df0b6947d3145ba262b640d7d363",
}


class WatchdogAuditError(Exception):
    """The B candidate differs from this reviewed watchdog generation."""


def reviewed_auditor():
    path = HERE / "audit-physical-forceoff-b-host-presign.py"
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        before = os.fstat(fd)
        source = os.read(fd, 1024 * 1024 + 1)
        after = os.fstat(fd)
    finally:
        os.close(fd)
    identity = lambda item: (item.st_dev, item.st_ino, item.st_size,
                             item.st_mtime_ns, item.st_ctime_ns)
    if (not stat.S_ISREG(before.st_mode) or before.st_uid != os.geteuid() or
            before.st_nlink != 1 or before.st_mode & 0o022 or
            not 0 < before.st_size <= 1024 * 1024 or
            len(source) != before.st_size or identity(before) != identity(after) or
            hashlib.sha256(source).hexdigest() != REVIEWED_AUDITOR_SHA256):
        raise WatchdogAuditError("reviewed force-off auditor source differs")
    module = types.ModuleType("reviewed_forceoff_audit")
    module.__file__ = str(path)
    exec(compile(source, str(path), "exec"), module.__dict__)
    return module


CORE = reviewed_auditor()
CORE.RELEASE = RELEASE
CORE.MODULE_ROOT = Path("usr/lib/modules") / RELEASE
CORE.MANIFEST_SHA256 = MANIFEST_SHA256
CORE.MODULE_ARCHIVE_SHA256 = MODULE_ARCHIVE_SHA256
CORE.MODULE_CERT_SHA256 = MODULE_CERT_SHA256
CORE.PROFILES = PROFILES
CORE.FSVERITY_MEASUREMENTS = FSVERITY_MEASUREMENTS


def compare_views(old: Path, new: Path, archive: Path) -> int:
    if (old / "etc/fstab").read_bytes() != (new / "etc/fstab").read_bytes():
        raise WatchdogAuditError("fstab changed between the two B roots")
    expected_release = (old / "usr/lib/os-release").read_bytes()
    for before, after in (
        (b'B-trial-20261028', b'B-wdt-trial-20261028'),
        (b'B-20261028', b'B-WDT-20261028'),
    ):
        if expected_release.count(before) != 1:
            raise WatchdogAuditError("old B release marker differs")
        expected_release = expected_release.replace(before, after)
    if (new / "usr/lib/os-release").read_bytes() != expected_release:
        raise WatchdogAuditError("new B release marker differs")
    members = CORE.checked_members(archive)
    expected_diff = {
        f"Files {old / 'usr/lib/os-release'} and {new / 'usr/lib/os-release'} differ",
        f"Only in {new / 'usr/lib/modules'}: {RELEASE}",
    }
    CORE.BASE.compare_output(
        ["diff", "-qr", "--no-dereference", "--", str(old), str(new)],
        expected_diff, 1)
    expected_rsync = {">f.st...... usr/lib/os-release", ".d..t...... usr/lib/modules/"}
    expected_rsync.update("*deleting   " + member.name +
                          ("/" if member.isdir() else "") for member in members)
    CORE.BASE.compare_output(
        ["rsync", "-aHAXn", "--delete", "--numeric-ids", "--itemize-changes",
         "--", f"{old}/", f"{new}/"], expected_rsync, 0)
    count = CORE.compare_metadata(old, new)
    if count != COMMON_ENTRIES:
        raise WatchdogAuditError(f"common B metadata entry count differs: {count}")
    CORE.compare_modules(archive, new, members)
    return count


CORE.compare_views = compare_views


def audit(args: argparse.Namespace) -> dict:
    report = CORE.audit(args)
    if (report.get("result") != "host-forceoff-b-presign-gate" or
            report.get("common_entries") != COMMON_ENTRIES or
            report.get("module_entries") != 47 or
            report.get("new_root_hash") != PROFILES["new"]["root_hash"]):
        raise WatchdogAuditError("reviewed host audit report differs")
    report["result"] = "host-watchdog-b-presign-gate"
    report["manifest_sha256"] = MANIFEST_SHA256
    report["kernel_release"] = RELEASE
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--fuse2fs", type=Path, required=True)
    parser.add_argument("--fsverity", type=Path, required=True)
    parser.add_argument("--fsverity-library", type=Path, required=True)
    args = parser.parse_args()
    try:
        os.umask(0o077)
        print(json.dumps(audit(args), sort_keys=True))
        return 0
    except (WatchdogAuditError, CORE.ForceoffAuditError, CORE.BASE.PresignError,
            CORE.HOST.AuditError, CORE.CANDIDATE.CandidateError, OSError,
            ValueError, KeyError, TypeError, UnicodeError, tarfile.TarError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
