#!/usr/bin/env python3
"""Check or normalize only reviewed public files in an installed module tree.

Run after modules_install and depmod, before copying the release into a root
image. The private module-signing key belongs in the build tree, never here.
"""

import argparse
import os
import re
import stat
import sys
from pathlib import Path, PurePosixPath


RELEASE = re.compile(r"[A-Za-z0-9._+-]+\Z")
MODULE = re.compile(r"(?:[A-Za-z0-9_+-]+/)*[A-Za-z0-9_+-]+\.ko\Z")
METADATA = {
    "modules.alias", "modules.alias.bin", "modules.builtin",
    "modules.builtin.alias.bin", "modules.builtin.bin",
    "modules.builtin.modinfo", "modules.dep", "modules.dep.bin",
    "modules.devname", "modules.order", "modules.softdep",
    "modules.symbols", "modules.symbols.bin", "modules.weakdep",
}
REQUIRED = {"modules.alias", "modules.builtin", "modules.builtin.modinfo",
            "modules.dep", "modules.dep.bin", "modules.order"}


def allowlist(path: Path) -> set[str]:
    if path.is_symlink() or not path.is_file():
        raise ValueError("module allowlist must be a regular file without a symlink")
    result = set()
    for number, line in enumerate(path.read_text().splitlines(), 1):
        name = line.split("#", 1)[0].strip()
        if not name:
            continue
        if not MODULE.fullmatch(name) or name in result:
            raise ValueError(f"{path}:{number}: invalid or duplicate module path")
        result.add(name)
    if not result:
        raise ValueError("module allowlist is empty")
    return result


def inventory(root: Path, release: str, expected: set[str], owner: int):
    lib = root / "lib"
    lib_info = lib.lstat()
    if stat.S_ISLNK(lib_info.st_mode):
        # Gentoo's merged /usr uses exactly this relative link. Never
        # follow an absolute or caller-chosen link out of an offline root.
        if lib_info.st_uid != owner or os.readlink(lib) != "usr/lib":
            raise ValueError(f"unsafe module-tree lib symlink: {lib}")
        parents = (root, root / "usr", root / "usr/lib",
                   root / "usr/lib/modules")
        base = root / "usr/lib/modules" / release
    else:
        parents = (root, lib, root / "lib/modules")
        base = root / "lib/modules" / release
    for path in (*parents, base):
        info = path.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != owner or info.st_mode & 0o022:
            raise ValueError(f"unsafe module-tree directory: {path}")

    dirs = {PurePosixPath(".")}
    files = {}
    links = set()
    actual_modules = set()
    for path in base.rglob("*"):
        name = PurePosixPath(path.relative_to(base).as_posix())
        info = path.lstat()
        if info.st_uid != owner:
            raise ValueError(f"module-tree entry has another owner: {path}")
        if stat.S_ISLNK(info.st_mode):
            if name.as_posix() not in ("build", "source"):
                raise ValueError(f"unreviewed module-tree symlink: {path}")
            links.add(name.as_posix())
        elif stat.S_ISDIR(info.st_mode):
            if info.st_mode & 0o022:
                raise ValueError(f"writable module-tree directory: {path}")
            dirs.add(name)
        elif stat.S_ISREG(info.st_mode):
            if info.st_nlink != 1 or info.st_mode & 0o022:
                raise ValueError(f"linked or writable module-tree file: {path}")
            if name.parent == PurePosixPath(".") and name.name in METADATA:
                pass
            elif name.parent == PurePosixPath(".") and name.name == "gentooshit-build.x509":
                # The certificate is installed explicitly with mode 0644;
                # never chmod a file that merely claims to be a certificate.
                if stat.S_IMODE(info.st_mode) != 0o644:
                    raise ValueError("public module certificate mode differs")
            elif name.parts[0] == "kernel" and MODULE.fullmatch(
                    PurePosixPath(*name.parts[1:]).as_posix()):
                actual_modules.add(PurePosixPath(*name.parts[1:]).as_posix())
            else:
                raise ValueError(f"unreviewed module-tree file: {path}")
            files[name] = path
        else:
            raise ValueError(f"unreviewed module-tree object: {path}")

    if actual_modules != expected:
        raise ValueError(f"module inventory differs: missing={sorted(expected - actual_modules)}, "
                         f"extra={sorted(actual_modules - expected)}")
    metadata = {name.name for name in files if name.parent == PurePosixPath(".")}
    if not REQUIRED <= metadata:
        raise ValueError(f"missing module metadata: {sorted(REQUIRED - metadata)}")
    expected_dirs = {PurePosixPath("."), PurePosixPath("kernel")}
    for name in expected:
        parent = PurePosixPath("kernel") / name
        while parent.parent != PurePosixPath("."):
            parent = parent.parent
            expected_dirs.add(parent)
    if dirs != expected_dirs:
        raise ValueError(f"module directories differ: missing={sorted(map(str, expected_dirs - dirs))}, "
                         f"extra={sorted(map(str, dirs - expected_dirs))}")
    return base, dirs, files, links


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release")
    parser.add_argument("--root", type=Path, default=Path("/"))
    parser.add_argument("--allowlist", type=Path, required=True)
    parser.add_argument("--apply", action="store_true",
                        help="normalize reviewed public directories/files after preflight")
    args = parser.parse_args()
    if not RELEASE.fullmatch(args.release) or args.release in (".", ".."):
        parser.error("invalid kernel release")
    if args.root == Path("/") and os.geteuid() != 0:
        parser.error("installed-root normalization requires root")
    try:
        expected = allowlist(args.allowlist)
        base, dirs, files, _ = inventory(args.root, args.release, expected, os.geteuid())
        if args.apply:
            for name in sorted(dirs, key=lambda entry: len(entry.parts), reverse=True):
                os.chmod(base / name, 0o755, follow_symlinks=False)
            for name, path in files.items():
                if name.name != "gentooshit-build.x509":
                    os.chmod(path, 0o644, follow_symlinks=False)
        for name in dirs:
            if stat.S_IMODE((base / name).lstat().st_mode) != 0o755:
                raise ValueError(f"module directory is not mode 0755: {base / name}")
        for name, path in files.items():
            if stat.S_IMODE(path.lstat().st_mode) != 0o644:
                raise ValueError(f"public module file is not mode 0644: {path}")
    except (OSError, UnicodeError, ValueError) as error:
        print(f"FAIL {error}", file=sys.stderr)
        return 1
    print(f"Verified public modes and exact inventory for {len(expected)} installed modules"
          + (" after normalization" if args.apply else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
