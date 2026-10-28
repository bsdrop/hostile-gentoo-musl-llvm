#!/usr/bin/env python3
"""Submit a private LUKS test key to the Secure Boot VM without a serial log.

Connect directly to QEMU's serial socket before running vmctl.py. No bytes from
the VM or the key are printed or written to disk. An SSH/guest check must still
confirm that unlocking actually succeeded.
"""

import argparse
import os
import re
import socket
import stat
import sys
import time
from pathlib import Path


PROMPT = re.compile(rb"(?:enter|provide|type)[^\r\n]{0,120}passphrase|passphrase[^\r\n]{0,120}(?:disk|volume|device)|password for[^\r\n]{0,120}(?:disk|volume|device)", re.I)
CHAR_DELAY_SECONDS = 0.30


def private_key(path: Path) -> bytes:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        metadata = os.fstat(fd)
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != os.geteuid():
            raise ValueError("key file must be a regular file owned by the current user")
        if metadata.st_mode & 0o077:
            raise ValueError("key file must not be accessible to group or others")
        key = os.read(fd, 1025)
    finally:
        os.close(fd)
    if not 1 <= len(key) <= 1024 or b"\r" in key or b"\n" in key or b"\0" in key:
        raise ValueError("key must be 1–1024 bytes with no newline or NUL")
    return key


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key-file", type=Path, required=True)
    parser.add_argument("--runtime", type=Path, default=Path(__file__).resolve().parent.parent / "qemu-run/secureboot")
    parser.add_argument("--timeout", type=int, default=180)
    args = parser.parse_args()
    os.umask(0o077)
    if not 1 <= args.timeout <= 900:
        parser.error("--timeout must be 1–900 seconds")
    if args.runtime.stat().st_uid != os.geteuid() or args.runtime.stat().st_mode & 0o077:
        raise ValueError("runtime directory must be private and owned by the current user")
    if (args.runtime / "vmctl.cmd").exists():
        raise ValueError("stop vmctl.py before unlocking so it cannot record an echoed key")
    key = private_key(args.key_file)
    deadline = time.monotonic() + args.timeout
    serial = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    while True:
        try:
            serial.connect(str(args.runtime / "serial.sock"))
            break
        except (FileNotFoundError, ConnectionRefusedError):
            if time.monotonic() >= deadline:
                raise TimeoutError("QEMU serial socket did not accept a connection")
            time.sleep(0.25)
    with serial:
        serial.settimeout(1.0)
        recent = b""
        nudged = False
        nudge_at = time.monotonic() + 8
        while time.monotonic() < deadline:
            try:
                chunk = serial.recv(4096)
            except socket.timeout:
                if not nudged and time.monotonic() >= nudge_at:
                    serial.sendall(b"\n")
                    nudged = True
                    # A previous prompt may be partly buffered. After the
                    # empty wake-up line, wait for a fresh prompt rather
                    # than matching stale text and sending the key early.
                    recent = b""
                continue
            if not chunk:
                raise ConnectionError("QEMU serial socket closed before the passphrase prompt")
            recent = (recent + chunk)[-8192:]
            if PROMPT.search(recent):
                # The emulated UART has a small FIFO. A direct NVMe boot
                # accepted 120 ms, but an own-key OVMF boot with two NVMe
                # devices dropped characters at that pace. The same key
                # unlocked at 300 ms after the complete prompt settled.
                time.sleep(1.0)
                for character in key:
                    serial.sendall(bytes((character,)))
                    time.sleep(CHAR_DELAY_SECONDS)
                serial.sendall(b"\n")
                # QEMU's socket chardev can discard pending input when its
                # client closes immediately after sendall(). Keep reading
                # until the guest has consumed the line and finished the KDF.
                post_send_deadline = min(deadline, time.monotonic() + 15)
                response = b""
                while time.monotonic() < post_send_deadline:
                    try:
                        reply = serial.recv(4096)
                    except socket.timeout:
                        continue
                    if not reply:
                        raise ConnectionError("serial socket closed before LUKS unlock could be checked")
                    response = (response + reply)[-8192:]
                    if b"No key available with this passphrase" in response:
                        raise ValueError("guest rejected the LUKS key")
                print("LUKS key submitted over the private serial socket; verify guest boot separately.")
                return 0
        raise TimeoutError("LUKS passphrase prompt was not observed; no key was sent")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, TimeoutError, ConnectionError) as error:
        print(f"Unlock failed: {error}", file=sys.stderr)
        sys.exit(1)
