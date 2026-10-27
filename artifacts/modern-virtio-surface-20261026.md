# Modern virtio and retired x86 interfaces, 2026-10-26 UTC

This trial used the disposable Gentoo source clone and a separate encrypted
A/B clone. Only one project VM ran at a time, with two vCPUs, QEMU pinned to
host CPUs 4–5 and nice level 10. The unrelated host libvirt VM stayed up.
The README AI disclaimer was left unchanged.

## Resolved kernel change

The prior O release, `7.3.0-gentoo-u20261026O-strict`, still compiled in
`X86_16BIT`, `MODIFY_LDT_SYSCALL`, `X86_VSYSCALL_EMULATION`, `DEVPORT`, and
`VIRTIO_PCI_LEGACY`. The P release,
`7.3.0-gentoo-u20261026P-strict`, enables `CONFIG_EXPERT=y` so the first
three options can resolve to `n`. Its installed config and bzImage embedded
config match. `MODIFY_LDT_SYSCALL`, `X86_VSYSCALL_EMULATION`, `DEVPORT`, and
`VIRTIO_PCI_LEGACY` resolve to `# ... is not set`; `X86_16BIT` is absent
because `MODIFY_LDT_SYSCALL=n` removes its dependency. `CONFIG_MODULES=n`,
strict SELinux, KCFI, ThinLTO, dm-crypt, and required virtio drivers remained
enabled. The clean P build has no `Module.symvers` or installed `.ko` files.

The P bzImage is **13,575,168 bytes**, versus O's **13,587,456 bytes**.
`=y` symbols went from **1,660 to 1,655**. This is a code and compatibility
surface reduction, not a measured performance gain. Normal 32-bit ELF
compatibility, ftrace and kprobes were retained. Very old 16-bit Wine or
DOSEMU code, programs requiring legacy vsyscall emulation, raw `/dev/port`,
and pre-1.0 virtio PCI devices need separately reviewed compatibility builds.

The original QEMU launcher exposed transitional PCI IDs `1af4:1000`
(network), `1af4:1005` (RNG), and `1af4:1001` (block). All four project
launchers now use `disable-legacy=on` and explicit virtio-blk devices.
The installed and Secure Boot launchers pin the block device to PCI slot
`00:07.0`, preserving the existing OVMF boot-device path. On the P boot,
`lspci` reported modern `1af4:1041` (network), `1af4:1044` (RNG), and
`1af4:1042` (block at `00:07.0`). Root mounted from `/dev/vda3`, the ESP
from `/dev/vda1`, `rng_current` was `virtio_rng.0`, DHCP supplied the
default route, and pinned SSH worked. The full guest verifier reported
**0 failures**; the static-module verifier passed; SELinux was Enforcing
and taint was `0`. The prior O kernel also booted the new device model and
passed its full guest verifier. The plain clone shut down cleanly and passed
`qemu-img check`.

## Own-key UKI/LUKS trial

The new migration launcher booted the live ISO with modern virtio disks;
read-only source remained `/dev/vda` and the writable encrypted clone
`/dev/vdb`. The live SSH host key was pinned from its serial fingerprint.
The host-held LUKS test key was copied only into live tmpfs, and the Secure
Boot signing key stayed on the host. `stage-versioned-kernel.sh` added P
beside the older releases. Dracut checked crypt and SELinux modules and
exported public UKI inputs to tmpfs. The host verified the export hashes
and bzImage config, signed P with its own db key, then independently verified
the final PE signature. The signed P UKI SHA-256 is
`ca685edd0965cc2b42bbb6ab1bfe30620f4c928082a584dd0bacf6a2c0e5ddaf`.
The A UKI stayed at
`0092f01e47eded3e802bf7ce6d0159f7397b6c4adf40652411f19390c8750693`.

The encrypted clone booted A on the new modern-only QEMU device model:
`BootCurrent=0007`, own-key Secure Boot, LUKS2 root, strict SELinux
Enforcing, and the full secure guest verifier at **0 failures**. P replaced
only inactive B after the previous B hash was checked. A one-shot
`BootNext=0008` booted P as `BootCurrent=0008` with A still first in
BootOrder. The full secure guest verifier and static-module verifier passed;
taint was `0`, SELinux Enforcing, and the runtime config showed all five
legacy options absent. A normal reboot consumed BootNext and booted A at
`BootCurrent=0007`; its full secure guest verifier again reported
**0 failures**. The encrypted clone shut down cleanly and passed
`qemu-img check`. No project VM remained running.

Dracut warned about missing `modules.dep` and `modules.order` for the
module-free P kernel; the real UKI/LUKS boot succeeded. The warning is a
packaging polish item. This trial did not boot physical Intel, AMD or NVIDIA
hardware, measure performance or power, or establish that old virtual
machines can use this modern-only profile.

## Userspace exposure check

The plain O source VM had only SSH listening on TCP 22 and a DHCP client on
UDP 68. QEMU forwarded SSH only from host loopback. The `modules` OpenRC
service still appeared as started after its runlevel link was removed,
because `hwclock` and `procfs` request it as an optional dependency.
`/proc/modules` was absent under `CONFIG_MODULES=n`, so the service had no
module-loading work. This runlevel distinction is recorded in the earlier
static-kernel artifact. A physical host needs its own ingress firewall and
service inventory.
