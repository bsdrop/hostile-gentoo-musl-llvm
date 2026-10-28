#!/usr/bin/env python3
"""Observe one real QEMU watchdog expiry and reset on an exact disposable VM.

This is read-only QMP evidence. A separate guest gate must authenticate the
signed B before arming and the recovered A after the reset. Do not substitute
QMP system_reset for a watchdog event.
"""

import argparse
import json
import os
import re
import select
import socket
import stat
import struct
import sys
import time
from pathlib import Path


MAX_LINE = 1024 * 1024
MAX_DUPLICATE_RESET_US = 250_000
VM_NAME = re.compile(r"[A-Za-z0-9_.-]+\Z")
BLOCK_NAME = re.compile(r"[A-Za-z0-9_.-]+\Z")


class TrialError(Exception):
    """The target identity or watchdog event sequence differed."""


def private_path(path: Path, *, kind: str) -> None:
    info = path.lstat()
    expected = {"directory": stat.S_ISDIR, "socket": stat.S_ISSOCK,
                "file": stat.S_ISREG}[kind]
    if not expected(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise TrialError(f"unsafe private {kind}: {path}")


def parse_block(raw: str) -> tuple[str, str, Path]:
    name, separator, rest = raw.partition("=")
    image_format, delimiter, filename = rest.partition(":")
    path = Path(filename)
    if (not separator or not delimiter or not BLOCK_NAME.fullmatch(name) or
            image_format not in ("raw", "qcow2") or not path.is_absolute()):
        raise TrialError("--block needs NAME=raw|qcow2:/absolute/file")
    return name, image_format, path


class QMP:
    def __init__(self, runtime: Path, pid: int, name: str,
                 blocks: list[tuple[str, str, Path]]) -> None:
        private_path(runtime, kind="directory")
        private_path(runtime / "qmp.sock", kind="socket")
        self.socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.socket.connect(str(runtime / "qmp.sock"))
        peer_pid, peer_uid, _ = struct.unpack("3i", self.socket.getsockopt(
            socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i")))
        if peer_pid != pid or peer_uid != os.geteuid():
            raise TrialError("QMP peer PID or UID differs from the selected VM")
        if Path(os.readlink(f"/proc/{pid}/exe")).name != "qemu-system-x86_64":
            raise TrialError("QMP peer executable is not QEMU x86_64")
        self.buffer = bytearray()
        if "QMP" not in self.receive(time.monotonic() + 5):
            raise TrialError("QMP greeting is absent")
        self.command("qmp_capabilities")
        if self.command("query-name") != {"name": name}:
            raise TrialError("QEMU name differs from selected VM")
        inventory = self.command("query-block")
        if not isinstance(inventory, list):
            raise TrialError("QEMU block inventory is malformed")
        for device, image_format, path in blocks:
            private_path(path, kind="file")
            matches = [entry for entry in inventory if entry.get("device") == device]
            if len(matches) != 1:
                raise TrialError(f"QEMU block device {device} is not unique")
            image = matches[0].get("inserted", {}).get("image", {})
            filename = image.get("filename")
            if (image.get("format") != image_format or not isinstance(filename, str) or
                    Path(filename).resolve(strict=True) != path.resolve(strict=True)):
                raise TrialError(f"QEMU block device {device} differs")
        status = self.command("query-status")
        if status.get("status") != "running" or status.get("running") is not True:
            raise TrialError("selected QEMU is not running")

    def receive(self, deadline: float) -> dict:
        while True:
            line, separator, remaining = self.buffer.partition(b"\n")
            if separator:
                if len(line) > MAX_LINE:
                    raise TrialError("QMP line exceeds 1 MiB")
                self.buffer = bytearray(remaining)
                try:
                    message = json.loads(line)
                except (UnicodeError, ValueError) as error:
                    raise TrialError("malformed QMP JSON") from error
                if not isinstance(message, dict):
                    raise TrialError("QMP message is not an object")
                return message
            if len(self.buffer) > MAX_LINE:
                raise TrialError("QMP line exceeds 1 MiB")
            remaining_seconds = deadline - time.monotonic()
            if remaining_seconds <= 0:
                raise TimeoutError("QMP event deadline expired")
            ready, _, _ = select.select([self.socket], [], [], remaining_seconds)
            if not ready:
                raise TimeoutError("QMP event deadline expired")
            data = self.socket.recv(4096)
            if not data:
                raise TrialError("QMP socket closed")
            self.buffer.extend(data)

    def command(self, name: str):
        self.socket.sendall((json.dumps({"execute": name, "id": name}) + "\n").encode())
        for _ in range(128):
            response = self.receive(time.monotonic() + 5)
            if response.get("id") == name:
                if "error" in response or "return" not in response:
                    raise TrialError(f"QMP {name} failed: {response.get('error')}")
                return response["return"]
            if response.get("event") in ("WATCHDOG", "RESET"):
                raise TrialError("watchdog or reset occurred before QMP identity checks finished")
            if "event" not in response:
                raise TrialError("unexpected QMP command response")
        raise TrialError("too many QMP events before command response")

    def close(self) -> None:
        self.socket.close()


class Sequence:
    def __init__(self) -> None:
        self.stage = "waiting"
        self.events: list[dict] = []
        self.first_reset_us: int | None = None
        self.first_reset_data: dict | None = None
        self.reset_notifications = 0

    @staticmethod
    def timestamp_us(message: dict) -> int | None:
        value = message.get("timestamp")
        if not isinstance(value, dict):
            return None
        seconds, micros = value.get("seconds"), value.get("microseconds")
        if (type(seconds) is not int or type(micros) is not int or
                seconds < 0 or not 0 <= micros < 1_000_000):
            return None
        return seconds * 1_000_000 + micros

    def feed(self, message: dict) -> None:
        event = message.get("event")
        if not isinstance(event, str):
            raise TrialError("unexpected QMP non-event message")
        if event == "WATCHDOG":
            if self.stage != "waiting" or message.get("data") != {"action": "reset"}:
                raise TrialError("unexpected watchdog action or repeated expiry")
            self.stage = "watchdog"
            recorded = {"event": "WATCHDOG", "action": "reset"}
            if "timestamp" in message:
                recorded["timestamp"] = message["timestamp"]
            self.events.append(recorded)
        elif event == "RESET":
            if self.stage == "watchdog":
                self.stage = "reset"
                self.first_reset_us = self.timestamp_us(message)
                self.first_reset_data = message.get("data")
                self.reset_notifications = 1
                duplicate = False
            elif self.stage == "reset":
                current_us = self.timestamp_us(message)
                if (self.reset_notifications != 1 or self.first_reset_us is None or
                        current_us is None or
                        not isinstance(self.first_reset_data, dict) or
                        not 0 <= current_us - self.first_reset_us <= MAX_DUPLICATE_RESET_US or
                        message.get("data") != self.first_reset_data):
                    raise TrialError("unreviewed second RESET or reset loop")
                self.reset_notifications = 2
                duplicate = True
            else:
                raise TrialError("RESET lacks one preceding watchdog expiry")
            recorded = {"event": "RESET"}
            if "timestamp" in message:
                recorded["timestamp"] = message["timestamp"]
            if duplicate:
                recorded["duplicate_notification"] = True
            self.events.append(recorded)
        elif event in ("SHUTDOWN", "STOP", "GUEST_PANICKED"):
            raise TrialError(f"VM {event} occurred during watchdog observation")


def observe(qmp: QMP, trial_seconds: int, post_reset_seconds: int) -> list[dict]:
    sequence = Sequence()
    deadline = time.monotonic() + trial_seconds
    while sequence.stage != "reset":
        message = qmp.receive(deadline)
        before = sequence.stage
        sequence.feed(message)
        if before == "waiting" and sequence.stage == "watchdog":
            deadline = time.monotonic() + 10
    deadline = time.monotonic() + post_reset_seconds
    while True:
        try:
            message = qmp.receive(deadline)
        except TimeoutError:
            break
        sequence.feed(message)
    return sequence.events


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", required=True, type=Path)
    parser.add_argument("--qemu-pid", required=True, type=int)
    parser.add_argument("--vm-name", required=True)
    parser.add_argument("--block", required=True, action="append")
    parser.add_argument("--trial-seconds", type=int, default=180)
    parser.add_argument("--post-reset-seconds", type=int, default=90)
    args = parser.parse_args()
    if (args.qemu_pid <= 1 or not VM_NAME.fullmatch(args.vm_name) or
            not 10 <= args.trial_seconds <= 900 or
            not 5 <= args.post_reset_seconds <= 900):
        parser.error("invalid VM identity or watchdog deadline")
    try:
        blocks = [parse_block(item) for item in args.block]
        if not 1 <= len(blocks) <= 4 or len({item[0] for item in blocks}) != len(blocks):
            raise TrialError("provide one to four unique block devices")
        qmp = QMP(args.runtime, args.qemu_pid, args.vm_name, blocks)
        try:
            events = observe(qmp, args.trial_seconds, args.post_reset_seconds)
        finally:
            qmp.close()
        print(json.dumps({"vm": args.vm_name, "qemu_pid": args.qemu_pid,
                          "events": events, "watchdog_expiries": 1,
                          "reset_notifications": sum(event["event"] == "RESET"
                                                     for event in events),
                          "reset_episodes": 1}, sort_keys=True))
        return 0
    except (OSError, ValueError, TrialError, TimeoutError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
