# AMD physical-profile build trial, 2026-10-26 UTC

## Scope and isolation

This is a disposable **QEMU** build of a candidate for the inventoried AMD
host. The VM disk is a qcow2 overlay backed by the powered-off
`qemu-run/no-modules-source-20261026/gentoo-musl-llvm.qcow2`; the backing disk
is not being written. QEMU has two vCPUs, host affinity CPUs 4–5, and nice
level 10. The unrelated host libvirt VM remains running. No physical host
kernel or disk has been modified.
During PAMD2, all 12 QEMU threads reported host affinity `4-5`; the guest
build uses `make LLVM=1 -j2`.

## Initial module-capable candidate

The overlay booted the existing strict/enforcing Gentoo guest. The Gentoo
7.3 source tree was merged from `kernel-base`, `kernel-hardened`,
`kernel-crypt`, `kernel-enforcing`, `storage-uefi`, `graphics-amd`, and
`network-realtek-r8169` into a distinct
`7.3.0-gentoo-u20261026PAMD1-strict` release. The resolved `.config` SHA-256
was `a22cab2326f27c0972134fe704ba2f5329e17e5c23c5e4c5665d55064f3e29bb`.
It has signed-module enforcement, KCFI/ThinLTO, built-in NVMe and xHCI,
and modular AMDGPU/R8169. `make LLVM=1 -j2` completed successfully in the
overlay. Its config, bzImage, and public module-signing certificate were
preserved under `/run/physical-build/pamd1/`; the bzImage SHA-256 is
`46c3d8e01be3f16ce32e8df5e4f2ac78200301550603b3fffa742523a0ebcc49`.
Before a reboot could erase `/run`, the config, bzImage, public certificate,
and build log were exported to the ignored private host runtime directory
`qemu-run/physical-candidate-20261026/`; their hashes were checked against
the guest copies. No private signing key was exported.
PAMD1 was not installed or booted because its resolved config still included
the debug paths subsequently removed.

## Reduction discovered during build

The initial candidate, like the earlier module-free S VM kernel, retained
built-in `kexec`, `kprobes`, `ftrace` and `debugfs` from defconfig. The common
hardened fragment now requests all four off (and disables crash dump).
Separately, the optional AMD/R8169 reduction removes inventoried-host-unused
wireless, NFS/9p, tunnels, legacy xtables and Intel package thermal support.
It retains nftables NAT/masquerade for future VM networking. These changes
were tested as a **separate Kconfig preview** while the initial build kept
its original config. The preview SHA-256 was
`9a2096f7f03dd6eb5ccfada12865b8af445e950d5b936e42b8e92943a3a77ef6`.
It resolved `kexec`, `kprobes`, `ftrace` and `debugfs` to `n`, reduced
`=y` from 1,687 to 1,560 and `=m` from 30 to 12, and kept `NFT_NAT` and
`NFT_MASQ=y`. Its 12 modules were exactly R8169, AMDGPU and ten GPU helper
symbols recorded in `physical-amd-r8169-modules.allow`.

The physical-config checker now requires the exact reviewed module allowlist,
module signature enforcement, empty extra firmware, boot-critical storage and
input built in, and the debug surface disabled. With `--require-nft-nat`,
the preview passed. A subsequent unique release must still compile and boot
before any claim about the reduced candidate's runtime behavior.

A further bare-metal-only Kconfig preview merged
`physical-no-guest-virtio.fragment` last. It removed another 30 built-ins
(`=y` 1,560→1,530), kept the same 12 modules, and passed the config gate
with `--physical-only`. Its SHA-256 was
`9f13e46a953b699fed22c7c03126323a7c82d797d31973fb84989ca1f152f47f`.
This last preview cannot boot the virtio VM and has not been compiled or
tested on bare metal.

The actual host also runs a libvirt VM using `kvm_amd`, `vhost_net`, `tun`
and `bridge`. Those were absent in the first host-only preview, which would
have failed the intended all-in-one host role. Adding
`host-kvm-libvirt-amd.fragment` produced a further resolved preview with
1,580 built-ins and the same 12 modules. KVM AMD, TAP, bridge, vhost-net,
nftables bridge-family and bridge conntrack resolved to `y`; KVM Xen guest
compatibility was off. The SHA-256 was
`76ee8c13f89a45fbcf45094b0875b6c0c3cb586c1f984c1dd96aa18210ff8e4d`.
The config gate passed with `--physical-only --host-kvm amd
--require-nft-nat` and the exact module allowlist. This remains an unbuilt,
unbooted Kconfig preview, not evidence that libvirt works on Gentoo.
The VM firewall's `flush ruleset` would erase libvirt's own network rules if
reused on the physical host. The host needs a separately scoped firewall
policy and userspace/libvirt SELinux test before deployment.

For the next **VM-bootable** candidate, the preview combines the reduced
AMD/R8169 profile and AMD KVM host role while retaining virtio guest devices
needed by this test fixture. It has 1,608 built-ins, the same 12 modules,
SHA-256 `cbd357d4fc3ab228b5359d276edb4e4c9521f6f1ffb583830875884a7a5c6e0d`,
and passes the config gate with `--host-kvm amd --require-nft-nat` and the
allowlist. It has not yet been compiled or booted.

After PAMD1 completed, a **real `make LLVM=1 olddefconfig` and `prepare`**
produced the revised VM-bootable PAMD2 release
`7.3.0-gentoo-u20261026PAMD2-strict`. Its resolved config SHA-256 is
`1085ea17d94784c460a2fff5f623c7cf5758ee62e846f048da191e2a0acedf67`:
1,612 built-ins and exactly the 12 reviewed modules. It resolves kexec,
kprobes, ftrace, debugfs, the eBPF syscall/JIT, USB monitoring, detailed
symbol tables and selected debug bookkeeping to `n`, while retaining KCFI,
ThinLTO, forced module signatures, NVMe/xHCI, AMDGPU, R8169, nftables NAT,
AMD KVM host support and the virtio devices required by this VM. The
then-current physical-config gate passed with the exact allowlist. The earlier
`trim*` previews used direct Kconfig resolution and predate these further
debug cuts; their counts and hashes remain trial records, not the build
input. The exact resolved config is tracked as
[`kernel-configs/physical-amd-pamd2.config`](kernel-configs/physical-amd-pamd2.config),
so it remains reviewable after the disposable VM is removed. The PAMD2
`make LLVM=1 -j2` build completed successfully. The bzImage SHA-256 is
`785e47087aa9d194b9d8352d01022fa5edf2cbb82c95a1bb2414847d86c6aaf8`.
`verify-bzimage-config.py` confirmed the image's release header and its
embedded IKCONFIG match the exported PAMD2 release and tracked config byte
for byte. The build log and bzImage were exported to the ignored private
host runtime directory before reboot. The revised LSM gate described below
still rejects PAMD2; a successful compile does not override that result.
The PAMD1 autogenerated signing key was removed before PAMD2; the new public
certificate has SHA-256
`462305863c735dcd2e7e386c83164f1d9440737ee2dcde31883a8137bac44ce6`,
different from PAMD1's. PAMD2 was installed into distinct `/boot/vmlinuz-*`
and `/lib/modules/*` release slots. The installed bzImage and config match
the exported build byte for byte. Although 12 Kconfig symbols resolve to
`m`, the kernel installs **13** `.ko` files: AMDGPU also emits `amdxcp.ko`.
The exact paths are tracked in
[`physical-amd-r8169-modules.paths`](../config/hardware/physical-amd-r8169-modules.paths).
The module verifier checked every installed PKCS#7 signature against the
matching saved public certificate and required the exact 13 paths; all
passed. A deliberately incomplete allowlist was rejected because it omitted
`amdxcp.ko`. The build's private module signer was then removed from the
source tree; its public certificate was retained with the installed release
and exported to the ignored private host runtime directory. Removing a file
from a qcow2 overlay does not prove physical erasure of old key blocks.
The tracked PAMD2 config also showed 70 non-Realtek `NET_VENDOR_*` menus
enabled by defconfig. The separate
[`physical-amd-r8169-vendors.fragment`](../config/hardware/physical-amd-r8169-vendors.fragment)
requests those off for a later inventoried-host trial; it was not merged into
PAMD2. Its resolved Kconfig is part of PAMD3, described below.

## PAMD2 boot and LSM mismatch

The PAMD2 resolved config requests `landlock` and `yama` in `CONFIG_LSM`,
but has `CONFIG_SECURITY_LANDLOCK=n` and `CONFIG_SECURITY_YAMA=n`; its eBPF
LSM is also absent because the eBPF syscall is compiled out. The currently
running R kernel confirms the risk of relying on the command line alone:
`/sys/kernel/security/lsm` reports only `lockdown,capability,selinux`, and
`kernel.yama.ptrace_scope` has no procfs node. The PAMD2 compile and VM boot
are useful as a baseline, but this mismatch disqualifies it as the final
paranoid profile. The common fragments and boot command lines now request
Landlock and Yama explicitly and remove unimplemented `integrity`/`bpf`
names from the LSM list. The revised config gate demands those symbols;
PAMD2 must be followed by a distinct rebuild and boot before claiming the
new LSM target is active. Landlock being present alone does not sandbox
every application: software must opt into its additional restrictions.
PAMD2 booted in QEMU under SELinux Enforcing with kernel audit enabled,
`auditd` and `seatd` running. The updated guest verifier passed every
hardware-candidate check except three: Landlock active, Yama active, and
Yama ptrace mode 2. Its LSM stack reported only
`lockdown,capability,selinux`, confirming that boot-time `lsm=` text cannot
activate code omitted from the kernel.
The VM firewall verifier also passed: its OpenRC service was active,
`nftables` had input and forward drop policies, and the QEMU gateway's SSH
accept rule had a nonzero packet counter.
An audit of every active key in the staged sysctl file found two absent
procfs nodes on R: Yama's `kernel.yama.ptrace_scope` and
`vm.unprivileged_userfaultfd`. Yama needs the new built-in LSM; userfaultfd
is already compiled out, so its redundant sysctl assignment was removed
and `CONFIG_USERFAULTFD=n` made explicit in the hardened fragment. The
verifier will require the Yama value after the new kernel actually boots.

## Overlay boot service and label regression found during build

The existing `7.3.0-gentoo-u20261026R-strict` kernel booted this overlay with
SELinux Enforcing, but the hardware-candidate guest verifier found `auditd`
and `seatd` absent. Both symlinks remain in OpenRC's `default` runlevel;
neither has a started/failed state or process in this boot. The audit kernel
facility is compiled in, but `auditctl -s` reported `enabled 0`, `pid 0`.
The reason OpenRC omitted them is not yet established. An SSH `sysadm_t`
session cannot directly execute their init scripts, so a failed direct
`rc-service` attempt is not evidence about boot-time `init_t` execution.
The overlay set `rc_logger="YES"` for the PAMD2 reboot.
Further inspection found that `/var/cache/rc/deptree` and the live
`/run/openrc/deptree` were identical (SHA-256
`1e1c2f26fc75ab04f345ce5f3f161174705c03abc572c76a084f39650369c958`).
They listed `dbus`, `dhcpcd`, `local`, and `sshd`, but had no service entry
for `auditd` or `seatd`, even though the runlevel symlinks existed. The
incomplete tree was preserved under `/run/physical-build/`; only the
persistent `/var/cache/rc/{deptree,depconfig}` files were invalidated so
OpenRC could regenerate them on the next boot. The live tree and build remained
untouched. A confined SSH session's direct execution denial for those two
special init-script labels is one possible cause of the incomplete cache,
but the creating process has not been established. The verifier now demands
both services appear in the live dependency tree and actually run.
On the PAMD2 reboot, both services were in the regenerated dependency tree,
both processes ran, and `auditctl -s` showed `enabled 1`, a live auditd PID,
and `lost 0`. `/var/log/rc.log` recorded their starts. This supports cache
invalidation as the immediate fix; the cause of the old cache remains
unproven.

Separately, three installed device-mapper udev rules had retained
`portage_tmp_t`, and boot AVCs showed udev could not read them. Their expected
type was `udev_rules_t`; targeted `restorecon` repaired those three files
in the overlay. The guest verifier now checks that installed udev rules have
no `portage_tmp_t` files. This is a specific check on update hygiene, not a
claim that all persistent files have been relabeled.
A subsequent read-only scan found no remaining regular files labeled
`portage_tmp_t` under `/usr/lib`, `/usr/bin`, `/usr/sbin`, `/usr/share`,
`/etc`, `/var/lib/selinux`, or `/var/cache/rc`; build trees and other paths
were outside that scan.

The new guest verifier was run again before the next boot and failed exactly
five checks: both daemons absent, both missing from the live OpenRC dependency
tree, and the kernel audit stream disabled. This is the expected pre-reboot
failure state, not a passing security result. The revised sysctl file was
also staged in this overlay and `sysctl --system` exited zero without missing
key diagnostics. It removes writes to the kexec and eBPF procfs switches
that the new kernel compiles out. The currently running R kernel still has
`kernel.kexec_load_disabled=1` from its earlier boot; a rollback boot of R
after the new sysctl file would need that setting checked explicitly.

## PAMD3: corrected LSM and NIC vendor config

The distinct `7.3.0-gentoo-u20261026PAMD3-strict` source config merges the
updated base and hardened fragments, the current-host Realtek-only Ethernet
vendor fragment, and the enforcing fragment. The last fragment also sets
`LOCALVERSION`, so the unique release suffix was applied **after** the merge
and re-resolved with `make LLVM=1 olddefconfig` and `prepare`. The resolved
config SHA-256 is
`ddd95b9853634cc5f61e3d8b3c427cbc910b58851455943237e1d008e16d836a`;
the exact file is
[`kernel-configs/physical-amd-pamd3.config`](kernel-configs/physical-amd-pamd3.config).
It resolves both Landlock and Yama to built-in, requests precisely
`landlock,lockdown,yama,selinux` as the LSM order, removes SELinux boot
disable and permissive toggles, retains the same 12 reviewed modular
symbols, and has only `NET_VENDOR_REALTEK=y` among Ethernet vendor menus.
The physical-config gate passed with NVMe/USB, AMDGPU/R8169, AMD KVM host,
nftables NAT, and the exact module-symbol allowlist. These are resolved
configuration results; compile, image, module, and boot outcomes are recorded
separately when available.
During the PAMD3 build, the log showed `drivers/net/ethernet/realtek/8139too.o`
being compiled despite the inventoried NIC using R8169. The resolved config
also still had `CONFIG_INTEL_IOMMU=y` on this AMD host. The vendor fragment
now requests `CONFIG_8139TOO=n`; a separate AMD-only fragment requests
`CONFIG_INTEL_IOMMU=n` while retaining AMD IOMMU. The extended checker
supports `--require-disabled` for both, and correctly rejects PAMD3 on
those two points. These fragment changes were made **after** PAMD3's config
was resolved and do not retroactively change its kernel image. PAMD3 is a
useful LSM boot trial; a later distinct release is needed to validate the
additional hardware cut.

PAMD3's `make LLVM=1 -j2` completed successfully. The bzImage SHA-256 is
`758cc8d6db1d88ec6d13905fc5986394c51d154a1c3e7cf43c0dab1994b6768e`;
`verify-bzimage-config.py` confirmed its release header and embedded IKCONFIG
match the tracked config byte for byte. The public build certificate SHA-256
is `fe30179c8a7e4af1ad2d985308f4d4acf97947c64e1bca32e3013968d62586b0`,
distinct from PAMD2's. Image, log, release and public certificate were saved
under the ignored private host runtime path before reboot; the private signer
was never exported. Installed `/boot/vmlinuz-*` and `/boot/config-*` match
the source, and all 13 installed `.ko` paths and PKCS#7 signatures passed the
exact allowlist verifier. The source-tree private signer was removed after
installation.

PAMD3 booted in the same 2-vCPU QEMU overlay. `uname -r` matched the new
release; SELinux was Enforcing; `/sys/kernel/security/lsm` reported
`lockdown,capability,landlock,yama,selinux`; and
`kernel.yama.ptrace_scope=2`. `auditctl -s` reported enabled audit with a
live daemon PID, and `/proc/sys/kernel/tainted` was 0. The updated
`verify-guest.sh --hardware-candidate` passed **all checks**. The VM
firewall verifier passed, and the installed 13 module signatures still
verified after boot. The
[`tests/landlock-smoke.c`](../tests/landlock-smoke.c) program compiled in the
guest and demonstrated an opt-in Landlock file-read denial (`EACCES`) after
a successful baseline read. Matching physical AMD GPU/audio/NIC hardware is
not attached to this VM, so their real-device behavior remains untested.

Before modifying the PAMD3 build tree for the next trial, its 2.8 GiB source
tree was copied to a distinct `/usr/src/linux-$release` directory without a
private signing key. Its `.config` and `Module.symvers` matched the source,
and `/lib/modules/$release/{build,source}` now point to that versioned tree.
This preserves PAMD3's external-module build inputs while later experiments
change the active `/usr/src/linux` symlink target. PAMD2 was built in the
shared tree before this precaution, so its module build symlink does not
provide a preserved PAMD2 build environment; its installed signed in-tree
modules and boot image remain available for boot fallback.

## PAMD4: inventoried AMD/R8169 driver reduction

Starting from PAMD3's resolved config, the revised NIC vendor fragment
disabled `CONFIG_8139TOO` and the new AMD-only fragment disabled
`CONFIG_INTEL_IOMMU`. After assigning a fresh
`7.3.0-gentoo-u20261026PAMD4-strict` release and resolving with the actual
Gentoo Kconfig, the final config SHA-256 is
`d63de391812e9986c149d7d5477773bb93011b4b95fd50bb78997d5dc27de8cb`.
The exact file is
[`kernel-configs/physical-amd-pamd4.config`](kernel-configs/physical-amd-pamd4.config).
It keeps AMD IOMMU, NVMe/xHCI, R8169, AMDGPU, host KVM, nftables NAT,
strict SELinux, Landlock/Yama, and the same 12 modular Kconfig symbols. Only
Realtek remains enabled among Ethernet vendor menus. The physical config
gate passes with explicit `--require-disabled CONFIG_8139TOO` and
`--require-disabled CONFIG_INTEL_IOMMU` checks.

PAMD4's `make LLVM=1 -j2` build succeeded. The bzImage SHA-256 is
`669b1bb469cced8f208d15695ea245dd1adc3c821ff6b551ae9d1b3de7e55fb3`;
the public module-signing certificate SHA-256 is
`035ca16873d52b4059173e2e65def7e9d3ba7503df3a4e01b799e79ee198492d`.
The image's boot header and embedded IKCONFIG matched the tracked PAMD4
release and config byte for byte. Its image, public certificate, release and
build log were exported to the ignored host runtime directory before boot;
the private signer was not exported. `modules_install` produced the same 13
reviewed paths, and every installed signature verified against the new public
certificate. The installed kernel and config matched the source byte for
byte. The source-tree private signer was removed before boot.

PAMD4 booted in the 2-vCPU QEMU overlay. `verify-guest.sh
--hardware-candidate` passed with **zero failures**: strict SELinux Enforcing,
active Landlock and Yama, Yama mode 2, auditd/seatd and reviewed services,
private homes, final udev labels and forced module signatures. The VM
firewall verifier passed, the 13 installed modules re-verified after boot,
and the Landlock smoke test again denied a file read after opting in.
`auditctl -s` showed enabled audit and `lost 0`; kernel taint was 0.
The running `/proc/config.gz` SHA-256 matched the tracked PAMD4 config.
It reports `CONFIG_8139TOO=n` and `CONFIG_INTEL_IOMMU=n`, while AMD IOMMU
remains built in and R8169 remains modular. `modprobe -n -v 8139too` found
no module in the running release.
This is evidence for the VM-bootable current-host profile only. The actual
AMD GPU, Realtek PCI NIC, firmware, and physical LUKS unlock keyboard were
not attached to the VM.

The PAMD4 source tree was then copied to its own 2.8 GiB
`/usr/src/linux-$release` directory, with no private signer. Its config and
`Module.symvers` matched the finished build, and the installed release's
`build` and `source` links now point there. The running PAMD4 module ABI
inputs remain stable while the generic `/usr/src/linux` tree is reused.

A separate **bare-metal-only Kconfig preview** started from PAMD4 and merged
`physical-no-guest-virtio.fragment` last with a unique
`-u20261026PAMD4H-strict` suffix. Its resolved config SHA-256 is
`e0bc47ddb4b913f0df2f8e43c28c8ffe250b3a55679c9bb6b68398c1ad77ea93`;
see [`kernel-configs/physical-amd-pamd4-hostonly.config`](kernel-configs/physical-amd-pamd4-hostonly.config).
It passes the physical gate with `--physical-only`, AMD KVM host, nftables
NAT, Realtek-only vendor menus, and both unused-driver cuts. Kbuild rejected
an out-of-tree `O=` configuration pass because the shared source tree contains
in-tree build outputs; the preview was therefore resolved in the source tree
and its original PAMD4 config and generated release were restored afterward.
The restored config hash matched the installed PAMD4 config. This host-only
preview was **not compiled or booted**; it cannot boot the virtio-disk VM.
The later [integrated UKI/LUKS VM trial](modular-uki-luks-20261026.md)
staged this PAMD4 release and its 13 verified signed modules beside the old
release in an encrypted clone. Its own-key signed B UKI booted under LUKS2,
passed the secure and hardware-candidate guest gates, remained bootable
after promotion, and returned to the old A kernel after rollback. This is
integrated VM evidence, not physical deployment evidence.

## Runtime overlay archive · 2026-10-28

The stopped `qemu-run/physical-candidate-20261026/gentoo-physical-candidate.qcow2`
depended on the separate `no-modules-source-20261026` backing image.
The host inspected all 37 local QCOW2 headers and found no image backed
by this old candidate. A first private archival wrapper exited before
conversion because of a malformed argument; the source was unchanged.
The corrected, CPU-limited retry converted the candidate's **current
logical 60 GiB disk** to a standalone QCOW2 on external encrypted Btrfs.
Both source and destination passed `qemu-img check`, and `qemu-img compare`
reported identical logical contents. The old overlay SHA-256 was
`cb194d192b7aee095316434716c9fb3bbe3ab7725d4664667ce1ad3c97eeb7cf`;
the 31,214,665,728-byte standalone archive SHA-256 is
`b89db39a6ef4329f3bb21826528059cf59b4d7c06ab832b308fc2aff8a9b55b9`.
The archive is mode 0400 with no backing filename. Its current guest
disk bytes are recoverable without the local base; **the base image's
internal historical snapshots are not part of this flattened copy**.
Only after these checks was the local overlay removed. The base image
remains for other trials. `/home` free space rose from 85 to 98 GiB.
