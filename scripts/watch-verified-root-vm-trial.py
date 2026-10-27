#!/usr/bin/env python3
"""Exercise one-shot verified-root B and reset a stalled disposable QEMU once.

This is a host-side VM trial supervisor. It cannot replace a physical host's
hardware watchdog or prove that an unresponsive guest is corrupt. The known A
slot must be first in BootOrder before it arms BootNext for B.
"""

import argparse
import json
import os
import re
import socket
import stat
import struct
import subprocess
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
A_HASH = "0008a8098c16a499d47bb977e15288bcf553405b41138ef267b8da22a233de64"
B_HASH = "4621f49468f62ac5c38dcdb7fcafaabd4e0f8842df4b8743cd6a5dc6bb58a441"
STATE_COMMAND = r'''set -e
state=$(efibootmgr)
printf 'BOOT=%s\n' "$(printf '%s\n' "$state" | sed -n 's/^BootCurrent: //p')"
printf 'ORDER=%s\n' "$(printf '%s\n' "$state" | sed -n 's/^BootOrder: //p')"
printf 'NEXT=%s\n' "$(printf '%s\n' "$state" | sed -n 's/^BootNext: //p')"
printf 'ROOT=%s\n' "$(veritysetup status gentooshit-verified-root | sed -n 's/^[[:space:]]*root hash:[[:space:]]*//p')"
printf 'VERITY=%s\n' "$(veritysetup status gentooshit-verified-root | sed -n 's/^[[:space:]]*status:[[:space:]]*//p')"
printf 'SELINUX=%s\n' "$(getenforce)"
for variable in SecureBoot SetupMode; do
  file=$(find /sys/firmware/efi/efivars -maxdepth 1 -name "$variable-*" -print -quit)
  test -n "$file"
  printf '%s=%s\n' "$variable" "$(od -An -tu1 -j4 -N1 "$file" | tr -d '[:space:]')"
done'''


class TrialError(Exception):
    """Identity, boot state, or recovery did not satisfy the trial gates."""


def private_path(path: Path, kind: str) -> None:
    info = path.lstat()
    expected = {"directory": stat.S_ISDIR, "file": stat.S_ISREG,
                "socket": stat.S_ISSOCK}[kind]
    if (not expected(info.st_mode) or info.st_uid != os.geteuid() or
            (kind != "socket" and info.st_mode & 0o077)):
        raise TrialError(f"unsafe private {kind}: {path}")


class QMP:
    def __init__(self, runtime: Path, expected_pid: int, expected_name: str,
                 disk: Path, esp: Path) -> None:
        qmp_path = runtime / "qmp.sock"
        private_path(runtime, "directory")
        private_path(qmp_path, "socket")
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(5)
        self.sock.connect(str(qmp_path))
        self.stream = self.sock.makefile("rwb", buffering=0)
        pid, uid, _ = struct.unpack("3i", self.sock.getsockopt(
            socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i")))
        if pid != expected_pid or uid != os.geteuid():
            raise TrialError("QMP peer is not the explicitly selected QEMU process")
        executable = os.readlink(f"/proc/{pid}/exe")
        if Path(executable).name != "qemu-system-x86_64":
            raise TrialError("QMP peer executable is not qemu-system-x86_64")
        greeting = self.receive()
        if "QMP" not in greeting:
            raise TrialError("QMP greeting is absent")
        self.command("qmp_capabilities")
        if self.command("query-name") != {"name": expected_name}:
            raise TrialError("QEMU name differs from the disposable trial")
        self.running()
        blocks = self.command("query-block")
        if not isinstance(blocks, list):
            raise TrialError("QEMU block inventory is malformed")
        for device, expected in (("guestdisk", disk), ("esp", esp)):
            matches = [block for block in blocks if block.get("device") == device]
            if len(matches) != 1 or not isinstance(matches[0].get("inserted"), dict):
                raise TrialError(f"QEMU lacks exact {device} block node")
            image = matches[0]["inserted"].get("image", {})
            filename = image.get("filename")
            if (not isinstance(filename, str) or
                    Path(filename).resolve(strict=True) != expected.resolve(strict=True) or
                    image.get("format") != "raw"):
                raise TrialError(f"QEMU {device} is not the selected disposable raw file")

    def receive(self) -> dict:
        line = self.stream.readline()
        if not line or len(line) > 1024 * 1024:
            raise TrialError("QMP closed or returned an oversized response")
        response = json.loads(line)
        if not isinstance(response, dict):
            raise TrialError("QMP response is not an object")
        return response

    def command(self, name: str):
        self.stream.write((json.dumps({"execute": name, "id": name}) + "\n").encode())
        for _ in range(128):
            response = self.receive()
            if response.get("id") != name:
                if "event" in response:
                    continue
                raise TrialError("unexpected QMP response identifier")
            if "error" in response or "return" not in response:
                raise TrialError(f"QMP {name} failed: {response.get('error')}")
            return response["return"]
        raise TrialError("too many QMP events before command reply")

    def running(self) -> None:
        status = self.command("query-status")
        if status.get("status") != "running" or status.get("running") is not True:
            raise TrialError("selected QEMU is not running")

    def reset_once(self) -> None:
        self.running()
        if self.command("system_reset") != {}:
            raise TrialError("QMP reset returned an unexpected response")

    def close(self) -> None:
        self.stream.close()
        self.sock.close()


def parse_state(output: str) -> dict[str, str]:
    values: dict[str, str] = {}
    names = {"BOOT", "ORDER", "NEXT", "ROOT", "VERITY", "SELINUX",
             "SecureBoot", "SetupMode"}
    for line in output.splitlines():
        name, separator, value = line.partition("=")
        if not separator or name not in names or name in values:
            raise TrialError("guest boot probe has duplicate or unexpected fields")
        values[name] = value
    if values.keys() != names:
        raise TrialError("guest boot probe is incomplete")
    if (not re.fullmatch(r"[0-9A-Fa-f]{4}", values["BOOT"]) or
            not re.fullmatch(r"[0-9A-Fa-f]{4}(?:,[0-9A-Fa-f]{4})*", values["ORDER"]) or
            (values["NEXT"] and not re.fullmatch(r"[0-9A-Fa-f]{4}", values["NEXT"])) or
            not re.fullmatch(r"[0-9a-f]{64}", values["ROOT"])):
        raise TrialError("guest boot probe has malformed identity")
    values["BOOT"] = values["BOOT"].upper()
    values["ORDER"] = values["ORDER"].upper()
    values["NEXT"] = values["NEXT"].upper()
    return values


def valid_state(values: dict[str, str], boot: str, root_hash: str,
                known: str, *, next_boot: str = "") -> bool:
    return (values["BOOT"] == boot and values["ROOT"] == root_hash and
            values["ORDER"].split(",")[0] == known and
            values["NEXT"] == next_boot and values["VERITY"] == "verified" and
            values["SELINUX"] == "Enforcing" and
            values["SecureBoot"] == "1" and values["SetupMode"] == "0")


def guest_command(runtime: Path, ssh_port: int, ssh_key: Path,
                  command: str, *, allow_unavailable: bool = False) -> str | None:
    environment = os.environ.copy()
    environment.update(GENTOO_RUNTIME_DIR=str(runtime), GENTOO_SSH_PORT=str(ssh_port),
                       GENTOO_SSH_KEY=str(ssh_key))
    try:
        result = subprocess.run([str(ROOT / "scripts/gssh"), command],
                                env=environment, capture_output=True, text=True,
                                timeout=20, check=False)
    except subprocess.TimeoutExpired:
        if allow_unavailable:
            return None
        raise TrialError("guest SSH command timed out") from None
    if result.returncode:
        if allow_unavailable and result.returncode == 255 and not any(
                marker in result.stderr for marker in (
                    "Host key verification failed", "REMOTE HOST IDENTIFICATION HAS CHANGED",
                    "Permission denied (publickey)")):
            return None
        raise TrialError(f"guest SSH command failed: {result.stderr[:300].strip()}")
    return result.stdout


def probe(runtime: Path, ssh_port: int, ssh_key: Path) -> dict[str, str] | None:
    output = guest_command(runtime, ssh_port, ssh_key, STATE_COMMAND,
                           allow_unavailable=True)
    return None if output is None else parse_state(output)


def wait_boot(runtime: Path, ssh_port: int, ssh_key: Path, qmp: QMP,
              known: str, trial: str, seconds: int) -> str | None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        values = probe(runtime, ssh_port, ssh_key)
        if values is not None:
            if valid_state(values, trial, B_HASH, known):
                return "trial"
            if valid_state(values, known, A_HASH, known):
                return "fallback"
            raise TrialError(f"guest reached an unexpected boot state: {values}")
        qmp.running()
        time.sleep(min(5, max(0, deadline - time.monotonic())))
    return None


def unlock(runtime: Path, key_file: Path) -> None:
    result = subprocess.run([str(ROOT / "scripts/unlock-secure-vm.py"),
                             "--runtime", str(runtime), "--key-file", str(key_file),
                             "--timeout", "120"], capture_output=True, text=True,
                            timeout=130, check=False)
    if result.returncode or "LUKS key submitted" not in result.stdout:
        raise TrialError(f"private LUKS unlock failed: {result.stderr[:300].strip()}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--qemu-pid", type=int, required=True)
    parser.add_argument("--disk", type=Path, required=True)
    parser.add_argument("--esp", type=Path, required=True)
    parser.add_argument("--ssh-port", type=int, required=True)
    parser.add_argument("--ssh-key", type=Path, required=True)
    parser.add_argument("--luks-key-file", type=Path, required=True)
    parser.add_argument("--trial-timeout", type=int, default=240)
    parser.add_argument("--recovery-timeout", type=int, default=240)
    args = parser.parse_args()
    qmp = None
    try:
        if (not 1 <= args.ssh_port <= 65535 or args.qemu_pid <= 1 or
                not 120 <= args.trial_timeout <= 900 or
                not 120 <= args.recovery_timeout <= 900):
            raise TrialError("invalid port, PID, or boot deadline")
        runtime = args.runtime.resolve(strict=True)
        for file in (args.ssh_key, args.luks_key_file, runtime / "guest_known_hosts"):
            private_path(file, "file")
        for file in (args.disk, args.esp):
            info = file.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid():
                raise TrialError(f"disposable disk is missing or unowned: {file}")
        qmp = QMP(runtime, args.qemu_pid, "gentoo-verified-ab-trial",
                  args.disk, args.esp)
        known, trial = "0008", "0009"
        state = probe(runtime, args.ssh_port, args.ssh_key)
        if state is None or not valid_state(state, known, A_HASH, known):
            raise TrialError(f"known A boot is not healthy and default: {state}")
        guest_command(runtime, args.ssh_port, args.ssh_key,
                      f"efibootmgr -n {trial} >/dev/null")
        armed = probe(runtime, args.ssh_port, args.ssh_key)
        if armed is None or not valid_state(armed, known, A_HASH, known,
                                            next_boot=trial):
            raise TrialError("one-shot B BootNext did not persist")
        print("Armed BootNext B with A first in BootOrder; rebooting disposable VM.",
              file=sys.stderr, flush=True)
        guest_command(runtime, args.ssh_port, args.ssh_key, "reboot",
                      allow_unavailable=True)
        unlock(runtime, args.luks_key_file)
        first = wait_boot(runtime, args.ssh_port, args.ssh_key, qmp,
                          known, trial, args.trial_timeout)
        if first is not None:
            print(json.dumps({"result": first, "qmp_resets": 0,
                              "known_hash": A_HASH, "trial_hash": B_HASH},
                             sort_keys=True))
            return 0
        print("Trial deadline expired without a verified boot; resetting selected QEMU once.",
              file=sys.stderr, flush=True)
        qmp.reset_once()
        unlock(runtime, args.luks_key_file)
        second = wait_boot(runtime, args.ssh_port, args.ssh_key, qmp,
                           known, trial, args.recovery_timeout)
        if second != "fallback":
            raise TrialError(f"reset did not recover verified A: {second}")
        print(json.dumps({"result": "automatic-fallback", "qmp_resets": 1,
                          "known_hash": A_HASH, "trial_hash": B_HASH},
                         sort_keys=True))
        return 0
    except (TrialError, OSError, ValueError, KeyError, TypeError,
            json.JSONDecodeError, subprocess.TimeoutExpired) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    finally:
        if qmp is not None:
            qmp.close()


if __name__ == "__main__":
    raise SystemExit(main())
