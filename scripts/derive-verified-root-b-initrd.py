#!/usr/bin/env python3
"""Derive one inspectable service-v2 VM initrd from the approved service-v1 archive.

Only six equal-length CPIO member payloads and one equal-length member name
change. Every other byte of the expanded archive stays identical. This is a
VM trial builder, not an approval or signing operation.
"""

import argparse
import hashlib
import importlib.util
import json
import os
import stat
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
VERIFIER_PATH = ROOT / "scripts/verify-verified-root-initrd.py"
SPEC = importlib.util.spec_from_file_location("verified_root_initrd_verifier", VERIFIER_PATH)
assert SPEC and SPEC.loader
VERIFIER = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = VERIFIER
SPEC.loader.exec_module(VERIFIER)
APPROVALS = ROOT / "config/verified-root/approved-initrds.json"
V1_MANIFEST = "etc/gentooshit-verified-root/service-v1.manifest"
V2_MANIFEST = "etc/gentooshit-verified-root/service-v2.manifest"
PATCHES = {
    V1_MANIFEST: ROOT / "config/verified-root/service-v2.manifest",
    "usr/bin/open-verified-gentoo-root-trial.sh":
        ROOT / "scripts/verified-root-v2/open-verified-gentoo-root-trial.sh",
    "usr/bin/prepare-verified-gentoo-resolver-trial.sh":
        ROOT / "scripts/verified-root-v2/prepare-verified-gentoo-resolver-trial.sh",
    "usr/bin/mount-verified-gentoo-state-trial.sh":
        ROOT / "scripts/verified-root-v2/mount-verified-gentoo-state-trial.sh",
    "var/lib/dracut/hooks/pre-pivot/40-gentooshit-verified-resolver.sh":
        ROOT / "scripts/verified-root-v2/verified-gentoo-resolver-trial-pre-pivot.sh",
    "var/lib/dracut/hooks/pre-pivot/99-gentooshit-verified-gentoo-root.sh":
        ROOT / "scripts/verified-root-v2/verified-gentoo-root-trial-pre-pivot.sh",
}


class DeriveError(Exception):
    """The source or candidate is outside the reviewed VM transformation."""


def derive(archive: bytes) -> bytes:
    before = VERIFIER.parse_newc(archive)
    if V2_MANIFEST in before or not PATCHES.keys() <= before.keys():
        raise DeriveError("source archive has an unexpected service manifest or missing hook")
    changed = bytearray(archive)
    seen: set[str] = set()
    offset = 0
    while True:
        if archive[offset:offset + 6] != b"070701":
            raise DeriveError("source CPIO entry changed during derivation")
        name_size = int(archive[offset + 94:offset + 102], 16)
        file_size = int(archive[offset + 54:offset + 62], 16)
        name_start = offset + 110
        name_end = name_start + name_size - 1
        name = archive[name_start:name_end].decode("utf-8")
        data_start = VERIFIER.align4(name_end + 1)
        data_end = data_start + file_size
        offset = VERIFIER.align4(data_end)
        if name == "TRAILER!!!":
            break
        if name not in PATCHES:
            continue
        replacement = PATCHES[name].read_bytes()
        if len(replacement) != file_size:
            raise DeriveError(f"replacement changes CPIO member size: {name}")
        changed[data_start:data_end] = replacement
        if name == V1_MANIFEST:
            new_name = V2_MANIFEST.encode()
            if len(new_name) != name_end - name_start:
                raise DeriveError("new manifest changes CPIO name size")
            changed[name_start:name_end] = new_name
        seen.add(name)
    if seen != PATCHES.keys():
        raise DeriveError("not every reviewed service hook was replaced")
    result = bytes(changed)
    after = VERIFIER.parse_newc(result)
    if len(after) != len(before) or V1_MANIFEST in after or V2_MANIFEST not in after:
        raise DeriveError("derived archive has a malformed member inventory")
    for old_name, member in before.items():
        new_name = V2_MANIFEST if old_name == V1_MANIFEST else old_name
        other = after[new_name]
        if member != other:
            raise DeriveError(f"CPIO metadata or offsets changed: {old_name}")
        if old_name not in PATCHES and (
                archive[member.offset:member.offset + member.size] !=
                result[other.offset:other.offset + other.size]):
            raise DeriveError(f"unselected CPIO member changed: {old_name}")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        manifest = (ROOT / "config/verified-root/service-v1.manifest").read_text().splitlines()
        luks_uuid = manifest[1].removeprefix("luks_uuid=")
        filesystem_uuid = manifest[2].removeprefix("filesystem_uuid=")
        VERIFIER.verify(args.base, "service-v1", luks_uuid, filesystem_uuid)
        compressed = VERIFIER.bounded_file(args.base)
        if hashlib.sha256(compressed).hexdigest() != json.loads(APPROVALS.read_text())[
                "profiles"]["service-v1"]["initrd_sha256"]:
            raise DeriveError("base archive no longer matches the approved VM pin")
        expanded = derive(VERIFIER.decompress_zstd(compressed))
        packed = subprocess.run(["zstd", "-q", "-T1", "-3", "-c"], input=expanded,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                check=False)
        if packed.returncode or not 0 < len(packed.stdout) <= VERIFIER.MAX_COMPRESSED:
            raise DeriveError("zstd failed to produce a bounded derived archive")
        parent = args.output.parent
        info = parent.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or
                stat.S_IMODE(info.st_mode) != 0o700):
            raise DeriveError("output directory must be an owned private 0700 directory")
        fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            with os.fdopen(fd, "wb") as output:
                output.write(packed.stdout)
                output.flush()
                os.fsync(output.fileno())
        except OSError:
            args.output.unlink(missing_ok=True)
            raise
        report = {"initrd_sha256": hashlib.sha256(packed.stdout).hexdigest(),
                  "expanded_sha256": hashlib.sha256(expanded).hexdigest(),
                  "members": len(VERIFIER.parse_newc(expanded)),
                  "patched_members": len(PATCHES)}
        print(json.dumps(report, sort_keys=True))
        return 0
    except (OSError, ValueError, KeyError, TypeError, VERIFIER.InitrdError, DeriveError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
