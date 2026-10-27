"""Bounded zstd/newc reader shared by the initrd signing gates."""

import os
import re
import selectors
import stat
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path


MAX_COMPRESSED = 64 * 1024 * 1024
MAX_UNCOMPRESSED = 128 * 1024 * 1024


class InitrdError(Exception):
    """An initrd cannot be safely inspected or fails its reviewed policy."""


@dataclass(frozen=True)
class Member:
    mode: int
    uid: int
    gid: int
    nlink: int
    offset: int
    size: int
    rdev_major: int
    rdev_minor: int


def bounded_file(path: Path) -> bytes:
    descriptor = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAX_COMPRESSED:
            raise InitrdError("initrd must be a nonempty regular file within the reviewed size cap")
        data = bytearray()
        while block := os.read(descriptor, 1024 * 1024):
            data.extend(block)
            if len(data) > MAX_COMPRESSED:
                raise InitrdError("compressed initrd exceeds the reviewed size cap")
        after = os.fstat(descriptor)
        if (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns) != (
                after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns,
                after.st_ctime_ns):
            raise InitrdError("initrd changed while it was read")
        return bytes(data)
    finally:
        os.close(descriptor)


def decompress_zstd(compressed: bytes) -> bytes:
    with tempfile.NamedTemporaryFile(prefix="gentooshit-initrd-", suffix=".zst") as source:
        source.write(compressed)
        source.flush()
        process = subprocess.Popen(["zstd", "-M128MB", "-dc", "--", source.name],
                                   stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL)
        assert process.stdout is not None
        try:
            chunks: list[bytes] = []
            total = 0
            deadline = time.monotonic() + 30
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ)
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or not selector.select(remaining):
                        raise InitrdError("initrd decompression exceeded the time limit")
                    block = os.read(process.stdout.fileno(), 1024 * 1024)
                    if not block:
                        break
                    total += len(block)
                    if total > MAX_UNCOMPRESSED:
                        raise InitrdError("expanded initrd exceeds the reviewed size cap")
                    chunks.append(block)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise InitrdError("initrd decompression exceeded the time limit")
            try:
                status = process.wait(timeout=remaining)
            except subprocess.TimeoutExpired as error:
                raise InitrdError("initrd decompression exceeded the time limit") from error
            if status != 0:
                raise InitrdError("initrd is not one valid zstd stream")
            return b"".join(chunks)
        finally:
            process.stdout.close()
            if process.poll() is None:
                process.kill()
                process.wait()


def align4(offset: int) -> int:
    return (offset + 3) & ~3


def parse_newc(archive: bytes) -> dict[str, Member]:
    members: dict[str, Member] = {}
    offset = 0
    while True:
        if offset + 110 > len(archive) or archive[offset:offset + 6] != b"070701":
            raise InitrdError("initrd is not one newc CPIO archive")
        header = archive[offset + 6:offset + 110]
        if not re.fullmatch(rb"[0-9A-Fa-f]{104}", header):
            raise InitrdError("initrd has malformed newc fields")
        try:
            fields = [int(header[index:index + 8], 16) for index in range(0, 104, 8)]
        except ValueError as error:
            raise InitrdError("initrd has malformed newc fields") from error
        mode, uid, gid, nlink, size, rdev_major, rdev_minor, namesize = (
            fields[1], fields[2], fields[3], fields[4], fields[6],
            fields[9], fields[10], fields[11])
        if not 1 <= namesize <= 4096 or size > MAX_UNCOMPRESSED:
            raise InitrdError("initrd member exceeds a reviewed size bound")
        name_start = offset + 110
        name_end = name_start + namesize
        if name_end > len(archive) or archive[name_end - 1] != 0:
            raise InitrdError("initrd member name is truncated or unterminated")
        name_bytes = archive[name_start:name_end - 1]
        if b"\0" in name_bytes:
            raise InitrdError("initrd member name contains a hidden NUL")
        try:
            name = name_bytes.decode("utf-8")
        except UnicodeDecodeError as error:
            raise InitrdError("initrd member name is not UTF-8") from error
        components = name.split("/")
        if (not name or name.startswith("/") or "" in components or
                ".." in components or (name != "." and "." in components)):
            raise InitrdError("initrd member has an unsafe path")
        data_start = align4(name_end)
        data_end = data_start + size
        if data_end > len(archive):
            raise InitrdError("initrd member data is truncated")
        offset = align4(data_end)
        if any(archive[name_end:data_start]) or any(archive[data_end:offset]):
            raise InitrdError("initrd member padding is not zero")
        if name == "TRAILER!!!":
            if size or any(archive[offset:]):
                raise InitrdError("initrd has data after its CPIO trailer")
            return members
        if name in members:
            raise InitrdError(f"initrd has a duplicate member: {name}")
        members[name] = Member(mode, uid, gid, nlink, data_start, size,
                               rdev_major, rdev_minor)
        if len(members) > 50000:
            raise InitrdError("initrd has too many members")
