#!/usr/bin/env python3
"""Read-only check of the active firmware's exact PK, KEK and db trust anchors.

This inspects Linux efivarfs, never calls SetVariable, and does not enroll keys.
The three expected DER digests must be reviewed independently of the machine.
"""

import argparse
import hashlib
import os
import re
import ssl
import stat
import struct
import subprocess
import sys
import uuid
from pathlib import Path


GLOBAL = "8be4df61-93ca-11d2-aa0d-00e098032b8c"
IMAGE_SECURITY = "d719b2cb-3d3a-4596-a3bc-dad00e67656f"
X509 = uuid.UUID("a5c059a1-94e4-4aa7-87b5-ab155c2bf072")
MAX_VAR = 1024 * 1024
MAX_CERT = 64 * 1024
PIN = re.compile(r"[0-9a-f]{64}\Z")
PEM = re.compile(r"\s*-----BEGIN CERTIFICATE-----\s+([A-Za-z0-9+/=\s]+)"
                 r"-----END CERTIFICATE-----\s*\Z")


class VerificationError(Exception):
    """The firmware state or one of the independent references is invalid."""


def read_regular(path: Path, limit: int) -> bytes:
    """Read one bounded, unsymlinked file and reject a concurrent edit."""
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or not 0 < before.st_size <= limit:
            raise VerificationError(f"{path}: expected a nonempty regular file <= {limit} bytes")
        data = bytearray()
        while block := os.read(fd, min(65536, limit + 1 - len(data))):
            data.extend(block)
            if len(data) > limit:
                raise VerificationError(f"{path}: exceeds size limit")
        after = os.fstat(fd)
        identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
        if identity(before) != identity(after) or len(data) != before.st_size:
            raise VerificationError(f"{path}: changed during read")
        return bytes(data)
    finally:
        os.close(fd)


def variable_path(directory: Path, name: str) -> Path:
    guid = IMAGE_SECURITY if name == "db" else GLOBAL
    return directory / f"{name}-{guid}"


def read_variable(directory: Path, name: str) -> tuple[int, bytes]:
    raw = read_regular(variable_path(directory, name), MAX_VAR)
    if len(raw) < 5:
        raise VerificationError(f"{name}: truncated efivarfs attribute prefix or value")
    attributes = struct.unpack_from("<I", raw)[0]
    return attributes, raw[4:]


def read_state(directory: Path, names: tuple[str, ...]) -> dict[str, tuple[int, bytes]]:
    state = {}
    for name in names:
        try:
            state[name] = read_variable(directory, name)
        except FileNotFoundError:
            if name != "AuditMode":
                raise VerificationError(f"{name}: UEFI variable is missing") from None
    return state


def check_mode(name: str, entry: tuple[int, bytes], expected: int) -> None:
    attributes, value = entry
    if attributes != 0x06 or value != bytes((expected,)):
        raise VerificationError(f"{name}: unexpected attributes or value; expected {expected}")


def single_x509(name: str, entry: tuple[int, bytes]) -> bytes:
    attributes, value = entry
    # GetVariable may also return the deprecated authenticated-write bit, but
    # never append-write. Enhanced authentication changes the payload format.
    if attributes not in (0x27, 0x37):
        raise VerificationError(f"{name}: unexpected authenticated-variable attributes")
    if len(value) < 28:
        raise VerificationError(f"{name}: truncated EFI_SIGNATURE_LIST")
    kind = uuid.UUID(bytes_le=value[:16])
    total, header, signature = struct.unpack_from("<III", value, 16)
    if kind != X509 or total != len(value) or header != 0 or signature < 17:
        raise VerificationError(f"{name}: expected exactly one X.509 signature list")
    if total != 28 + signature:
        raise VerificationError(f"{name}: expected exactly one X.509 signature")
    return value[44:]


def reference_cert(path: Path, pin: str) -> bytes:
    if not PIN.fullmatch(pin):
        raise VerificationError(f"{path}: expected a lowercase SHA-256 DER digest")
    raw = read_regular(path, MAX_CERT)
    try:
        match = PEM.fullmatch(raw.decode("ascii"))
        if not match:
            raise ValueError("expected one PEM X.509 certificate")
        der = ssl.PEM_cert_to_DER_cert(raw.decode("ascii"))
    except (UnicodeError, ValueError) as error:
        raise VerificationError(f"{path}: invalid single PEM certificate: {error}") from error
    if hashlib.sha256(der).hexdigest() != pin:
        raise VerificationError(f"{path}: certificate differs from reviewed DER SHA-256")
    result = subprocess.run(("openssl", "x509", "-inform", "DER", "-noout"),
                            input=der, capture_output=True, check=False)
    if result.returncode:
        raise VerificationError(f"{path}: OpenSSL rejected X.509 certificate")
    return der


def verify(directory: Path, certs: dict[str, tuple[Path, str]]) -> dict[str, str]:
    expected = {name: reference_cert(*certs[name]) for name in ("PK", "KEK", "db")}
    if len(set(expected.values())) != 3:
        raise VerificationError("PK, KEK and db must use distinct certificates")
    modes = ("SecureBoot", "SetupMode", "AuditMode")
    anchors = ("PK", "KEK", "db")
    state = read_state(directory, modes)
    check_mode("SecureBoot", state["SecureBoot"], 1)
    check_mode("SetupMode", state["SetupMode"], 0)
    if "AuditMode" in state:
        check_mode("AuditMode", state["AuditMode"], 0)
    state.update(read_state(directory, anchors))
    for name in expected:
        if single_x509(name, state[name]) != expected[name]:
            raise VerificationError(f"{name}: enrolled certificate differs from reviewed certificate")
    if read_state(directory, modes + anchors) != state:
        raise VerificationError("UEFI variables changed during verification")
    return {name: hashlib.sha256(expected[name]).hexdigest() for name in expected}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--efivars", type=Path, default=Path("/sys/firmware/efi/efivars"))
    for name in ("pk", "kek", "db"):
        parser.add_argument(f"--{name}-cert", type=Path, required=True)
        parser.add_argument(f"--{name}-sha256", required=True,
                            help="independently reviewed SHA-256 of certificate DER")
    args = parser.parse_args()
    certs = {name.upper() if name != "db" else "db":
             (getattr(args, f"{name}_cert"), getattr(args, f"{name}_sha256"))
             for name in ("pk", "kek", "db")}
    try:
        pins = verify(args.efivars, certs)
    except (VerificationError, OSError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    print("PASS: active Secure Boot, no Setup/Audit mode, exact PK/KEK/db X.509 anchors")
    for name, pin in pins.items():
        print(f"{name} DER SHA-256: {pin}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
