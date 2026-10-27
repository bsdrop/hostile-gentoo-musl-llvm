#!/usr/bin/env python3
"""Audit sealed A/B VM images on the signer host before signing service-v2.

The four files must live in a private read-only Btrfs subvolume.  Hash trees
must have working fs-verity; full ext4 images are checked by dm-verity both
before and after inspection.  This VM profile pins its parser executables,
hash trees and dm-verity roots; it does not certify build provenance.
"""

import argparse
import hashlib
import json
import os
import re
import resource
import stat
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
FUSE2FS_SHA256 = "6e3b5404898c2e55cb97b75c79f7bf067d1fa3381647b458fb7904b43bc4927b"
FSVERITY_SHA256 = "5cdcda26ac2ef82642eadd5eeb99d7f0482df46290a2f00ad50f44eae719da26"
LIBFSVERITY_SHA256 = "4ecda3577754178a36dab3385cfa32a46cd13782c81255dd67f468da5968dfed"
EXPECTED = {
    "A": {"format": "service-v1", "manifest_sha256":
          "22c58a845cf0eeee504501a5da2e2daa7e52ee88fb7f1ad79c117dd78fea8385",
          "root_hash": "0008a8098c16a499d47bb977e15288bcf553405b41138ef267b8da22a233de64",
          "tree_sha256": "f9c0ab29b5d1a34d057f6bd575d5604db194377801de59ea71d82d3108e101fd"},
    "B": {"format": "service-v2", "manifest_sha256":
          "2d10dc1d45068866a82acb8eaadcedf0e406ff2d70176d84f1d4ffa158524d78",
          "root_hash": "4621f49468f62ac5c38dcdb7fcafaabd4e0f8842df4b8743cd6a5dc6bb58a441",
          "tree_sha256": "1779e3808ad6cbf0a87dff204a29c2512e0c4dd885413ac284493c433a96de2c"},
}
DATA_BYTES = 34359738368
TREE_BYTES = 270553088
DATA_BLOCKS = 8388608
CHANGED = "usr/lib/os-release"
APPEND = b'\nGENTOOSHIT_VERIFIED_RELEASE="B-trial-20261027"\n'
EXPECTED_METADATA = f">f.st...... {CHANGED}\n"


class AuditError(Exception):
    """The exported root pair does not meet the host review gate."""


def run(argv: list[str], *, env: dict[str, str] | None = None,
        timeout: int = 3600, limit_file_size: bool = True) -> subprocess.CompletedProcess[str]:
    def bound_output() -> None:
        resource.setrlimit(resource.RLIMIT_FSIZE, (1024 * 1024, 1024 * 1024))

    try:
        with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
            completed = subprocess.run(argv, env=env, stdout=stdout, stderr=stderr,
                                       preexec_fn=bound_output if limit_file_size else None,
                                       check=False,
                                       timeout=timeout)
            if stdout.tell() >= 1024 * 1024 or stderr.tell() >= 1024 * 1024:
                raise AuditError(f"excessive output from {argv[0]}")
            stdout.seek(0)
            stderr.seek(0)
            return subprocess.CompletedProcess(argv, completed.returncode,
                                               stdout.read().decode("utf-8"),
                                               stderr.read().decode("utf-8"))
    except subprocess.TimeoutExpired as error:
        raise AuditError(f"timed out: {argv[0]}") from error


def require_success(argv: list[str], *, env: dict[str, str] | None = None,
                    timeout: int = 3600, limit_file_size: bool = True) -> str:
    result = run(argv, env=env, timeout=timeout, limit_file_size=limit_file_size)
    if result.returncode:
        raise AuditError(f"{argv[0]} failed ({result.returncode}): {result.stderr[:400].strip()}")
    return result.stdout


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while data := stream.read(1024 * 1024):
            digest.update(data)
    return digest.hexdigest()


def regular_file(path: Path, *, size: int | None = None, mode: int | None = None) -> None:
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or
            info.st_nlink != 1 or (size is not None and info.st_size != size) or
            (mode is not None and stat.S_IMODE(info.st_mode) != mode)):
        raise AuditError(f"unsafe, unowned, linked or wrong-sized file: {path}")


def tools_env(fuse2fs: Path, fsverity: Path, library: Path) -> dict[str, str]:
    for path, digest in ((fuse2fs, FUSE2FS_SHA256),
                         (fsverity, FSVERITY_SHA256),
                         (library, LIBFSVERITY_SHA256)):
        regular_file(path)
        if sha256(path) != digest:
            raise AuditError(f"unreviewed host audit executable/library: {path}")
    if not os.access(fuse2fs, os.X_OK) or not os.access(fsverity, os.X_OK):
        raise AuditError("audit parser tools are not executable")
    environment = os.environ.copy()
    environment["LD_LIBRARY_PATH"] = str(library.parent)
    return environment


def manifest(slot: str) -> dict[str, str]:
    profile = EXPECTED[slot]
    path = ROOT / "config/verified-root" / f"{profile['format']}.manifest"
    if sha256(path) != profile["manifest_sha256"]:
        raise AuditError(f"{slot} signing manifest changed")
    lines = path.read_text(encoding="ascii").splitlines()
    fields = ("format", "luks_uuid", "filesystem_uuid", "subvolume", "data_file",
              "data_bytes", "hash_file", "hash_bytes", "hash_sha256",
              "data_blocks", "salt", "root_hash")
    if len(lines) != len(fields) or any(not line.startswith(f"{key}=")
                                         for line, key in zip(lines, fields)):
        raise AuditError(f"{slot} manifest layout changed")
    values = dict(line.split("=", 1) for line in lines)
    if (values["format"] != profile["format"] or
            values["subvolume"] != f"@verity-service-{'v1' if slot == 'A' else 'v2'}" or
            values["data_file"] != "root.ext4" or values["hash_file"] != "root.hash" or
            values["data_bytes"] != str(DATA_BYTES) or
            values["hash_bytes"] != str(TREE_BYTES) or
            values["data_blocks"] != str(DATA_BLOCKS) or
            values["hash_sha256"] != profile["tree_sha256"] or
            values["root_hash"] != profile["root_hash"] or
            not re.fullmatch(r"[0-9a-f]{64}", values["salt"])):
        raise AuditError(f"{slot} manifest identity changed")
    return values


def sealed_bundle(bundle: Path) -> dict[str, Path]:
    info = bundle.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or
            stat.S_IMODE(info.st_mode) != 0o700):
        raise AuditError("bundle must be an owned private 0700 subvolume")
    mount = json.loads(require_success(["findmnt", "-J", "-T", str(bundle),
                                        "-o", "SOURCE,FSTYPE"]))["filesystems"]
    if (len(mount) != 1 or mount[0]["fstype"] != "btrfs" or
            not mount[0]["source"].startswith("/dev/mapper/")):
        raise AuditError("audit bundle must be on the encrypted Btrfs mount")
    if require_success(["lsblk", "-d", "-n", "-o", "TYPE", "--",
                        mount[0]["source"]], timeout=30).strip() != "crypt":
        raise AuditError("audit bundle mapper is not a dm-crypt device")
    if require_success(["btrfs", "property", "get", str(bundle), "ro"]).strip() != "ro=true":
        raise AuditError("audit bundle is not a read-only Btrfs subvolume")
    names = {path.name for path in bundle.iterdir()}
    expected_names = {f"{slot}.{suffix}" for slot in EXPECTED for suffix in ("ext4", "hash")}
    if names != expected_names:
        raise AuditError(f"bundle contains unexpected or missing names: {names ^ expected_names}")
    files = {name: bundle / name for name in names}
    for slot in EXPECTED:
        regular_file(files[f"{slot}.ext4"], size=DATA_BYTES, mode=0o400)
        regular_file(files[f"{slot}.hash"], size=TREE_BYTES, mode=0o400)
    return files


def measure_file(fsverity: Path, path: Path, env: dict[str, str]) -> str:
    output = require_success([str(fsverity), "measure", str(path)], env=env, timeout=30)
    match = re.fullmatch(r"sha256:([0-9a-f]{64}) " + re.escape(str(path)) + r"\n", output)
    if not match:
        raise AuditError(f"fs-verity digest missing or malformed: {path}")
    return match[1]


def verify_verity(slot: str, files: dict[str, Path], values: dict[str, str]) -> None:
    tree = files[f"{slot}.hash"]
    if sha256(tree) != EXPECTED[slot]["tree_sha256"]:
        raise AuditError(f"{slot} hash tree differs from signed manifest")
    require_success(["veritysetup", "--no-superblock", "--format=1", "--hash=sha256",
                     "--data-block-size=4096", "--hash-block-size=4096",
                     f"--data-blocks={DATA_BLOCKS}", f"--salt={values['salt']}",
                     "verify", str(files[f"{slot}.ext4"]), str(tree),
                     values["root_hash"]], timeout=3600)


def mounted_fuse(mountpoint: Path, image: Path) -> None:
    result = run(["findmnt", "-J", "-R", "-M", str(mountpoint),
                  "-o", "TARGET,SOURCE,FSTYPE,OPTIONS"], timeout=30)
    if result.returncode:
        raise AuditError(f"fuse2fs did not mount {mountpoint}")
    found = json.loads(result.stdout).get("filesystems", [])
    if len(found) != 1 or "children" in found[0]:
        raise AuditError("FUSE audit tree has unexpected nested mounts")
    entry = found[0]
    options = set(entry.get("options", "").split(","))
    if (entry.get("target") != str(mountpoint) or entry.get("fstype") != "fuse.ext4" or
            Path(entry.get("source", "")).resolve(strict=True) != image.resolve(strict=True) or
            not {"ro", "nosuid", "nodev", "noexec"} <= options):
        raise AuditError("FUSE audit mount is not the selected read-only image")


def compare_all_metadata(old: Path, new: Path) -> int:
    """Include security.* and ACL xattrs that nonroot rsync -X does not compare."""
    pending = [Path(".")]
    left_links: dict[tuple[int, int], list[str]] = {}
    right_links: dict[tuple[int, int], list[str]] = {}
    count = 0
    while pending:
        relative = pending.pop()
        left, right = old / relative, new / relative
        a, b = left.lstat(), right.lstat()
        a_fields = (a.st_mode, a.st_uid, a.st_gid, a.st_nlink, a.st_rdev)
        b_fields = (b.st_mode, b.st_uid, b.st_gid, b.st_nlink, b.st_rdev)
        if a_fields != b_fields or (relative != Path(CHANGED) and
                                    (a.st_size, a.st_mtime_ns, a.st_ctime_ns) !=
                                    (b.st_size, b.st_mtime_ns, b.st_ctime_ns)):
            raise AuditError(f"metadata differs: {relative}")
        if stat.S_ISLNK(a.st_mode) and os.readlink(left) != os.readlink(right):
            raise AuditError(f"symlink target differs: {relative}")
        a_names = set(os.listxattr(left, follow_symlinks=False))
        b_names = set(os.listxattr(right, follow_symlinks=False))
        if a_names != b_names or any(
                os.getxattr(left, name, follow_symlinks=False) !=
                os.getxattr(right, name, follow_symlinks=False) for name in a_names):
            raise AuditError(f"extended attributes differ: {relative}")
        if stat.S_ISREG(a.st_mode) and a.st_nlink > 1:
            left_links.setdefault((a.st_dev, a.st_ino), []).append(str(relative))
            right_links.setdefault((b.st_dev, b.st_ino), []).append(str(relative))
        if stat.S_ISDIR(a.st_mode):
            with os.scandir(left) as entries:
                a_children = {entry.name for entry in entries}
            with os.scandir(right) as entries:
                b_children = {entry.name for entry in entries}
            if a_children != b_children:
                raise AuditError(f"directory entries differ: {relative}")
            pending.extend(relative / name for name in sorted(a_children, reverse=True))
        count += 1
        if count > 2_000_000:
            raise AuditError("root contains too many entries for this reviewed audit")
    if {frozenset(paths) for paths in left_links.values()} != {
            frozenset(paths) for paths in right_links.values()}:
        raise AuditError("hardlink topology differs")
    return count


def compare_roots(files: dict[str, Path], fuse2fs: Path,
                  values: dict[str, dict[str, str]]) -> dict:
    # fuse2fs refuses a file inside a read-only Btrfs subvolume even with
    # ro,norecovery. Clone only the data files into an owned writable directory;
    # their mode remains 0400 and the FUSE mounts remain read-only. Verify the
    # exact clones against their pinned dm-verity roots after inspecting them.
    view = Path(tempfile.mkdtemp(prefix=".gentooshit-fuse-view-",
                                 dir=files["A.ext4"].parent.parent))
    base = Path(tempfile.mkdtemp(prefix="gentooshit-host-root-audit-"))
    old = base / "a"
    new = base / "b"
    old.mkdir(mode=0o700)
    new.mkdir(mode=0o700)
    mounted: list[Path] = []
    cloned: list[Path] = []
    try:
        view_files = dict(files)
        for slot in EXPECTED:
            destination = view / f"{slot}.ext4"
            cloned.append(destination)
            require_success(["cp", "--reflink=always", "--",
                             str(files[f"{slot}.ext4"]), str(destination)],
                            timeout=300, limit_file_size=False)
            regular_file(destination, size=DATA_BYTES, mode=0o400)
            view_files[f"{slot}.ext4"] = destination
        for point, image in ((old, view_files["A.ext4"]), (new, view_files["B.ext4"])):
            try:
                result = run([str(fuse2fs), str(image), str(point),
                              "-o", "ro,norecovery,nosuid,nodev,noexec,fakeroot"], timeout=30)
            except AuditError:
                if run(["findmnt", "-M", str(point)], timeout=30).returncode == 0:
                    mounted.append(point)
                raise
            if run(["findmnt", "-M", str(point)], timeout=30).returncode == 0:
                mounted.append(point)
            if result.returncode:
                raise AuditError(f"fuse2fs mount failed: {result.stderr[:400]}")
            mounted_fuse(point, image)
            for part in (point / "usr", point / "usr/lib"):
                if not stat.S_ISDIR(part.lstat().st_mode):
                    raise AuditError(f"release marker parent is not a directory: {part}")
        old_file, new_file = old / CHANGED, new / CHANGED
        if (not stat.S_ISREG(old_file.lstat().st_mode) or
                not stat.S_ISREG(new_file.lstat().st_mode) or
                old_file.lstat().st_size > 1024 * 1024 or
                new_file.lstat().st_size > 1024 * 1024):
            raise AuditError("os-release is not a regular file in both images")
        old_bytes, new_bytes = old_file.read_bytes(), new_file.read_bytes()
        if new_bytes != old_bytes + APPEND:
            raise AuditError("B os-release differs from the reviewed append")
        difference = run(["diff", "-qr", "--no-dereference", "--", str(old), str(new)])
        expected = f"Files {old_file} and {new_file} differ\n"
        if difference.returncode != 1 or difference.stdout != expected or difference.stderr:
            raise AuditError(f"whole-root content differs beyond marker: {difference.stdout[:400]!r} "
                             f"{difference.stderr[:400]!r}")
        metadata = run(["rsync", "-aHAXn", "--delete", "--numeric-ids",
                        "--itemize-changes", "--", f"{old}/", f"{new}/"])
        if metadata.returncode or metadata.stdout != EXPECTED_METADATA or metadata.stderr:
            raise AuditError(f"whole-root metadata differs beyond marker: {metadata.stdout[:400]!r} "
                             f"{metadata.stderr[:400]!r}")
        checked_entries = compare_all_metadata(old, new)
        for slot in EXPECTED:
            verify_verity(slot, view_files, values[slot])
        return {"changed_path": CHANGED,
                "old_file_sha256": hashlib.sha256(old_bytes).hexdigest(),
                "new_file_sha256": hashlib.sha256(new_bytes).hexdigest(),
                "content_comparison": "complete byte comparison",
                "metadata_comparison": "owners, modes, mtime/ctime, all exposed xattrs, ACL and hardlinks",
                "metadata_entries": checked_entries}
    finally:
        failures = []
        for point in reversed(mounted):
            result = run(["fusermount3", "-u", str(point)], timeout=30)
            if result.returncode:
                failures.append(str(point))
        if failures:
            raise AuditError(f"FUSE mounts need manual cleanup: {failures}")
        new.rmdir()
        old.rmdir()
        base.rmdir()
        for path in cloned:
            path.unlink(missing_ok=True)
        view.rmdir()


def audit(bundle: Path, fuse2fs: Path, fsverity: Path, library: Path) -> dict:
    environment = tools_env(fuse2fs, fsverity, library)
    files = sealed_bundle(bundle)
    values = {slot: manifest(slot) for slot in EXPECTED}
    initial = {name: measure_file(fsverity, path, environment)
               for name, path in sorted(files.items()) if name.endswith(".hash")}
    for slot in EXPECTED:
        verify_verity(slot, files, values[slot])
    comparison = compare_roots(files, fuse2fs, values)
    if initial != {name: measure_file(fsverity, path, environment)
                   for name, path in sorted(files.items()) if name.endswith(".hash")}:
        raise AuditError("fs-verity file identity changed during audit")
    sealed_bundle(bundle)
    return {"result": "host-verified-one-file-change", "bundle": str(bundle),
            "root_hashes": {slot: values[slot]["root_hash"] for slot in EXPECTED},
            "hash_tree_fsverity_sha256": initial,
            "data_guard": "read-only Btrfs snapshot, verified pre-audit, reflink view verified post-audit",
            **comparison}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--fuse2fs", type=Path, required=True)
    parser.add_argument("--fsverity", type=Path, required=True)
    parser.add_argument("--fsverity-library", type=Path, required=True)
    args = parser.parse_args()
    try:
        os.umask(0o077)
        print(json.dumps(audit(args.bundle.resolve(strict=True), args.fuse2fs,
                               args.fsverity, args.fsverity_library), sort_keys=True))
        return 0
    except (AuditError, OSError, ValueError, KeyError, TypeError, UnicodeError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
