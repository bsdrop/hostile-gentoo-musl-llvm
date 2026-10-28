# Hostile Gentoo — musl · LLVM/Clang · OpenRC · SELinux · Wayland · PipeWire · LTO

A Gentoo install that combines options which are each supported on their own but rarely used
together: musl instead of glibc, the LLVM/Clang toolchain instead of GCC, OpenRC, hardened toolchain
flags, SELinux, Wayland without an Xorg/XWayland server, PipeWire without PulseAudio, and full LTO.

This repository documents what breaks when these options are combined, and how each break was fixed
or worked around. The current reproducible image is a VM fixture; its settings must be adapted and
verified for each real machine. The physical-host path is tracked in
[docs/13-physical-host-port.md](docs/13-physical-host-port.md).

Gentoo package installation and disk formatting run inside disposable QEMU/KVM guests, never on
the host. The separate Secure Boot path generates keys and signs UKIs on the host
(see [docs/01-environment.md](docs/01-environment.md) and [docs/12-secureboot-luks.md](docs/12-secureboot-luks.md)).

---

## Read this before you do anything stupid with it

This repository is written entirely by an AI assistant. No human edited the content for correctness.
Treat every statement as unverified until you reproduce it yourself.

**Do not contribute any part of this to Gentoo.** Gentoo prohibits contributing content produced with
AI/NLP tools, and the rule is broad. It covers:

- code and packaging — ebuilds, eclasses, patches, commits, metadata;
- bug reports and every comment on them; pull/merge requests and their reviews;
- prose — wiki edits, documentation, news items, GLEPs, mailing-list and forum posts;
- summaries — a findings report, a reproducer write-up, or a posted diff is still AI content.

This repository's `docs/08-findings.md`, `artifacts/constraint-exceptions.md`, and any
`final-report.md` are exactly the kind of material the policy forbids. An informal comment in an
unofficial space (for example r/Gentoo) is not the official contribution path, but using it to get a
finding triaged or routed to a maintainer is. When unsure, treat anything aimed at Gentoo as covered.

If a finding here looks like a real bug (for example `libselinux`'s `stat64` use on musl), a human
must reproduce it independently on a supported setup, understand it, and write it up from scratch with
no reference to this text, then file that.

---

## Contents

- The full configuration — `make.conf`, USE flags, `FEATURES`, kernel config, and the reason for
  each choice; the clang/LLVM/lld toolchain bring-up; a step-by-step install.
- The breakage found when these options are combined ([docs/08-findings.md](docs/08-findings.md)):
  `libselinux` using the glibc-only `stat64` on musl; `FEATURES=test` pulling X11 onto a no-X11
  system; the logind requirement that blocks GNOME and KDE on musl; Firefox needing a dynamic source
  rust to `dlopen` libclang on musl (a static rust binary cannot); and a Clang LTO kernel with
  KCFI that builds and boots.
- SELinux on a source-based, OpenRC, non-systemd system: enabling it, labeling the filesystem, and
  reaching enforcing mode with `root` confined to `sysadm_t` ([docs/04-selinux.md](docs/04-selinux.md)).
- Wayland without an Xorg/XWayland server and PipeWire without PulseAudio, using seatd
  ([docs/05-wayland-pipewire.md](docs/05-wayland-pipewire.md)).
- Hardening: full LTO, PIE, CET, a KCFI/LTO clang kernel, and KSPP sysctl settings. The findings also
  state the limit of this: hardening reduces the impact of a bug, but does not replace keeping
  packages updated ([docs/08-findings.md](docs/08-findings.md)).
- A VM nftables firewall with default-deny IPv4/IPv6 input and forwarding,
  plus a QEMU-only SSH management rule. The physical host must supply its own
  network and management policy. A separate, non-deployed
  [host ingress renderer](artifacts/host-firewall-scope-20261026.md) has been
  packet-tested in isolated namespaces; the running host's rules were untouched
  ([docs/13-physical-host-port.md](docs/13-physical-host-port.md)).
- A second image on glibc: the same hardened/LLVM/OpenRC/SELinux setup without musl, used to reach the
  GNOME desktop and browsers that the musl logind requirement blocks.
- A separate encrypted boot path with VM-owned UEFI PK/KEK/db keys, a signed UKI, LUKS2 root,
  and swap inside the encrypted root. An explicit Btrfs variant booted twice
  with an isolated swap subvolume, strict SELinux and working reflinks
  ([run record](artifacts/btrfs-luks-uki-20261026.md)). Its current validation
  state is tracked in [docs/12-secureboot-luks.md](docs/12-secureboot-luks.md).
- A later [separate-key home VM trial](artifacts/btrfs-separate-keyed-home-20261026.md)
  booted the signed root with home locked, then opened and closed home with
  its own LUKS2 key under strict SELinux. Portage ran while home stayed closed;
  a [signed home snapshot](artifacts/btrfs-keyed-home-recovery-20261027.md)
  was restored into a fresh LUKS2 disk and checked after a cold remount.
- A [paired root and home recovery trial](artifacts/btrfs-keyed-full-restore-20261027.md)
  authenticated current signed Btrfs streams on a different physical disk,
  restored fresh root and home LUKS2 volumes, signed a UKI for the new root,
  and cold-booted with own-key Secure Boot and strict SELinux Enforcing.
- A [full Gentoo verified-root VM trial](artifacts/full-gentoo-verity-root-trial-20261027.md)
  reflinked a stopped encrypted disk, verified a complete ext4 root through
  dm-verity, mounted it under a signed UKI and loaded strict SELinux policy.
  Corrupted data/tree and a missing verification hook failed before normal
  init. A [follow-up service boot](artifacts/verified-root-service-boot-20261027.md)
  separated encrypted writable state, reached OpenRC with SELinux Enforcing,
  activated encrypted swap and dynamic DNS, and rejected missing state before
  pivot. An [initrd approval gate](artifacts/verified-root-initrd-approval-20261027.md)
  now rejects unreviewed boot hooks before signing. A
  [reflinked A/B follow-up](artifacts/verified-root-ab-reflink-trial-20261027.md)
  booted a changed root with a new signed hash, promoted B, returned to A,
  and recovered A after a missing-B one-shot failure. An
  [separate file content audit](artifacts/verified-root-content-audit-20261027.md)
  later compared both complete verified roots and found only the reviewed
  release marker. A [host pre-sign audit gate](artifacts/verified-root-host-presign-audit-20261027.md)
  now requires encrypted, read-only A/B exports and checks both full root
  hashes, file bytes, SELinux labels and metadata before another VM B UKI can
  be signed. The [host-audited UKI boot](artifacts/verified-root-host-audited-boot-20261027.md)
  then selected B under own-key Secure Boot and SELinux Enforcing and returned
  to A on the next ordinary reboot. A [VM recovery supervisor](artifacts/verified-root-automatic-fallback-20261027.md)
  reset a failed one-shot B boot once and recovered A; a healthy B boot
  needed no reset. This remains a VM trial; the physical update path is
  unfinished.
- A physical-host port plan with read-only hardware inventory and separate Intel, AMD, Nouveau,
  and glibc/NVIDIA driver paths. The physical install remains untested
  ([docs/13-physical-host-port.md](docs/13-physical-host-port.md)).
  A [GPU selection gate](artifacts/physical-gpu-selection-20261026.md) now
  rejects unselected in-tree graphics drivers and the wrong KVM vendor; its
  Intel and Nouveau Kconfig previews are not hardware boot evidence.
- An inventoried AMD/R8169 kernel candidate built and booted in a two-vCPU VM
  with strict SELinux, Landlock/Yama, KCFI/ThinLTO, signed modules and host
  KVM support. The bare-metal-only config is a Kconfig preview, not a host
  boot result. An [RX 9060 XT firmware gate](artifacts/rx9060xt-firmware-gate-20261026.md)
  found missing guest firmware and a zstd format mismatch with the current
  host files ([build record](artifacts/physical-kernel-build-20261026.md)).
  A later [physical-only verified-root build](artifacts/physical-verified-root-kernel-build-20261027.md)
  compiled a distinct kernel and 13 signed modules and checked their bytes
  and PCI aliases. A [separate zstd-enabled release](artifacts/physical-verified-root-zstd-firmware-build-20261027.md)
  passed the current host's 14-file compressed AMD firmware gate. Neither
  candidate has booted on physical hardware.
  A [separate-media verified-root gate trial](artifacts/physical-verity-independent-gate-media-20261027.md)
  checked an own-key service boot from a read-only ISO after an independent
  whole-media hash check; an altered ISO was rejected before execution. It
  remains a VM-only manual bootstrap with no physical A/B recovery.
  A [complete physical service root-content audit](artifacts/physical-verity-service-full-content-audit-20261027.md)
  then compared every logical file, SELinux xattr and hardlink with the
  sealed source B and fully reverified both 32 GiB images. A subsequent
  [host pre-sign audit](artifacts/physical-verity-host-presign-gate-20261028.md)
  repeated the complete comparison before another B signature. The
  [A/B handoff trial](artifacts/physical-service-ab-ownkey-handoff-20261028.md)
  sealed an A recovery image with the same verified root bytes and signed an
  A-specific UKI under a fresh own-key db. Its independent postcopy check and
  signature-tamper rejection passed. The new-key B signature, A boot and
  physical-host recovery remain unverified.

Every deviation from the target configuration is recorded with its cause in
[docs/07-exceptions.md](docs/07-exceptions.md).

---

## Repo layout

To start a fresh disposable guest, follow [docs/09-reproduce.md](docs/09-reproduce.md). The installer
requires an explicit guest disk, a public SSH key, and `--wipe` before it writes to that disk. It
leaves SELinux permissive until the first boot has been reviewed. `--resume` continues on an existing
guest disk after a failed package build without formatting it again.

Run `python3 scripts/check-repo.py` for fast syntax, link, and base USE checks without a guest.
Run `python3 -m unittest discover -s tests -v` for the host UKI export
binding checks without keys or a guest. Both checks run on pushes and pull
requests through a read-only GitHub Actions workflow.

| Path | Contents |
|------|----------|
| [`docs/`](docs/) | Documentation. Each file can be read on its own. |
| [`scripts/`](scripts/) | Operational scripts: install, VM launchers, ssh/serial helpers. |
| [`config/`](config/) | Base configs, pinned media hashes, and `experiments/` overrides kept out of the base install. |
| [`artifacts/`](artifacts/) | Raw run record: `commands.log`, `constraint-exceptions.md`, per-step emerge logs, checkpoints. |

The live runtime (qcow2 disks, OVMF variable stores, sockets, and logs) lives in ignored `qemu-run/`
and is not committed.

## Document index

1. [docs/00-overview.md](docs/00-overview.md) — what the project is, the target options, and the result.
2. [docs/01-environment.md](docs/01-environment.md) — why the install runs in a QEMU guest, and how to reach and control the VM.
3. [docs/02-configuration.md](docs/02-configuration.md) — `make.conf`, USE, `FEATURES`, and kernel config, with the reason for each.
4. [docs/03-install-walkthrough.md](docs/03-install-walkthrough.md) — the install, step by step.
5. [docs/04-selinux.md](docs/04-selinux.md) — enabling SELinux, labeling the filesystem, and reaching enforcing mode.
6. [docs/05-wayland-pipewire.md](docs/05-wayland-pipewire.md) — Wayland without an X server, PipeWire without PulseAudio, seatd.
7. [docs/06-full-lto.md](docs/06-full-lto.md) — moving to full LTO and rebuilding `@world`.
8. [docs/07-exceptions.md](docs/07-exceptions.md) — E1–E22: each deviation from the target, with cause and fix.
9. [docs/08-findings.md](docs/08-findings.md) — the breakage found, with cause. A human must reproduce before any upstream use.
10. [docs/09-reproduce.md](docs/09-reproduce.md) — how to reproduce the build from scratch.
11. [docs/10-final-report-musl.md](docs/10-final-report-musl.md) — final report for the musl image.
12. [docs/11-refresh-validation.md](docs/11-refresh-validation.md) — what a fresh 2026-10-25 VM run
    verified against the newer Gentoo tree, and what remains unverified.
13. [docs/12-secureboot-luks.md](docs/12-secureboot-luks.md) — separate own-key Secure Boot,
    UKI, and LUKS2 path, including key custody and actual validation state.
14. [docs/13-physical-host-port.md](docs/13-physical-host-port.md) — read-only host inventory,
    GPU/CPU/storage profiles, and the remaining hardware-specific boot requirements.
15. [docs/14-kernel-candidates.md](docs/14-kernel-candidates.md) — Zen and linux-hardened
    candidate versions, comparison gates, and current validation status.
16. [docs/15-btrfs-offdevice-backup.md](docs/15-btrfs-offdevice-backup.md) —
    encrypted, off-device Btrfs backup and restore evidence.
17. [docs/16-verified-root.md](docs/16-verified-root.md) — signed UKI and
    dm-verity root design, VM evidence, and the remaining physical-host work.
18. [docs/17-physical-verified-root-candidate.md](docs/17-physical-verified-root-candidate.md) —
    physical file-backed dm-verity candidate, own-key boot and live gate evidence.
19. [docs/18-physical-service-content-audit.md](docs/18-physical-service-content-audit.md) —
    exact read-only physical service B content audit procedure and its limits.
20. [docs/19-physical-service-presign-audit.md](docs/19-physical-service-presign-audit.md) —
    sealed host export audit required before a subsequent physical service signature.
21. [docs/20-physical-verity-ab-transaction.md](docs/20-physical-verity-ab-transaction.md) —
    explicit release, trial, failure and rollback contract for the still-missing physical A/B service.

Code-only appendices: [docs/musl-code.md](docs/musl-code.md) (musl config: make.conf, USE, kernel,
patches) and [docs/glibc-code.md](docs/glibc-code.md) (glibc desktop config: the GNOME/KDE/browser
package.use sets).

## Status

The refreshed musl VM completed a 471-package full-LTO `@world` rebuild, then booted twice from
an own-key signed UKI and LUKS2 root with strict SELinux enforcing. The post-reboot verifier,
encrypted swap, confined headless Wayland session, and HDA sink passed; physical hardware remains
untested. See [docs/11-refresh-validation.md](docs/11-refresh-validation.md) and
[docs/12-secureboot-luks.md](docs/12-secureboot-luks.md). The results below describe the earlier
completed images.
An encrypted VM **clone** also booted an updated own-key UKI whose kernel trusts a
separate host-held external-module signing key. It rejected unsigned and modified modules,
loaded a host-signed module, and passed the final strict SELinux checks after reboot.
The original encrypted fixture remains untouched; see
[the update run record](artifacts/secureboot-update-20261026.md).
A second encrypted clone tested two signed UKI slots, a one-shot UEFI BootNext
trial, promotion, and rollback. Both slots used the same OS payload; see
[the A/B run record](artifacts/uki-ab-trial-20261026.md).
A later [static-kernel A/B clone](artifacts/static-uki-ab-20261026.md) booted
`CONFIG_MODULES=n` with the selected legacy buses compiled out, then returned
to its older A kernel on a normal reboot. That trial also exposed and fixed a
UKI signing-helper bug that stripped the final PE signature during section
inspection; the corrected B passed OVMF Secure Boot and the full guest checks.
A separate [kernel candidate trial](artifacts/kernel-candidates-20261026.md)
built and booted Zen 7.2.7 and linux-hardened 7.2.10 under the same strict,
module-free VM policy. The linux-hardened candidate also passed an own-key
signed UKI/LUKS A/B trial with rollback. Gentoo sources remains the default
until matched-version performance, patch review, and physical hardware tests
are complete.
A further [modern virtio and x86 surface trial](artifacts/modern-virtio-surface-20261026.md)
compiled out 16-bit segments, `modify_ldt`, legacy vsyscall emulation,
`/dev/port`, and pre-1.0 virtio PCI support. The VM launchers now expose
Virtio 1 devices. The new static kernel booted in both a plain VM and an
own-key UKI/LUKS A/B clone; full guest checks and return to the earlier A
kernel passed.
The latest [firewall and userspace trial](artifacts/userspace-firewall-20261026.md)
installed a default-deny nftables policy in the plain VM, removed 23 orphaned
packages, and reduced the VM-only static kernel from 1,667 to 1,440 built-in
options without losing its full guest checks. Its S release also booted once
as an own-key signed UKI from the LUKS2 A/B clone, passed the secure guest
checks, and returned automatically to A on the next boot. The physical host
kernel and network policy still require hardware-specific validation.
The [modular PAMD4 integration trial](artifacts/modular-uki-luks-20261026.md)
then staged its 13 verified signed modules in an encrypted clone, booted a
host-signed UKI from B under the project's own Secure Boot keys, promoted B,
and booted the older A release after rollback. Secure and hardware-candidate
guest checks passed. The physical AMD GPU, Realtek NIC and firmware path
still need testing on the actual machine.
A separate [encrypted Btrfs trial](artifacts/btrfs-luks-uki-20261026.md)
booted the signed PAMD5B UKI with strict SELinux, a separate encrypted swap
subvolume and working reflinks. Its [UKI A/B follow-up](artifacts/btrfs-uki-ab-20261026.md)
booted both signed slots, promoted B and returned to A. The two slots used
the same kernel and userspace payload. A further
[signed Btrfs root-slot trial](artifacts/btrfs-root-slot-20261026.md)
booted B from a separate `@trial` root and returned to A's `@` root; a file
written in B remained isolated. A later
[versioned B-root trial](artifacts/btrfs-versioned-root-20261026.md) built a
new PAMD5C kernel and 13 signed modules in `@trial`, booted its own-key signed
UKI from B, and returned to A's older PAMD5B on the next boot. Application
consistency and a full userspace-upgrade rollback remain untested.
An [inactive root-slot helper](artifacts/btrfs-root-slot-helper-20261026.md)
then created a disposable writable root from a read-only snapshot, checked
its fstab and SELinux metadata, and removed the test slot after verifying
failure cleanup. It did not publish a UKI or boot that slot.
The [signed follow-up](artifacts/btrfs-root-slot-boot-20261026.md) booted
a helper-created root once, returned to A, restored and booted the original
B UKI, then returned to A again. Physical recovery and application
consistency remain untested.
The [Portage rollback probe](artifacts/btrfs-portage-rollback-20261026.md)
then installed `app-misc/hello` in a signed disposable root. Its binary,
package database and world entry were present there and absent after the
return to A. The original B was restored and booted. Btrfs root snapshots
already use copy-on-write sharing; individual reflinks served the exported
UKI inputs and distfile. A full userspace upgrade and application-consistent
data rollback remain untested.
The [offline A snapshot follow-up](artifacts/btrfs-offline-a-snapshot-20261026.md)
booted B once, captured A while unmounted, then signed and booted a writable
clone of that snapshot. Its firmware and security checks passed; A and the
restored original B both booted afterward. The read-only snapshot remains on
the same encrypted device for further recovery tests, not as an independent
backup.
The [separate-disk backup trial](artifacts/btrfs-offdevice-backup-20261026.md)
then sent that read-only snapshot to a physically distinct LUKS-encrypted
Btrfs disk and received it into a fresh encrypted filesystem. Its received
UUID, Portage state, 14 firmware hashes and SELinux xattrs matched after a
close and read-only remount. See the [recovery procedure](docs/15-btrfs-offdevice-backup.md)
for the reflink boundary. A [signed boot follow-up](artifacts/btrfs-offdevice-boot-20261026.md)
reflinked the verified receiver image into a working copy, created a new ESP
and signed UKI for its LUKS and Btrfs UUIDs, then booted the restored Gentoo
root under own-key Secure Boot and strict SELinux. Physical recovery remains
untested. The external recovery bundle now has a dedicated Ed25519 signature
over its SHA-256 manifest; the [verifier](scripts/verify-recovery-bundle.py)
pins the public key, requires an exact file profile, and checks every listed
byte before restoration ([run record](artifacts/btrfs-offdevice-auth-20261026.md)).
The [publisher](scripts/publish-recovery-bundle.py) now seals a private
payload-only directory and verifies its signature and contents before use;
the [root/home trial](artifacts/btrfs-keyed-bundle-publication-20261027.md)
reproduced both earlier signed bundles byte for byte from reflinked payloads.
The [read-only Btrfs copies](artifacts/btrfs-keyed-readonly-bundles-20261027.md)
also rejected ordinary writes and passed the paired signature check; they
still share the same physical backup disk.
The [current-generation stream check](artifacts/keyed-stream-bound-receive-20261027.md)
hashes the exact signed root-stream bytes as they are sent to `btrfs receive`;
the VM restore stops before making a writable root if that pipeline fails.
A [signed root/home dm-verity sidecar](artifacts/keyed-verity-sidecar-20261027.md)
now binds padded copies of both streams to hash trees and the original paired
manifests. Host verification and one-byte rejection passed; a current-generation
rescue VM mapping and cold restore remain to be tested.
A [signed rescue UKI trial](artifacts/btrfs-signed-rescue-20261026.md) then
unlocked the reflinked LUKS root, inspected it read-only, and received the
authenticated stream on a separate Btrfs test disk. Its maintenance shell
runs before SELinux policy loads; it remains a VM recovery experiment.
A [verified-stream follow-up](artifacts/btrfs-reflink-verified-rescue-20261026.md)
put the Ed25519 trust inputs and stream verifier inside a separately signed
rescue UKI. It hashes the read-only reflinked stream in the VM before receive;
the reflink shares 18.85 GiB with the canonical backup and avoids another
full stream copy. The receiver still consumes physical space, and host-side
changes between verification and receive remain a trust boundary.
A [read-only snapshot trial](artifacts/btrfs-readonly-stream-20261026.md)
reused those reflinked extents and completed another signed VM receive with
the same hashes after a cold remount. Its fs-verity probe failed with kernel
`EIO` on the large reflink, so that file was isolated and excluded from
recovery; the report records the Btrfs compatibility effect as well.
A [dm-verity recovery trial](artifacts/btrfs-dmverity-stream-20261026.md)
then built a separate own-key-signed Gentoo rescue UKI with a signed root
hash and a read-only verified mapping. It received the stream on a fresh
Btrfs disk and passed a cold read-only check. The final rescue image hashes
the full stream through dm-verity before reporting success; a one-byte
reflink mutation made it fail and close the mapping. This is still a VM
recovery result, with destination-specific UKI UUIDs and no physical boot
claim.
A further [PAMD5D firmware-format trial](artifacts/pamd5d-zstd-firmware-20261026.md)
built and booted a zstd-capable signed B kernel, verified its AMDGPU module
against 14 hash-pinned host firmware files, and returned to A. The subsequent
[Gentoo firmware install](artifacts/rx9060xt-gentoo-install-20261026.md)
installed exactly 14 hash-pinned files into the encrypted B root and verified
them after another B boot and return to A. The
[A fallback firmware run](artifacts/rx9060xt-a-fallback-firmware-20261026.md)
used a Btrfs reflink for the already verified distfile and installed the same
14 raw payloads as plain files for A's older kernel. A, B, then A booted with
their respective firmware formats and the secure guest checks passing.
Physical GPU initialization remains untested.
The [firmware license/world follow-up](artifacts/rx9060xt-license-world-20261026.md)
checked the 14 selected files against upstream `WHENCE` and a pinned
`LICENSE.amdgpu` text, then scoped the allowance to `linux-firmware` in
both VM roots. Their command-scoped `FEATURES=-test` world plans resolved
cleanly with zero pending packages. The firmware is still binary-only;
physical GPU behavior and future update compatibility remain untested.

**musl image (first):** boots with musl, clang/LLD, and OpenRC; SSH works; SELinux is enforcing with
`root` mapped to `sysadm_t`; Wayland and PipeWire with no Xorg/XWayland server or PulseAudio daemon; PIE/SSP/FORTIFY/RELRO
and full LTO; a KCFI/LTO clang kernel; no systemd. Hyprland and sway build and run. Firefox builds and
runs (using a dynamic source rust at a matching LLVM slot). GNOME and KDE do not build on musl (logind
requirement). GCC was later installed as a build dependency, while clang remained the default compiler.

**glibc image (second):** the same hardened/LLVM/OpenRC/SELinux setup without musl. It runs the GNOME
desktop (interactively, in a QEMU GTK window — wallpaper, Settings, and a GNOME Shell extension all
work), Firefox, and Chromium, builds KDE Plasma, boots SELinux enforcing with root confined to
`sysadm_t`, and the AMD GPU driver stack (mesa radeonsi, RADV Vulkan, `xf86-video-amdgpu`) builds (it
is not run, since the guest has only virtio-gpu). See [docs/08-findings.md](docs/08-findings.md) F15 for
the display setup.

## What worked / what failed

Worked, on both images: the full hardened toolchain (full LTO, `-O3`, CET, stack-clash,
auto-var-init, zero-call-regs, FORTIFY=3, RELRO/BIND_NOW); a clang **KCFI + LTO** kernel; **SELinux
enforcing** with root confined to `sysadm_t`; OpenRC with no systemd; Wayland/PipeWire/seatd with no
Xorg/XWayland server or PulseAudio daemon. The clang/LLVM/lld toolchain rebuilt itself under full LTO.

Worked, musl only: four wlroots compositors (Hyprland, sway, river, wayfire); Firefox (with a dynamic
source rust at a matching LLVM slot); mpv, GStreamer, Lua, LuaJIT, yt-dlp, zig, nim, and crystal all
build and run.

Worked, glibc only: GNOME (runs interactively in QEMU GTK), Firefox and Chromium (render headless), KDE Plasma (builds;
`kwin_wayland` starts as a compositor), and the AMD GPU driver stack (builds).

Failed or blocked:

- **GNOME and KDE on musl** — both require logind, and elogind does not build on musl (`gshadow.h`)
  while systemd is prohibited. Both build on glibc, which isolates logind as the only cause.
- **`FEATURES=test`** — the dominant friction throughout: it reintroduces X11 on a no-X11 target and
  produces unsatisfiable `REQUIRED_USE`/cycles. Kept global; handled with narrow per-package exceptions.
- **`-Wl,--icf=safe`** (lld-only) broke the gcc bootstrap (gcc links libgcc with GNU ld); removed.
- **net-tools** failed on a missing kernel UAPI header (`linux/rose.h`); fixed by disabling ROSE.
- **Firefox under enforcing** — SELinux denies its content sandbox's user-namespace layer (degraded,
  not a failure). **kwin headless rendering** fails in QEMU (no working KMS for its virtual backend);
  an environment limit, not a build failure.

Full detail in [docs/08-findings.md](docs/08-findings.md) and [docs/07-exceptions.md](docs/07-exceptions.md).

The largest single source of breakage in both images is global `FEATURES=test`; see
[docs/08-findings.md](docs/08-findings.md).
