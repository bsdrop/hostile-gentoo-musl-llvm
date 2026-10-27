# Kernel candidate trial — 2026-10-26

These are disposable QEMU clones. The host's unrelated libvirt guest was left
running. Project QEMU used two vCPUs, `taskset -c 4,5`, and `nice -n 10`;
kernel builds used `-j2`. A VM result does not establish physical hardware
compatibility or a performance win.

## Zen 7.2.7

- Source: `sys-kernel/zen-sources-7.2.7` in the synced guest Portage tree.
  Local ebuild SHA-256:
  `82e169c6c72783316ecf47d5142ccb2cd363fb7a69e49f6cb46cf02725fd242a`.
  The ebuild sets `K_SECURITY_UNSUPPORTED=1`; Portage warned that Gentoo
  Security does not support it.
- Built `7.2.7-zen1-u20261026Z-strict` from the project's same security,
  crypto, SELinux, and module-free VM fragments. The installed and embedded
  kernel configs matched. `CONFIG_MODULES=n`, no `=m` config entries, no
  installed `.ko` files, `CONFIG_CFI=y`, `CONFIG_LTO_CLANG_THIN=y`,
  `CONFIG_SECURITY_SELINUX=y`, and the five legacy options from
  `config/kernel-base.fragment` all resolved to `n`.
- Booted under QEMU with strict SELinux Enforcing, taint `0`. Full
  `verify-guest.sh --final-kernel` reported **0 failed checks**.
  `verify-vm-module-policy.sh --disabled` passed.
- The live `/proc/sys/kernel/split_lock_mitigate` was `0`, as expected from
  the Zen source's interactive default. It requires an explicit security
  override before promotion. Responsiveness, throughput, power, and latency
  were not measured.
- The VM was shut down cleanly; `qemu-img check` found no errors. This trial
  did not build or boot a Zen UKI on the LUKS clone.

## linux-hardened 7.2.10

- Matching vanilla Linux archive SHA-256:
  `2feaa70453e91f541be6a5c9078d8168e081af45a3d9718054850538cff2ebf3`.
  The detached tar signature passed GPG verification with Greg
  Kroah-Hartman's stable release key fingerprint
  `647F 2865 4894 E3BD 4571 99BE 38DB BDC8 6092 693E`.
- `v7.2.10-hardened1` patch SHA-256:
  `2dff8808c673a57a7692ea997ca85aeda492c6f4ef0084fab48ad35274a96ae7`.
  Its detached signature passed verification with fingerprint
  `E240 B57E 2C46 30BA 768E 2F26 FC1B 547C 8D81 72C8`.
- Both keys were imported into an isolated local keyring. Signature checks
  establish consistency with the pinned published fingerprints; the key
  directory import is not an independent identity certification.
- The patch passed a dry run and applied without rejected hunks to the exact
  signed 7.2.10 source archive on a fresh VM clone. The resulting release is
  `7.2.10-hardened1-u20261026H-strict`. The resolved config has
  `CONFIG_MODULES=n`, `CONFIG_CFI=y`, `CONFIG_LTO_CLANG_THIN=y`,
  `CONFIG_SLAB_CANARY=y`, `CONFIG_PAGE_SANITIZE_VERIFY=y`,
  `CONFIG_SLAB_SANITIZE_VERIFY=y`, and `CONFIG_SECURITY_SELINUX=y`.
- The installed config matched the build `.config` and the config embedded in
  the bzImage. A one-shot GRUB boot selected H; strict SELinux was Enforcing,
  taint was `0`, split-lock mitigation was `1`, and the full guest verifier
  reported **0 failures**. The static module verifier confirmed no module
  support, installed `.ko`, or loaded modules. A normal reboot returned to the
  older Gentoo kernel and its full verifier again reported **0 failures**.
- The plaintext trial disk shut down cleanly and passed `qemu-img check`.

## Own-key UKI/LUKS trial for linux-hardened

The encrypted disk and OVMF variable store were reflinked into a separate
clone. A live ISO saw the plaintext H source read-only and the encrypted
clone writable. Its SSH host key was pinned from the serial fingerprint, and
the LUKS test key was present only in live tmpfs. The signing key stayed on
the host. `stage-versioned-kernel.sh` copied the release and complete source
tree to the encrypted clone; `build-secure-initrd.sh` exported only public
kernel, config, initramfs, command line, release, and manifest data. The host
checked those hashes and the bzImage's embedded config before signing.

This exercise found two checks that incorrectly required `Module.symvers` in
a clean `CONFIG_MODULES=n` build. The earlier static trial had inherited a
stale `Module.symvers` from an older module-capable build tree, masking the
mistake. `stage-versioned-kernel.sh` now requires it only for a module-capable
kernel, drops stale copies for a static kernel, and checks the copied built-in
module metadata. Future static builds also remove a prior `Module.symvers`
before compiling. The secure guest
verifier now compares the live and build configs first, then requires
`Module.symvers` only when modules are enabled. The revised staging check
passed on H. The first secure guest run had exactly that verifier failure;
after the correction, the full run passed without changing the kernel or UKI.

The signed H UKI SHA-256 was
`eb61d6a8c9275f426b558627d8a46811d3acd06a77ff7fa4ffc74eccb6a6a33a`;
the host independently verified its final PE signature against its own db
certificate. A stayed at
`0092f01e47eded3e802bf7ce6d0159f7397b6c4adf40652411f19390c8750693`.
The encrypted clone first booted A with `BootCurrent=0007`, LUKS2 root, strict
SELinux Enforcing and the full secure verifier at **0 failures**. The host
published H only to B. One-shot `BootNext=0008` booted H with
`BootCurrent=0008`, BootOrder still starting with A, Enforcing, taint `0`,
split-lock mitigation `1`, full secure verifier **0 failures**, and static
module verifier passing. A normal reboot consumed BootNext, booted A at
`BootCurrent=0007`, and the full secure verifier again reported **0 failures**.
The clone shut down cleanly and `qemu-img check` found no errors.

Dracut warned that `modules.dep` and `modules.order` were absent for the
static kernel while generating the initramfs. This did not prevent the real
UKI/LUKS boot; the warning remains a packaging polish item. No physical
Intel, AMD, or NVIDIA host was booted, and no comparative latency, power,
throughput, or patch-level security measurement was made.
