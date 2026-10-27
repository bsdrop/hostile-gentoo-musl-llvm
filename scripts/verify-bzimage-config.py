#!/usr/bin/env python3
"""Bind a gzip-compressed x86 bzImage to its exported config and release.

The kernel's CONFIG_IKCONFIG payload is inside the compressed ELF in a
bzImage. Comparing a separate .config file alone does not establish which
options the binary actually contains. Fail closed on unsupported compression.
"""

import argparse
import hashlib
import re
import struct
import sys
import zlib
from pathlib import Path


MAX_IMAGE = 64 * 1024 * 1024
MAX_VMLINUX = 256 * 1024 * 1024
MAX_CONFIG = 2 * 1024 * 1024
MAX_GZIP_CANDIDATES = 32
GZIP_MAGIC = b"\x1f\x8b\x08"
START = b"IKCFG_ST"
END = b"IKCFG_ED"


class InvalidImage(ValueError):
    """The supplied files do not identify one verified x86 kernel build."""


def single_gzip(data: bytes, limit: int, *, allow_trailing: bool = False) -> bytes:
    decoder = zlib.decompressobj(wbits=31)
    payload = decoder.decompress(data, limit + 1)
    if len(payload) > limit or not decoder.eof or (decoder.unused_data and not allow_trailing):
        raise InvalidImage("gzip stream is truncated, oversized, or has trailing data")
    return payload


def embedded_config(image: bytes) -> bytes:
    if (len(image) < 0x400 or image[0x1FE:0x200] != b"\x55\xaa"
            or image[0x202:0x206] != b"HdrS"):
        raise InvalidImage("not an x86 bzImage with a boot protocol header")
    setup_sectors = image[0x1F1] or 4
    payload_start = (setup_sectors + 1) * 512
    if payload_start >= len(image):
        raise InvalidImage("bzImage setup length exceeds the image")
    matches = []
    attempts = 0
    position = image.find(GZIP_MAGIC, payload_start)
    while position != -1:
        attempts += 1
        if attempts > MAX_GZIP_CANDIDATES:
            raise InvalidImage("too many gzip signatures in the kernel payload")
        try:
            candidate = single_gzip(image[position:], MAX_VMLINUX, allow_trailing=True)
        except (InvalidImage, zlib.error):
            pass
        else:
            if candidate.startswith(b"\x7fELF"):
                matches.append(candidate)
        position = image.find(GZIP_MAGIC, position + 1)
    if len(matches) != 1:
        raise InvalidImage(f"expected one gzip-compressed ELF payload, found {len(matches)}")
    kernel = matches[0]
    if kernel.count(START) != 1 or kernel.count(END) != 1:
        raise InvalidImage("expected exactly one embedded kernel config")
    start = kernel.index(START) + len(START)
    end = kernel.index(END)
    if start >= end:
        raise InvalidImage("embedded kernel config markers are reversed")
    try:
        return single_gzip(kernel[start:end], MAX_CONFIG)
    except zlib.error as error:
        raise InvalidImage("embedded kernel config is not a valid gzip stream") from error


def image_release(image: bytes) -> str:
    if (len(image) < 0x400 or image[0x1FE:0x200] != b"\x55\xaa"
            or image[0x202:0x206] != b"HdrS"):
        raise InvalidImage("not an x86 bzImage with a boot protocol header")
    setup_sectors = image[0x1F1] or 4
    setup_end = (setup_sectors + 1) * 512
    pointer = struct.unpack_from("<H", image, 0x20E)[0]
    start = 0x200 + pointer
    if pointer == 0 or start >= setup_end:
        raise InvalidImage("kernel version pointer is outside the setup header")
    terminator = image.find(b"\0", start, setup_end)
    if terminator < 0:
        raise InvalidImage("kernel version string is unterminated")
    version = image[start:terminator].decode("ascii", errors="strict")
    return version.split(" ", 1)[0]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel", required=True, type=Path)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--uname", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.kernel.stat().st_size > MAX_IMAGE:
            raise InvalidImage("kernel image exceeds the 64 MiB input limit")
        if args.config.stat().st_size > MAX_CONFIG or args.uname.stat().st_size > 128:
            raise InvalidImage("exported config or release is oversized")
        image = args.kernel.read_bytes()
        config = args.config.read_bytes()
        release_bytes = args.uname.read_bytes()
        if not re.fullmatch(rb"[A-Za-z0-9._+-]+-strict\n?", release_bytes):
            raise InvalidImage("exported release is malformed")
        release = release_bytes.decode("ascii").rstrip("\n")
        if image_release(image) != release:
            raise InvalidImage("bzImage header release differs from exported uname")
        actual = embedded_config(image)
        if actual != config:
            raise InvalidImage("embedded kernel config differs from exported config")
        digest = hashlib.sha256(actual).hexdigest()
        print(f"Verified bzImage release {release} and embedded config SHA-256 {digest}")
        return 0
    except (InvalidImage, OSError, UnicodeError, struct.error) as error:
        print(f"bzImage verification failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
