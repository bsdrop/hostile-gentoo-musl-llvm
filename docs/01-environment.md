# 01 · Environment — the QEMU guest and how to drive it

This page explains where the install runs and how to reach it: launching, logging in, and capturing
output. It can be read on its own.

## Why a guest, not the host

The task described the environment as a disposable VM. It was not: `whoami` returned `alice`, `lsblk`
showed a 1.9 TB LUKS-encrypted btrfs root mounted at `/`, and the system was a CachyOS workstation in
daily use. Running a destructive install (partitioning, `mkfs`) against those disks would have
destroyed a real system.

The install was therefore run inside a fresh QEMU/KVM guest: a 60 GiB qcow2 disk, 8 vCPU, 16 GiB RAM,
UEFI (OVMF), and virtio devices. The guest disk is a file under `qemu-run/`; host disks are not passed
through. That vCPU count describes the historical first run; the current
launchers cap new guests at two vCPUs. The full current setup procedure is in
[09-reproduce.md](09-reproduce.md).

## Base VM launchers

- `scripts/launch-vm.sh` boots the live ISO by direct kernel boot (`-kernel` and `-initrd` extracted
  from the ISO) with `console=ttyS0`, so the live environment is reachable on a serial socket. It also
  shares only the install inputs read-only over 9p (`hostshare`): `config/`, `scripts/`, stage3, and the
  public SSH key. Mount it in the live guest at `/mnt/hostshare` before running the installer.
- `scripts/launch-disk.sh` boots the installed system from disk (OVMF → `/boot/EFI/BOOT/BOOTX64.EFI` →
  GRUB). No ISO, no `-kernel`. Both launchers attach `virtio-vga` as the sole display adapter so
  DRM/Wayland tests see the intended GPU and an optional GTK window shows that adapter. This is the
  normal post-install boot.

A `reboot` inside the disk-booted guest returns through GRUB (QEMU resets and boots the disk again),
so reboot persistence can be tested.

## Shared-host resource gate

All five repository VM launchers now call
[`run-limited-vm.py`](../scripts/run-limited-vm.py) immediately before QEMU.
It rejects a guest above two vCPUs, selects at most two host CPUs, and
executes QEMU with `nice` at least 10. It prefers CPUs 10 and 11 when both
are allowed by the caller's current affinity; otherwise it uses the first
two allowed CPUs. Set `GENTOO_HOST_CPUSET=10,11` to require
an explicit one- or two-CPU selection. Unavailable, duplicate and larger
sets fail before launch.

The gate reads `MemAvailable` and any finite cgroup-v2 memory limit. It
requires enough current headroom for the requested `GENTOO_MEMORY_MB` plus
the larger of 4 GiB or 10% of host RAM. `GENTOO_VM_RESERVE_MB` can select a
different explicit reserve, but cannot go below 1 GiB. Check admission
without starting QEMU:

```sh
python3 scripts/run-limited-vm.py --memory-mb 4096 --vcpus 2 --dry-run
```

On the loaded shared host, the launchers' 16 GiB guest default may be
rejected. Keep enough RAM for the intended build workload before lowering
`GENTOO_MEMORY_MB`. This check does not reserve memory against concurrent
processes or impose a host RSS limit after launch. It never signals existing
VMs. Manually issued QEMU commands outside these launchers still need
their own CPU affinity, priority and memory review.

## Runtime disk space

The ignored `qemu-run/` directory holds VM disks, OVMF variables and trial
evidence; its size can dwarf the tracked source. On a Btrfs host, inspect
both directory totals and shared extents before deciding what to archive:

```sh
du -h -d1 qemu-run
btrfs filesystem du -s qemu-run
df -h .
```

`du` counts reflinked image references more than once; `df` shows current
filesystem headroom. Keep a source image and its recovery copy until the
replacement has passed its boot and content gates. Before moving an old
image, confirm it is not open by QEMU or a loop device, then verify the
archive hash and image format before removing the local copy.

## Reaching the guest

- SSH: host `127.0.0.1:2224` → guest `:22` (user `root`, public-key authentication). Wrapper:
  `scripts/gssh 'cmd'`. First read the guest's Ed25519 host-key fingerprint from the separate
  serial console and run `scripts/pin-guest-hostkey.sh --fingerprint SHA256:...` with that value.
  The wrapper then checks only the pinned key in `qemu-run/guest_known_hosts`; a changed key after
  a reinstall needs deliberate review and removal of the old entry before repinning.
- Serial console: QEMU exposes `qemu-run/serial.sock`. Before sshd exists, `scripts/vmctl.py` logs to
  `qemu-run/serial.log` and sends commands through `qemu-run/vmctl.cmd`. After sshd is up, capture boot
  output with `socat -u UNIX-CONNECT:qemu-run/serial.sock CREATE:qemu-run/serial-disk.log`.
- QMP monitor: `qemu-run/qmp.sock`. Power off **inside the guest** with `scripts/gssh poweroff` (or
  `poweroff` on serial) and wait for QEMU to exit before taking a snapshot. QMP `quit` stops QEMU
  immediately and is only an emergency stop; it does not give the guest a clean filesystem shutdown.
  The QMP `system_powerdown` ACPI event needs an in-guest handler such as acpid.

## Following a build

During installation, watch `/mnt/gentoo/var/log/hostile-install.log` from the live guest. After a
successful disk boot, use `scripts/gssh 'tail -n 80 /var/log/hostile-install.log'`. Individual package
build logs are in `/var/log/portage/` on the installed filesystem. Historical checkpoint logs remain
under `artifacts/checkpoints/` in this repository.

## Snapshots

qcow2 internal snapshots, taken with the guest powered off:

```
qemu-img snapshot -c <tag> <disk>.qcow2
qemu-img snapshot -l <disk>.qcow2
```

## Host tools

`qemu-system-x86_64` 11, `qemu-img`, `bsdtar`, `socat`, OpenSSH. `/dev/kvm` is world-readable and
writable on this host, so KVM works without group changes.
