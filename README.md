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

## Recorded work

The [experiment map](docs/00-overview.md) links the commands to what each VM run actually showed.

| Experiment | Commands and evidence | Recorded scope |
| --- | --- | --- |
| musl/Clang/OpenRC base | [VM commands](docs/09-reproduce.md), [configuration](docs/02-configuration.md) | The VM built and booted; a new media and Gentoo tree need fresh checks. |
| Own-key UKI and LUKS2 | [Encrypted boot sequence](docs/12-secureboot-luks.md) | A separate encrypted VM booted from the signed UKI. |
| Strict SELinux and private homes | [Observed transition](docs/04-selinux.md) | The single-user VM booted strict/Enforcing; privileged package code remains in the trust boundary. |
| Build and policy failures | [Findings](docs/08-findings.md), [exceptions](docs/07-exceptions.md) | Version-specific failures and tested fixes. |
| Physical host adaptation | [Hardware inventory](docs/13-physical-host-port.md), [boot trust](docs/23-physical-boot-trust.md), [A/B contract](docs/20-physical-verity-ab-transaction.md) | Hardware-specific plans and VM tests; no physical boot acceptance. |
| Validation trail | [Ledger](docs/21-validation-ledger.md), [artifacts](artifacts/) | Dated results and rejected cases. |

## Current validation boundary

The refreshed musl VM completed a full-LTO rebuild and booted an own-key UKI from LUKS2 with strict SELinux Enforcing ([run record](docs/11-refresh-validation.md)). A later physical-profile VM booted both signed, audited dm-verity slots and recovered A after a rejected B signature and after one external reset of a signed one-shot B ([A/B record](artifacts/physical-forceoff-ab-ownkey-vm-20261028.md), [reset record](artifacts/physical-forceoff-ab-hang-reset-vm-20261028.md)).

A later [SELinux recheck](artifacts/selinux-postmerge-hook-20261026.md#2026-10-29-full-installed-context-sweep) found stale package-install labels and 150 other wrong file contexts in the historical plain VM. The current verifier rejects them; a disposable clone passed after targeted relabeling and rebooting. The encrypted VM had no installed-path mismatches. The original images remain unchanged.

The historical encrypted image still has a WirePlumber mmap rule for all `etc_t` files. The [narrowed SELinux policy trial](artifacts/selinux-postmerge-hook-20261026.md#2026-10-29-wireplumber-config-type) replaced it with a dedicated `.conf` label in disposable plain and encrypted clones; current verifiers and the HDA sink passed after reboot. The original images were not replaced.

A separate watchdog kernel booted from a fresh own-key UKI, then recovered the same encrypted root after a real QEMU watchdog expiry ([trial](artifacts/physical-watchdog-i6300esb-ownkey-vm-20261028.md)). Its integration into a verified A/B release is in progress. Autonomous B-to-A watchdog recovery, application-consistent rollback and physical Intel, AMD or NVIDIA boots remain unverified. The [experiment map](docs/00-overview.md#verified-scope) lists each proved layer and its limit.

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

Start with [the experiment map](docs/00-overview.md). The long run history lives in the [validation ledger](docs/21-validation-ledger.md); the detailed procedures remain in `docs/` and raw evidence in `artifacts/`.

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
