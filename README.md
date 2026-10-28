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

## Choose a path

The [project guide](docs/00-overview.md) separates runnable steps from VM evidence and physical-host plans.

| Goal | Follow | Proven scope |
| --- | --- | --- |
| Build the musl/Clang/OpenRC base VM | [Reproduce](docs/09-reproduce.md) → [configuration](docs/02-configuration.md) | A prior VM build; recheck current media and Gentoo tree. |
| Add own-key Secure Boot, UKI and LUKS2 | [Encrypted boot runbook](docs/12-secureboot-luks.md) | A separate encrypted VM boot; the plain source disk remains a separate artifact. |
| Use strict SELinux and private homes | [SELinux procedure](docs/04-selinux.md) | Strict/Enforcing single-user VM; privileged package code remains in the trust boundary. |
| Port to Intel, AMD or NVIDIA hardware | [Host inventory and choices](docs/13-physical-host-port.md) → [boot trust](docs/23-physical-boot-trust.md) → [A/B contract](docs/20-physical-verity-ab-transaction.md) | Hardware-specific plan and VM tests; no physical boot acceptance. |
| Understand a failure or exception | [Findings](docs/08-findings.md) → [exceptions](docs/07-exceptions.md) | Version-specific reproductions and fixes. |
| Inspect the evidence trail | [Validation ledger](docs/21-validation-ledger.md) → [artifacts](artifacts/) | Historical run records, including rejected cases. |

## Current validation boundary

The refreshed musl VM completed the full-LTO rebuild and booted an own-key signed UKI from LUKS2 with strict SELinux Enforcing ([validation](docs/11-refresh-validation.md), [boot path](docs/12-secureboot-luks.md)). The physical-profile B service passed a complete host pre-sign audit ([record](artifacts/physical-verity-host-presign-gate-20261028.md)). Under one new disposable own-key db, B passed its full VM live gate and A passed one-shot and promoted-default boots with full live gates. A then recovered after OVMF rejected a deliberately corrupted B UKI; the intact B was restored and the A/B ESP gate passed ([handoff](artifacts/physical-service-ab-ownkey-handoff-20261028.md)). Validly signed boot failures, application-state rollback and physical Intel, AMD or NVIDIA boots remain unverified.

A newer physical-only kernel with forced module load and unload disabled passed a [clean Gentoo 7.3 build and independent module gates](artifacts/physical-force-module-off-clean-build-20261028.md), a [direct NVMe/LUKS VM boot](artifacts/physical-force-module-off-nvme-boot-20261028.md), and a [fresh own-key signed UKI boot under OVMF Secure Boot](artifacts/physical-forceoff-ownkey-uki-boot-20261028.md). The own-key trial used a mutable ext4 root; the new kernel has not been published as a verified-root A/B release or booted on physical hardware.

The [new-generation B candidate](artifacts/physical-forceoff-b-candidate-store-20261028.md) passed complete offline dm-verity and signed-module gates. Its first host pre-sign audit rejected an fs-verity read error; a second audit against independently copied, sealed inputs is running. This candidate has no signed B UKI or booted A recovery slot yet.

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

## Documentation map

Start with [the project guide](docs/00-overview.md). The long run history lives in the [validation ledger](docs/21-validation-ledger.md); the detailed procedures remain in `docs/` and raw evidence in `artifacts/`.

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
