#!/usr/bin/env python3
"""Admit a new QEMU process only within the reviewed host CPU and RAM budget.

This is an admission check, not a reservation: another process can consume
memory after the check. Existing VMs are never signalled or changed.
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path


MIB = 1024 * 1024
MEMINFO = Path("/proc/meminfo")
CGROUP_ROOT = Path("/sys/fs/cgroup")


class ResourceError(Exception):
    """The proposed VM exceeds the host-side admission policy."""


def positive_int(value: str, label: str, *, minimum: int = 1) -> int:
    if not re.fullmatch(r"[0-9]+", value):
        raise ResourceError(f"{label} must be a decimal integer")
    parsed = int(value)
    if parsed < minimum:
        raise ResourceError(f"{label} must be at least {minimum}")
    return parsed


def meminfo_mib(path: Path = MEMINFO) -> dict[str, int]:
    values: dict[str, int] = {}
    for line in path.read_text(encoding="ascii").splitlines():
        match = re.fullmatch(r"(MemTotal|MemAvailable|SwapTotal|SwapFree):\s+([0-9]+) kB", line)
        if match:
            values[match[1]] = int(match[2]) // 1024
    if not {"MemTotal", "MemAvailable"} <= values.keys():
        raise ResourceError("/proc/meminfo lacks MemTotal or MemAvailable")
    return values


def cgroup_remaining_mib() -> int | None:
    """Use the tightest finite cgroup-v2 memory limit on this process's path."""
    cgroups = Path("/proc/self/cgroup").read_text(encoding="ascii").splitlines()
    unified = [line.split("::", 1)[1] for line in cgroups if line.startswith("0::")]
    if not unified:
        return None
    relative = Path(unified[0].lstrip("/"))
    if any(part in ("", ".", "..") for part in relative.parts):
        raise ResourceError("unsafe unified cgroup path")
    current = (CGROUP_ROOT / relative).resolve()
    root = CGROUP_ROOT.resolve()
    if not current.is_relative_to(root):
        raise ResourceError("unified cgroup escaped its mount")
    remaining: list[int] = []
    while current.is_relative_to(root):
        limit_file = current / "memory.max"
        usage_file = current / "memory.current"
        if limit_file.is_file() and usage_file.is_file():
            limit = limit_file.read_text(encoding="ascii").strip()
            if limit != "max":
                if not limit.isdecimal():
                    raise ResourceError(f"malformed cgroup memory limit: {limit_file}")
                usage = usage_file.read_text(encoding="ascii").strip()
                if not usage.isdecimal():
                    raise ResourceError(f"malformed cgroup memory usage: {usage_file}")
                remaining.append(max(0, int(limit) - int(usage)) // MIB)
        if current == root:
            break
        current = current.parent
    return min(remaining) if remaining else None


def select_cpus(allowed: set[int], explicit: str | None) -> tuple[int, ...]:
    if not allowed:
        raise ResourceError("no host CPUs are available to this process")
    if explicit is None:
        selected = (10, 11) if {10, 11} <= allowed else tuple(sorted(allowed)[:2])
    else:
        names = explicit.split(",")
        if not 1 <= len(names) <= 2 or any(not re.fullmatch(r"[0-9]+", name) for name in names):
            raise ResourceError("GENTOO_HOST_CPUSET must name one or two CPU IDs")
        selected = tuple(int(name) for name in names)
    if len(set(selected)) != len(selected) or not set(selected) <= allowed:
        raise ResourceError("selected host CPUs are duplicated or outside the allowed affinity")
    return selected


def admission(memory_mb: int, vcpus: int, memory: dict[str, int],
              allowed: set[int], cgroup_mb: int | None,
              cpuset: str | None, reserve_text: str | None) -> dict:
    if not 1 <= vcpus <= 2:
        raise ResourceError("guest vCPU count must be 1 or 2")
    if not 256 <= memory_mb <= 262144:
        raise ResourceError("guest RAM must be 256–262144 MiB")
    total = memory["MemTotal"]
    available = memory["MemAvailable"]
    if total <= 0 or available < 0 or available > total:
        raise ResourceError("invalid host memory inventory")
    reserve = (max(4096, (total + 9) // 10) if reserve_text is None else
               positive_int(reserve_text, "GENTOO_VM_RESERVE_MB", minimum=1024))
    if cgroup_mb is not None:
        available = min(available, cgroup_mb)
    cpus = select_cpus(allowed, cpuset)
    if available < memory_mb + reserve:
        raise ResourceError(
            f"new VM needs {memory_mb} MiB plus {reserve} MiB host reserve; "
            f"only {available} MiB is currently available"
        )
    return {"guest_memory_mib": memory_mb, "guest_vcpus": vcpus,
            "host_cpus": list(cpus), "available_mib": available,
            "reserve_mib": reserve}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--memory-mb", required=True)
    parser.add_argument("--vcpus", required=True)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("command", nargs=argparse.REMAINDER,
                        help="QEMU command after --; omitted only for --dry-run")
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not args.dry_run and not command:
        parser.error("provide a QEMU command after --")
    try:
        report = admission(
            positive_int(args.memory_mb, "guest RAM"),
            positive_int(args.vcpus, "guest vCPUs"),
            meminfo_mib(), os.sched_getaffinity(0), cgroup_remaining_mib(),
            os.environ.get("GENTOO_HOST_CPUSET"),
            os.environ.get("GENTOO_VM_RESERVE_MB"),
        )
        if args.dry_run:
            print(json.dumps(report, sort_keys=True))
            return 0
        os.sched_setaffinity(0, set(report["host_cpus"]))
        current_nice = os.getpriority(os.PRIO_PROCESS, 0)
        if current_nice < 10:
            os.nice(10 - current_nice)
        print("VM resource gate: " + json.dumps(report, sort_keys=True),
              file=sys.stderr, flush=True)
        os.execvp(command[0], command)
    except (OSError, ValueError, ResourceError) as error:
        print(f"VM resource gate rejected launch: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
