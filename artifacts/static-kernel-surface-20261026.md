# Static VM kernel and OpenRC surface, 2026-10-26 UTC

This experiment uses a reflink clone of the earlier plaintext Gentoo VM. QEMU
has two vCPUs, host affinity 4–5, and nice level 10; the kernel build uses
`GENTOO_KERNEL_JOBS=2`. The unrelated host libvirt guest remains running.

## Module loader removal

`prepare-luks-source.sh --update-id 20261026N --vm-no-modules` merged the
VM-only minimal fragment and then `virtio-no-modules.fragment`. The resolved
configuration has `# CONFIG_MODULES is not set`, zero `=m` entries, and an
empty `CONFIG_SYSTEM_TRUSTED_KEYS`. The installed release
`7.3.0-gentoo-u20261026N-strict` has no `.ko` files. Its installed config
matches the bzImage embedded config. The kernel booted from the clone with
strict SELinux Enforcing, taint 0, and the full `verify-guest.sh
--final-kernel` and `verify-vm-module-policy.sh --disabled` checks passing.
SELinux policy modules still load normally; they are distinct from kernel
modules.

## Userspace boot inventory

After the N boot, `prune-openrc-surface.sh --apply` removed `modules` from
`boot` and `kmod-static-nodes` from `sysinit`; earlier it removed `netmount`
from `default` and `binfmt` from `boot` after checking the actual fstab and
binfmt configuration. A further N reboot confirmed all four runlevel links
were absent. `auditd`, `dhcpcd`, `dbus`, `seatd`, and `sshd` remained active;
the full guest verifier still reported zero failures. The source guest's SSH
listener is reachable only through the QEMU launcher's explicit loopback
port forward. This says nothing about a physical host firewall.
On a later O boot, `rc-status -a` still listed the `modules` script as
started: OpenRC's `hwclock` and `procfs` services request it through `want`.
The runlevel link removal does not suppress dependency activation. With
`CONFIG_MODULES=n`, that service returns immediately when `/proc/modules`
is absent; the kernel still has no module loader, no `.ko` files, and no
loaded modules. This is an OpenRC state-reporting limit of the pruning step,
not proof that the service is inactive.

## Built-in hardware reduction

The clone-only O update requests `CONFIG_PCMCIA=n`, `CONFIG_CARDBUS=n`,
`CONFIG_YENTA=n`, `CONFIG_AGP=n`, and `CONFIG_X86_IOPL_IOPERM=n` in the common
modern x86 base. `make LLVM=1 olddefconfig` resolved all five to `n` while
retaining `CONFIG_LTO_CLANG_THIN=y` and `CONFIG_MODULES=n`. Comparing the new
build config against the N installed config showed 1,675 versus 1,660 `=y`
symbols. The removed dependent built-ins include AGP Intel/AMD helpers,
Yenta socket variants, PCMCIA CIS handling, and PCMCIA sound/ethernet
submenus. The O build completed as
`7.3.0-gentoo-u20261026O-strict`; `/usr/src/linux/.config`, its installed
`/boot/config-*`, and the bzImage's embedded config matched exactly. Its
installed module tree has zero `.ko` files. The O bzImage was 13,587,456
bytes, compared with N's 13,661,184 bytes. The clone booted O with strict
SELinux Enforcing and taint 0. `verify-guest.sh --final-kernel` reported zero
failed checks; `verify-vm-module-policy.sh --disabled` passed. The four
unneeded OpenRC runlevel entries stayed absent after reboot, while `auditd`,
`dhcpcd`, `dbus`, `seatd`, and `sshd` remained active. This is a selected
modern-hardware baseline, not a universal claim about retro or industrial
machines; physical profiles require an inventory.

## Installed package roots

On the O boot, read-only `emerge --depclean --pretend` found 27 removal
candidates among 502 installed packages. Four were intentional components
that had fallen out of `@world`: `swaybg`, `wmenu`, `selinux-xserver`, and
`gentoolkit`. `emerge --noreplace` recorded them without merging a package;
the next pretend run showed 29 world entries and 23 removal candidates. The
installer now anchors these four before its full-LTO world digest. The
remaining candidates include an older LLVM 21 toolchain, Python 3.13,
Rust binary compiler, and development tools. No depclean was run: deleting
development and recovery tools solely because they are absent from `@world`
would violate the intended all-in-one profile without testing the resulting
build and recovery workflows.
