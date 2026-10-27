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
through. The full current setup procedure is in [09-reproduce.md](09-reproduce.md).

## Two launchers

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
