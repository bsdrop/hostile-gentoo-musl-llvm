#!/usr/bin/env python3
"""Verify every installed module's detached PKCS#7 against the build cert.

Some kmod builds report an empty ``modinfo -F signer`` for a valid PKCS#7
signature that omits the certificate. Verify the signature itself instead.
"""

import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path


MAGIC = b"~Module signature appended~\n"
MODULE_PATH = re.compile(r"(?:[A-Za-z0-9_+-]+/)*[A-Za-z0-9_+-]+\.ko")


def read_allowlist(path: Path) -> set[str]:
    allowed: set[str] = set()
    for number, line in enumerate(path.read_text().splitlines(), 1):
        value = line.split("#", 1)[0].strip()
        if not value:
            continue
        if not MODULE_PATH.fullmatch(value) or value in allowed:
            raise ValueError(f"{path}:{number}: invalid or duplicate module path")
        allowed.add(value)
    if not allowed:
        raise ValueError(f"empty module path allowlist: {path}")
    return allowed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release")
    parser.add_argument("certificate", type=Path)
    parser.add_argument("--file", type=Path, help="verify one exported module instead of the installed tree")
    parser.add_argument("--allowlist", type=Path,
                        help="require exactly these installed .ko paths relative to kernel/")
    parser.add_argument("--root", type=Path, default=Path("/"),
                        help="mounted root containing lib/modules (default: /)")
    args = parser.parse_args()
    if args.file and args.allowlist:
        parser.error("--allowlist requires the installed module tree, not --file")
    if args.file and args.root != Path("/"):
        parser.error("--root requires the installed module tree, not --file")
    if not re.fullmatch(r"[A-Za-z0-9._+-]+", args.release):
        parser.error("invalid kernel release")
    if not args.certificate.is_file() or not args.certificate.stat().st_size:
        parser.error("missing signing certificate")
    if args.file:
        files = [args.file]
    else:
        if not args.root.is_dir() or args.root.is_symlink():
            parser.error(f"invalid module root: {args.root}")
        modules = args.root / "lib/modules" / args.release / "kernel"
        if not modules.is_dir():
            parser.error(f"missing installed modules: {modules}")
        files = sorted(path for path in modules.rglob("*.ko*") if path.is_file())
        if args.allowlist:
            allowed = read_allowlist(args.allowlist)
            actual = {path.relative_to(modules).as_posix() for path in files}
            missing = sorted(allowed - actual)
            unexpected = sorted(actual - allowed)
            if missing or unexpected:
                raise ValueError(f"module path allowlist mismatch; missing={missing}, unexpected={unexpected}")
    if not files:
        parser.error("no installed modules found")
    if any(path.is_symlink() for path in files):
        raise ValueError("installed module tree contains a symlinked module")
    if any(path.suffix != ".ko" for path in files):
        parser.error("compressed or unexpected module format needs a separate verifier")

    with tempfile.TemporaryDirectory(prefix="module-signatures-") as directory:
        unsigned = Path(directory) / "unsigned.ko"
        signature = Path(directory) / "signature.der"
        for module in files:
            metadata = subprocess.run(
                ["modinfo", "-F", "vermagic", str(module)],
                capture_output=True, text=True, check=False,
            )
            if metadata.returncode or not metadata.stdout.split() or metadata.stdout.split()[0] != args.release:
                raise ValueError(f"module does not target {args.release}: {module}")
            data = module.read_bytes()
            if len(data) <= 40 or not data.endswith(MAGIC):
                raise ValueError(f"module lacks a signature trailer: {module}")
            header = data[-40:-28]
            length = int.from_bytes(header[-4:], "big")
            if header[2] != 2 or header[5:8] != b"\0\0\0" or length < 1 or length >= len(data) - 40:
                raise ValueError(f"invalid PKCS#7 module trailer: {module}")
            unsigned.write_bytes(data[: -40 - length])
            signature.write_bytes(data[-40 - length : -40])
            result = subprocess.run(
                ["openssl", "cms", "-verify", "-binary", "-inform", "DER",
                 "-in", str(signature), "-content", str(unsigned),
                 "-certfile", str(args.certificate), "-nointern", "-noverify",
                 "-out", "/dev/null"],
                capture_output=True,
                text=True,
                check=False,
            )
            if result.returncode:
                raise ValueError(f"module signature does not match build certificate: {module}: {result.stderr.strip()}")
    scope = "exported" if args.file else "installed"
    noun = "module" if len(files) == 1 else "modules"
    print(f"Verified PKCS#7 signatures on {len(files)} {scope} {noun} for {args.release}.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        sys.exit(1)
