# 14 · Kernel candidate experiments

Zen is the desktop responsiveness candidate. Xen is a hypervisor
and is not part of this comparison. `linux-hardened` is a separate hardening
patch set. A different source tree is an experiment, not an automatic security
or performance upgrade.

## Source snapshot (2026-10-26)

| Candidate | Source available for this experiment | VM result |
| --- | --- | --- |
| Gentoo sources | [Gentoo 7.3.0 package](https://packages.gentoo.org/packages/sys-kernel/gentoo-sources) | strict SELinux, KCFI, ThinLTO, module-free profile booted and verified |
| Zen | The synced VM Portage tree contains [`zen-sources-7.2.7`](https://github.com/zen-kernel/zen-kernel/releases/tag/v7.2.7-zen1); [upstream `v7.2.11-zen1`](https://github.com/zen-kernel/zen-kernel/releases/tag/v7.2.11-zen1) is newer | disposable clone booted `7.2.7-zen1-u20261026Z-strict`; guest and static-module verifiers passed, SELinux Enforcing, taint 0 |
| linux-hardened | [upstream `v7.2.10-hardened1` patch](https://github.com/anthraxx/linux-hardened/releases/tag/v7.2.10-hardened1); upstream calls the series a minimal supplement to KSPP | signed vanilla source and patch verified; plain and own-key Secure Boot/LUKS clones booted `7.2.10-hardened1-u20261026H-strict`, full guest and static-module verifiers passed, SELinux Enforcing, taint 0, A/B rollback passed |

Versions matter: a 7.2 patch cannot be assumed to apply to the 7.3 Gentoo
tree. Compare a candidate against an unpatched source build of the **same base
version** (a matching Gentoo source when available), then compare the winner
against the current 7.3 image. The local Zen ebuild sets
`K_SECURITY_UNSUPPORTED="1"` and warns that the Gentoo Kernel Project does
not support this source package. The actual merge also warned that
`zen-sources` is unsupported by Gentoo Security. Its separate update path is
part of the security decision. The VM tree's ebuild SHA-256 is
`82e169c6c72783316ecf47d5142ccb2cd363fb7a69e49f6cb46cf02725fd242a`.
The local Zen source's `CONFIG_ZEN_INTERACTIVE=y` description explicitly
trades throughput and power usage for responsiveness. It changes the default
split-lock mitigation sysctl from 1 to 0 in `arch/x86/kernel/cpu/bus_lock.c`.
The Zen candidate boot confirmed `/proc/sys/kernel/split_lock_mitigate=0`.
Any promotion requires an explicit `1` override and validation of the resulting
workload, along with a comparable version and update path. The candidate-only
[`zen-sysctl.conf`](../config/experiments/zen-sysctl.conf) records that override;
apply it only when the runtime sysctl exists and verify the readback. Passing the common
Kconfig checks alone does not establish an overall security gain.

For the hardened candidate, the downloaded upstream 7.2.10 patch has SHA-256
`2dff8808c673a57a7692ea997ca85aeda492c6f4ef0084fab48ad35274a96ae7`.
Its detached signature verified with the release author's public key
`E240 B57E 2C46 30BA 768E 2F26 FC1B 547C 8D81 72C8`. The fingerprint
matches the release page's key ID; the key was obtained through a public key
directory, so this establishes consistency with that published identity,
not independent trust in the person's identity. The patch modifies memory,
namespace, USB, filesystem, networking and sysctl paths; review each actual
change and its interaction with this project's SELinux/KCFI configuration
before treating it as an improvement.
The matching vanilla Linux 7.2.10 source archive has SHA-256
`2feaa70453e91f541be6a5c9078d8168e081af45a3d9718054850538cff2ebf3`.
Its detached tar signature verified against kernel.org's Greg Kroah-Hartman
stable release key fingerprint `647F 2865 4894 E3BD 4571 99BE 38DB BDC8
6092 693E` in an isolated keyring. The key directory import itself does not
provide a personal trust certification.
The clone's matched-config build and one-shot GRUB boot passed. The resolved
config enabled `SLAB_CANARY`, `PAGE_SANITIZE_VERIFY`,
`SLAB_SANITIZE_VERIFY`, `SECURITY_PERF_EVENTS_RESTRICT`, and
`SECURITY_TIOCSTI_RESTRICT` along with this project's SELinux, KCFI and
ThinLTO gates. The runtime split-lock mitigation stayed at `1`. The full
guest verifier and module-free verifier passed. A separate own-key signed UKI
on an encrypted clone also booted H and returned to the pinned A slot on a
normal reboot. The patch adds behavioral
changes beyond Kconfig; this VM pass is not a patch audit or proof of safety
on every hardware class. See
[`artifacts/kernel-candidates-20261026.md`](../artifacts/kernel-candidates-20261026.md).

Keep the base image and signed A slot bootable. Use a fresh disk clone and a
distinct kernel release for each candidate. No candidate may overwrite a
running kernel, its `/lib/modules` directory, the root filesystem, or the A
UKI. Keep each build at `-j2` and the QEMU process on the two allocated host
cores; this machine also serves other workloads.

## Acceptance gate

1. Pin the exact ebuild or upstream release, source archive and patch hashes.
   Review the source delta, build provenance, and support/update cadence.
2. Merge the same security and hardware fragments with `make LLVM=1
   olddefconfig`. Diff the **resolved** configs. Require strict SELinux with no
   boot disable or permissive toggle, KCFI, ThinLTO, lockdown, IOMMU and
   memory hardening, required crypto and console drivers, and the same module
   policy. An upstream default config is not comparable to this image.
3. Boot a disposable plain clone, then an own-key signed UKI/LUKS clone. Run
   the full guest verifiers, test desktop input, graphics, audio and network,
   and execute A/B one-shot fallback across distinct releases.
4. Measure boot duration, idle memory, desktop frame latency and input latency
   under simultaneous compile, I/O and network load. Record at least several
   runs, thermal state and CPU affinity. Compare regressions and tail latency,
   not only a single throughput score. Keep the security checks and workload
   identical across kernels.
5. Test on each target physical hardware class separately. VM success does not
   establish Intel, AMD or NVIDIA driver support. Out-of-tree NVIDIA modules
   require a module-capable signed profile; the module-free VM profile cannot
   load them.

The current result justifies retaining Gentoo sources as the tested default.
Zen and linux-hardened remain candidates until they pass the remaining
source review, matched-version performance, and physical hardware gates. The
userspace surface is reviewed separately: active OpenRC services, listeners,
Portage USE flags and installed packages do not disappear merely because the
kernel is smaller.
