#!/usr/bin/env python3
"""Verify every installed module against its reviewed signing certificate.

Some kmod builds report an empty ``modinfo -F signer`` for a valid PKCS#7
signature that omits the certificate. Verify the signature itself instead.
"""

import argparse
import hashlib
import os
import re
import stat
import subprocess
import sys
import tempfile
from pathlib import Path


MAGIC = b"~Module signature appended~\n"
MODULE_PATH = re.compile(r"(?:[A-Za-z0-9_+-]+/)*[A-Za-z0-9_+-]+\.ko")
SHA256 = re.compile(r"[0-9a-f]{64}\Z")
MAX_MODULE = 128 * 1024 * 1024
MAX_CERT = 16 * 1024
MAX_INDEX = 32 * 1024 * 1024


class LoaderLookupError(ValueError):
    """kmod could not look up a module in the reviewed root path."""


def module_release_dir(root: Path, release: str) -> Path:
    lib = root / "lib"
    info = lib.lstat()
    if stat.S_ISLNK(info.st_mode):
        if os.readlink(lib) != "usr/lib":
            raise ValueError("module root has an unsafe /lib symlink")
        parents = (root / "usr", root / "usr/lib", root / "usr/lib/modules")
        base = root / "usr/lib/modules"
    elif stat.S_ISDIR(info.st_mode):
        parents = (lib, lib / "modules")
        base = lib / "modules"
    else:
        raise ValueError("module root lacks a real /lib directory")
    if any(not stat.S_ISDIR(path.lstat().st_mode) for path in parents):
        raise ValueError("module root has a linked or missing parent directory")
    result = base / release
    if not stat.S_ISDIR(result.lstat().st_mode):
        raise ValueError("module release directory is linked or missing")
    return result


def read_allowlist(path: Path, *, external: bool = False) -> set[str]:
    allowed: set[str] = set()
    for number, line in enumerate(read_stable(path, 256 * 1024,
                                              "module path allowlist").decode("utf-8").splitlines(), 1):
        value = line.split("#", 1)[0].strip()
        if not value:
            continue
        if (not MODULE_PATH.fullmatch(value) or value in allowed or
                (external and value.startswith("kernel/"))):
            raise ValueError(f"{path}:{number}: invalid or duplicate module path")
        allowed.add(value)
    if not allowed:
        raise ValueError(f"empty module path allowlist: {path}")
    return allowed


def installed_modules(root: Path, release: str) -> tuple[list[Path], list[Path]]:
    release_dir = module_release_dir(root, release)
    kernel_dir = release_dir / "kernel"
    if release_dir.is_symlink() or not kernel_dir.is_dir() or kernel_dir.is_symlink():
        raise ValueError(f"missing or linked installed kernel modules: {kernel_dir}")
    for path in release_dir.rglob("*"):
        if path.is_symlink() and not (path.parent == release_dir and path.name in ("build", "source")):
            raise ValueError(f"module release tree contains an unreviewed symlink: {path}")
    internal: list[Path] = []
    external: list[Path] = []
    for path in release_dir.rglob("*.ko*"):
        if not path.is_file() or path.suffix != ".ko":
            raise ValueError(f"compressed or unexpected module format: {path}")
        if path.is_relative_to(kernel_dir):
            internal.append(path)
        else:
            external.append(path)
    return sorted(internal), sorted(external)


def read_stable(path: Path, limit: int, description: str) -> bytes:
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or not 0 < before.st_size <= limit:
            raise ValueError(f"{description} must be a nonempty regular file of at most {limit} bytes")
        chunks = []
        length = 0
        while block := os.read(fd, 1024 * 1024):
            length += len(block)
            if length > limit:
                raise ValueError(f"{description} exceeds {limit} bytes")
            chunks.append(block)
        data = b"".join(chunks)
        after = os.fstat(fd)
        identity = lambda info: (info.st_dev, info.st_ino, info.st_size,
                                 info.st_mtime_ns, info.st_ctime_ns)
        if len(data) != before.st_size or identity(before) != identity(after):
            raise ValueError(f"{description} changed while being read")
        return data
    finally:
        os.close(fd)


def verify_pin(data: bytes, expected: str, description: str) -> None:
    if not SHA256.fullmatch(expected):
        raise ValueError(f"{description} pin must be 64 lowercase SHA-256 hex digits")
    digest = hashlib.sha256(data).hexdigest()
    if digest != expected:
        raise ValueError(f"{description} differs from its independent SHA-256 pin")


def selinux_enforcing() -> bool:
    enforce = Path("/sys/fs/selinux/enforce")
    return enforce.exists() and enforce.read_text().strip() == "1"


def module_vermagic(snapshot: Path, work: Path) -> subprocess.CompletedProcess[str]:
    command = ["modinfo", "-F", "vermagic", str(snapshot)]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    # Under strict SELinux, modinfo can read installed modules_object_t files
    # but cannot read a private user_tmp_t snapshot. Keep the snapshot and its
    # 0700 directory private while granting only this existing module type.
    if result.returncode and selinux_enforcing():
        relabel = subprocess.run(["chcon", "--type=modules_object_t", str(work),
                                  str(snapshot)], capture_output=True, text=True, check=False)
        if relabel.returncode:
            raise ValueError(f"cannot label private module snapshot for modinfo: "
                             f"{relabel.stderr.strip()[-300:]}")
        result = subprocess.run(command, capture_output=True, text=True, check=False)
    return result


def parse_dep_index(data: bytes, actual: set[str]) -> dict[str, list[str]]:
    try:
        source = data.decode("ascii")
    except UnicodeDecodeError as error:
        raise ValueError("modules.dep contains non-ASCII paths") from error
    if not source.endswith("\n") or "\r" in source:
        raise ValueError("modules.dep must contain LF-terminated entries")
    records: dict[str, list[str]] = {}
    for number, line in enumerate(source.splitlines(), 1):
        path, separator, dependencies = line.partition(":")
        if (not separator or not MODULE_PATH.fullmatch(path) or path in records or
                (dependencies and not dependencies.startswith(" "))):
            raise ValueError(f"modules.dep:{number}: malformed or duplicate module path")
        deps = dependencies.split()
        if any(not MODULE_PATH.fullmatch(item) for item in deps) or len(deps) != len(set(deps)):
            raise ValueError(f"modules.dep:{number}: unsafe or duplicate dependency")
        records[path] = deps
    if set(records) != actual:
        raise ValueError(f"modules.dep inventory mismatch; missing={sorted(actual - records.keys())}, "
                         f"unexpected={sorted(records.keys() - actual)}")
    for path, deps in records.items():
        if any(item not in actual for item in deps):
            raise ValueError(f"modules.dep has an absent dependency for {path}")
    return records


def dependency_closure(records: dict[str, list[str]], path: str,
                       visiting: set[str] | None = None) -> set[str]:
    visiting = set() if visiting is None else visiting
    if path in visiting:
        raise ValueError(f"modules.dep has a dependency cycle at {path}")
    result = {path}
    for dependency in records[path]:
        result.update(dependency_closure(records, dependency, visiting | {path}))
    return result


def verify_loader_index(root: Path, release: str,
                        files: list[tuple[Path, str]]) -> dict[Path, str] | None:
    release_dir = module_release_dir(root, release)
    actual = {path.relative_to(release_dir).as_posix() for path, _ in files}
    if any(not MODULE_PATH.fullmatch(path) for path in actual):
        raise ValueError("installed module path is not safe for depmod")
    dep_text = read_stable(release_dir / "modules.dep", MAX_INDEX, "modules.dep")
    dep_binary = read_stable(release_dir / "modules.dep.bin", MAX_INDEX,
                             "modules.dep.bin")
    records = parse_dep_index(dep_text, actual)
    canonical: dict[str, str] = {}
    for path, _ in files:
        relative = path.relative_to(release_dir).as_posix()
        name = path.name.removesuffix(".ko").replace("-", "_")
        if name in canonical:
            raise ValueError(f"duplicate canonical module name: {name}")
        canonical[name] = relative
    def check(root_to_load: Path) -> None:
        loaded_release = (root_to_load / "lib/modules" / release).resolve(strict=True)
        for name, relative in canonical.items():
            result = subprocess.run(
                ["modprobe", "--show-depends", "--dirname", str(root_to_load.resolve()),
                 "--set-version", release, "--config", "/dev/null",
                 "--ignore-install", name],
                capture_output=True, text=True, check=False,
            )
            if result.returncode:
                raise LoaderLookupError(
                    f"modprobe cannot resolve {name}: {result.stderr.strip()[-300:]}")
            resolved: set[str] = set()
            for line in result.stdout.splitlines():
                if line.startswith("builtin "):
                    continue
                parts = line.split()
                if len(parts) < 2 or parts[0] != "insmod":
                    raise ValueError(f"unexpected modprobe dry-run action for {name}: {line}")
                path = Path(parts[1]).resolve(strict=True)
                if not path.is_relative_to(loaded_release):
                    raise ValueError(f"modprobe index resolves {name} outside its reviewed tree")
                resolved.add(path.relative_to(loaded_release).as_posix())
            if relative not in resolved or not resolved <= actual:
                raise ValueError(f"modprobe index resolves {name} outside its reviewed module set")
            if not dependency_closure(records, relative) <= resolved:
                raise ValueError(f"modprobe binary index omits dependencies listed for {name}")

    snapshots = None
    try:
        check(root)
    except LoaderLookupError:
        if not selinux_enforcing():
            raise
        # kmod_t cannot traverse every legitimate offline mountpoint (for
        # example mnt_t). Replay the exact reviewed bytes from a private,
        # correctly labeled loader view; never grant kmod_t broader access.
        with tempfile.TemporaryDirectory(prefix="module-loader-") as directory:
            view = Path(directory)
            target_dir = view / "lib/modules" / release
            target_dir.mkdir(parents=True)
            for name, data in (("modules.dep", dep_text),
                               ("modules.dep.bin", dep_binary)):
                target = target_dir / name
                target.write_bytes(data)
                target.chmod(0o600)
            snapshots = {}
            for source, _ in files:
                relative = source.relative_to(release_dir)
                data = read_stable(source, MAX_MODULE, f"module {source}")
                snapshots[source] = hashlib.sha256(data).hexdigest()
                target = target_dir / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
                target.chmod(0o600)
            for command in (["chcon", "-R", "--type=modules_object_t", str(view)],
                            ["chcon", "--type=modules_dep_t",
                             str(target_dir / "modules.dep"),
                             str(target_dir / "modules.dep.bin")]):
                result = subprocess.run(command, capture_output=True, text=True, check=False)
                if result.returncode:
                    raise ValueError(f"cannot label private module loader view: "
                                     f"{result.stderr.strip()[-300:]}")
            check(view)
        if (read_stable(release_dir / "modules.dep", MAX_INDEX, "modules.dep") != dep_text or
                read_stable(release_dir / "modules.dep.bin", MAX_INDEX,
                            "modules.dep.bin") != dep_binary):
            raise ValueError("module index changed during loader verification")
    return snapshots


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release")
    parser.add_argument("certificate", type=Path)
    parser.add_argument("--file", type=Path, help="verify one exported module instead of the installed tree")
    parser.add_argument("--allowlist", type=Path,
                        help="require exactly these installed .ko paths relative to kernel/")
    parser.add_argument("--build-cert-sha256",
                        help="independent SHA-256 pin for the in-tree build certificate")
    parser.add_argument("--external-allowlist", type=Path,
                        help="exact out-of-tree .ko paths relative to lib/modules/RELEASE/")
    parser.add_argument("--external-certificate", type=Path,
                        help="separate certificate for reviewed out-of-tree modules")
    parser.add_argument("--external-cert-sha256",
                        help="independent SHA-256 pin for the external certificate")
    parser.add_argument("--root", type=Path, default=Path("/"),
                        help="mounted root containing lib/modules (default: /)")
    args = parser.parse_args()
    if args.file and (args.allowlist or args.external_allowlist or args.external_certificate or
                      args.external_cert_sha256):
        parser.error("module allowlists and external signer require the installed tree, not --file")
    if args.file and args.root != Path("/"):
        parser.error("--root requires the installed module tree, not --file")
    external_options = (args.external_allowlist, args.external_certificate,
                        args.external_cert_sha256)
    if any(option is not None for option in external_options):
        if (any(option is None for option in external_options) or args.allowlist is None or
                args.build_cert_sha256 is None):
            parser.error("external modules need both exact allowlists and both certificate pins")
    if not re.fullmatch(r"[A-Za-z0-9._+-]+", args.release):
        parser.error("invalid kernel release")
    build_cert = read_stable(args.certificate, MAX_CERT, "build certificate")
    if args.build_cert_sha256 is not None:
        verify_pin(build_cert, args.build_cert_sha256, "build certificate")
    external_cert = None
    if args.file:
        files = [(args.file, "build")]
        internal_count, external_count = 1, 0
    else:
        if not args.root.is_dir() or args.root.is_symlink():
            parser.error(f"invalid module root: {args.root}")
        release_dir = module_release_dir(args.root, args.release)
        modules = release_dir / "kernel"
        internal, external = installed_modules(args.root, args.release)
        if args.allowlist:
            allowed = read_allowlist(args.allowlist)
            actual = {path.relative_to(modules).as_posix() for path in internal}
            missing = sorted(allowed - actual)
            unexpected = sorted(actual - allowed)
            if missing or unexpected:
                raise ValueError(f"module path allowlist mismatch; missing={missing}, unexpected={unexpected}")
        if external:
            if args.external_allowlist is None:
                found = sorted(path.relative_to(release_dir).as_posix() for path in external)
                raise ValueError(f"unreviewed external modules outside kernel/: {found}")
        if args.external_allowlist is not None:
            allowed_external = read_allowlist(args.external_allowlist, external=True)
            actual_external = {path.relative_to(release_dir).as_posix() for path in external}
            missing = sorted(allowed_external - actual_external)
            unexpected = sorted(actual_external - allowed_external)
            if missing or unexpected:
                raise ValueError(f"external module path allowlist mismatch; "
                                 f"missing={missing}, unexpected={unexpected}")
            external_cert = read_stable(args.external_certificate, MAX_CERT,
                                        "external certificate")
            verify_pin(external_cert, args.external_cert_sha256, "external certificate")
            if external_cert == build_cert:
                raise ValueError("external module signer must differ from the in-tree build signer")
        internal_count, external_count = len(internal), len(external)
        files = ([(path, "build") for path in internal] +
                 [(path, "external") for path in external])
    if not files:
        parser.error("no installed modules found")
    if any(path.is_symlink() for path, _ in files):
        raise ValueError("installed module tree contains a symlinked module")
    if any(path.suffix != ".ko" for path, _ in files):
        parser.error("compressed or unexpected module format needs a separate verifier")
    if not args.file:
        loader_snapshots = verify_loader_index(args.root, args.release, files)
    else:
        loader_snapshots = None

    with tempfile.TemporaryDirectory(prefix="module-signatures-") as directory:
        work = Path(directory)
        unsigned = work / "unsigned.ko"
        signature = work / "signature.der"
        module_snapshot = work / "module.ko"
        build_cert_snapshot = work / "build.x509"
        build_cert_snapshot.write_bytes(build_cert)
        build_cert_snapshot.chmod(0o600)
        external_cert_snapshot = work / "external.crt"
        if external_cert is not None:
            external_cert_snapshot.write_bytes(external_cert)
            external_cert_snapshot.chmod(0o600)
        reviewed_vermagic = None
        for module, signer in files:
            data = read_stable(module, MAX_MODULE, f"module {module}")
            if (loader_snapshots is not None and
                    hashlib.sha256(data).hexdigest() != loader_snapshots[module]):
                raise ValueError(f"module changed after loader verification: {module}")
            module_snapshot.write_bytes(data)
            module_snapshot.chmod(0o600)
            metadata = module_vermagic(module_snapshot, work)
            if metadata.returncode or not metadata.stdout.split() or metadata.stdout.split()[0] != args.release:
                raise ValueError(f"module does not target {args.release}: {module}")
            vermagic = metadata.stdout.strip()
            if reviewed_vermagic is None:
                reviewed_vermagic = vermagic
            elif not args.file and vermagic != reviewed_vermagic:
                raise ValueError(f"full module vermagic differs within {args.release}: {module}")
            if len(data) <= 40 or not data.endswith(MAGIC):
                raise ValueError(f"module lacks a signature trailer: {module}")
            header = data[-40:-28]
            length = int.from_bytes(header[-4:], "big")
            if header[2] != 2 or header[5:8] != b"\0\0\0" or length < 1 or length >= len(data) - 40:
                raise ValueError(f"invalid PKCS#7 module trailer: {module}")
            unsigned.write_bytes(data[: -40 - length])
            signature.write_bytes(data[-40 - length : -40])
            unsigned.chmod(0o600)
            signature.chmod(0o600)
            result = subprocess.run(
                ["openssl", "cms", "-verify", "-binary", "-inform", "DER",
                 "-in", str(signature), "-content", str(unsigned),
                 "-certfile", str(build_cert_snapshot if signer == "build" else external_cert_snapshot),
                 "-nointern", "-noverify",
                 "-out", "/dev/null"],
                capture_output=True,
                text=True,
                check=False,
            )
            if result.returncode:
                raise ValueError(f"module signature does not match {signer} certificate: "
                                 f"{module}: {result.stderr.strip()}")
    noun = "module" if len(files) == 1 else "modules"
    if args.file:
        print(f"Verified PKCS#7 signatures on 1 exported module for {args.release}.")
    else:
        print(f"Verified PKCS#7 signatures on {len(files)} installed {noun} for {args.release} "
              f"({internal_count} in-tree, {external_count} external).")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        sys.exit(1)
