#!/usr/bin/env python3
"""Bridge the QEMU serial socket to a log and an input FIFO.

Run alongside scripts/launch-vm.sh, then write commands to
qemu-run/vmctl.cmd and read qemu-run/serial.log. Set GENTOO_RUNTIME_DIR
when using a separate VM runtime directory.
"""

import os
import selectors
import socket
import stat
import sys
import time
from pathlib import Path


REPO = Path(__file__).resolve().parent.parent
RUNTIME = Path(os.environ.get("GENTOO_RUNTIME_DIR", REPO / "qemu-run"))
SOCK = RUNTIME / "serial.sock"
LOG = RUNTIME / "serial.log"
FIFO = RUNTIME / "vmctl.cmd"


def main() -> int:
    if len(sys.argv) != 1:
        if len(sys.argv) == 2 and sys.argv[1] in ("-h", "--help"):
            print(__doc__.strip())
            return 0
        print("Usage: vmctl.py (set GENTOO_RUNTIME_DIR for a non-default VM)", file=sys.stderr)
        return 2
    os.umask(0o077)
    RUNTIME.mkdir(parents=True, exist_ok=True)
    if RUNTIME.stat().st_uid != os.geteuid():
        print(f"Runtime directory is not owned by this user: {RUNTIME}", file=sys.stderr)
        return 1
    RUNTIME.chmod(0o700)
    serial = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    for _ in range(120):
        try:
            serial.connect(str(SOCK))
            break
        except (FileNotFoundError, ConnectionRefusedError):
            time.sleep(0.5)
    else:
        print(f"Could not connect to {SOCK}", file=sys.stderr)
        serial.close()
        return 1

    # An existing FIFO may belong to another bridge. Never steal it.
    try:
        os.mkfifo(FIFO, 0o600)
    except FileExistsError:
        print(f"FIFO already exists: {FIFO}", file=sys.stderr)
        serial.close()
        return 1

    fifo_fd = -1
    log_fd = -1
    try:
        # O_RDWR keeps the read end alive when a writer closes its descriptor.
        fifo_fd = os.open(FIFO, os.O_RDWR | os.O_NONBLOCK)
        serial.setblocking(False)
        # The log may contain credentials echoed by a guest. Never follow an
        # old symlink, and repair an existing file's permissions before writing.
        log_fd = os.open(LOG, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        metadata = os.fstat(log_fd)
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != os.geteuid():
            raise ValueError(f"Serial log must be a regular file owned by this user: {LOG}")
        os.fchmod(log_fd, 0o600)
        with os.fdopen(log_fd, "ab", buffering=0) as log, selectors.DefaultSelector() as selector:
            log_fd = -1
            selector.register(serial, selectors.EVENT_READ)
            selector.register(fifo_fd, selectors.EVENT_READ)
            while True:
                for key, _ in selector.select():
                    if key.fileobj == serial:
                        data = serial.recv(4096)
                        if not data:
                            log.write(b"\n[vmctl] serial closed\n")
                            return 0
                        log.write(data)
                    else:
                        data = os.read(fifo_fd, 4096)
                        if data:
                            serial.sendall(data)
    finally:
        if log_fd >= 0:
            os.close(log_fd)
        if fifo_fd >= 0:
            os.close(fifo_fd)
        serial.close()
        FIFO.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except (OSError, ValueError) as error:
        print(f"Serial bridge failed: {error}", file=sys.stderr)
        sys.exit(1)
