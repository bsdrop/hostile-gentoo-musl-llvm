# Experiments and verified scope

This page maps the recorded builds to their commands and evidence. The
numbered documents retain the steps and observations; [the validation
ledger](21-validation-ledger.md) and `artifacts/` retain the chronological VM
experiments. An old pass describes its exact image and software tree. Repeating
the commands on a newer Gentoo tree or another machine requires fresh checks.

## Recorded paths

| Recorded work | Commands and explanation | What the evidence covers |
| --- | --- | --- |
| musl/Clang/OpenRC base and SELinux transition | [VM commands](09-reproduce.md), [configuration](02-configuration.md), [observed SELinux sequence](04-selinux.md) | The plain-disk VM reached strict/Enforcing with confined logins. |
| LUKS2 and own-key Secure Boot | [Encrypted boot commands](12-secureboot-luks.md), [verified root experiments](16-verified-root.md) | A separate signed UKI VM booted; its source disk and recovery path were retained during validation. |
| Build and policy failures | [Findings](08-findings.md), [exceptions](07-exceptions.md) | The dependency, version, observed failure and narrow workaround for each recorded case. |
| Intel/AMD/NVIDIA host adaptation | [Host inventory](13-physical-host-port.md), [boot trust](23-physical-boot-trust.md), [A/B contract](20-physical-verity-ab-transaction.md) | Hardware choices and VM evidence; no physical machine was certified. |
| Claim-by-claim evidence | [Validation ledger](21-validation-ledger.md), linked `artifacts/` record, verifier source and inputs | The success and rejection evidence for a particular trial. |

The plain VM procedure ends before encrypted boot. The LUKS2/UKI procedure
creates a **separate** disk and key hierarchy. The physical-host documents
describe hardware choices and acceptance gates; they are not a generic
installer for arbitrary computers.

## What this combination targets

The first image combines amd64 musl, Clang/LLD, OpenRC, hardened toolchain
flags, full LTO, SELinux, Wayland without Xorg/XWayland, PipeWire without a
PulseAudio daemon and as many package tests as the dependency graph permits.
GCC can still arrive as a build dependency. The glibc image tests GNOME,
KDE and browsers when the musl/logind combination blocks them. Deviations
from either target are recorded in [exceptions](07-exceptions.md).

The dominant friction in the base stack is global `FEATURES=test`: it changes
dependency resolution and can pull X11 back into a no-X11 build. SELinux
integration on a musl/LLVM profile adds its own policy, labeling, PAM and
Portage constraints. Start with [findings](08-findings.md) when one of these
steps fails; do not apply an old local policy module or package override
without checking the current denial and ebuild.

## Verified scope

| Layer | Direct evidence | Limit |
| --- | --- | --- |
| Refreshed musl VM | Full-LTO `@world`, own-key signed UKI/LUKS2 boot and strict SELinux Enforcing ([run record](11-refresh-validation.md)) | A particular VM and Gentoo tree; a [later recheck](../artifacts/selinux-postmerge-hook-20261026.md#2026-10-28-recheck-of-the-older-musl-source-image) found stale labels in its old plain source image. |
| Home isolation | `user_u` desktop login, private home DAC/labels and negative access check ([SELinux audit](04-selinux.md#current-home-boundary-audit)) | Single user; privileged Portage remains trusted. |
| Physical-profile service B | Own-key UKI/LUKS boot, complete host audit, full new-key B VM live gate and rejection of a corrupted B UKI with A recovery ([record](19-physical-service-presign-audit.md), [handoff](../artifacts/physical-service-ab-ownkey-handoff-20261028.md)) | Validly signed boot failure and physical GPU/NIC boot remain untested. |
| Physical-profile A | Guest-exported sealed recovery image, one-shot and promoted-default own-key A boots with full live gates ([handoff](../artifacts/physical-service-ab-ownkey-handoff-20261028.md)) | Same userspace content as B; application-state rollback and physical boot remain untested. |
| Force-off physical kernel | Clean Gentoo 7.3 build, separate A/B host audits and own-key UKIs; B default, A one-shot/default and signature-rejected B to A recovery passed full live gates ([build](../artifacts/physical-forceoff-ownkey-uki-boot-20261028.md), [candidate](../artifacts/physical-forceoff-b-candidate-store-20261028.md), [A/B VM](../artifacts/physical-forceoff-ab-ownkey-vm-20261028.md)). A signed, healthy one-shot B also returned to A after a single external reset of a host-paused VM ([reset trial](../artifacts/physical-forceoff-ab-hang-reset-vm-20261028.md)). | Intrinsic kernel hang detection, autonomous A/B watchdog fallback, application-state rollback and physical hardware remain untested. |
| QEMU watchdog candidate | Separate Gentoo 7.3 kernel built with i6300esb, 13 signed modules and strict SELinux; [direct boot](../artifacts/physical-watchdog-i6300esb-direct-vm-20261028.md) and a [fresh own-key UKI boot](../artifacts/physical-watchdog-i6300esb-ownkey-vm-20261028.md) recovered the same LUKS root after actual virtual-watchdog expiry. | No autonomous verified A/B fallback, physical watchdog or early-boot recovery yet. |
| Intel, AMD and NVIDIA hosts | Inventory and build choices ([port plan](13-physical-host-port.md)) | No real-host acceptance. |

The Secure Boot keys in the experiments are disposable. Secure Boot and
dm-verity authenticate the selected generation but do not by themselves
provide freshness, unattended recovery, protection from compromised root,
or application-consistent rollback. The [A/B contract](20-physical-verity-ab-transaction.md)
lists the additional gates.

## Disk footprint

`qemu-run/` is ignored runtime state and contains most of the disk images.
On Btrfs, `du` counts reflinked extents for each path; use `df -h /home` for
remaining space and `btrfs filesystem du -s qemu-run/<trial>` to estimate a
trial's **exclusive** space before cleanup. `Set shared` also counts extents
referenced by the selected files, but other clones may still reference them;
neither `du` nor the sum of these columns predicts the exact `df` gain
([Btrfs `du` definition](https://btrfs.readthedocs.io/en/stable/btrfs-filesystem.html)).
Before deleting a disposable VM disk, check that it is stopped and that no
overlay uses it as a backing file (`qemu-img info --backing-chain`). Retain a
verified off-device copy of any image needed for recovery; the older derivative
experiment disks removed on 2026-10-28 were not recovery baselines. Keep active
audit inputs until the process using them finishes. The dated reports preserve
hashes and outcomes, but private qcow2 and raw audit inputs are not committed;
some old audit payloads have been deleted, so their exact old gates require
recreated inputs to rerun.
On 2026-10-29, 32 idle ignored audit/probe and older VM-clone directories were
removed after process, mount and QCOW backing checks. The canonical plain and
encrypted images passed `qemu-img check` afterward. Three signed keyed backup
bundles remain as read-only Btrfs subvolumes; removing their ordinary reflink
copies did not reclaim the displayed size of those sealed bundles.

## Document groups

- **Build the base:** [environment](01-environment.md),
  [configuration](02-configuration.md), [install walkthrough](03-install-walkthrough.md),
  [reproduce](09-reproduce.md), [musl code](musl-code.md).
- **Understand the combination:** [SELinux](04-selinux.md),
  [Wayland/PipeWire](05-wayland-pipewire.md), [full LTO](06-full-lto.md),
  [exceptions](07-exceptions.md), [findings](08-findings.md),
  [musl final report](10-final-report-musl.md), [glibc code](glibc-code.md).
- **Encrypted boot and recovery:** [refresh validation](11-refresh-validation.md),
  [own-key UKI/LUKS2](12-secureboot-luks.md), [off-device Btrfs backup](15-btrfs-offdevice-backup.md),
  [verified root](16-verified-root.md), [encrypted VM run record](22-secureboot-luks-validation.md).
- **Physical adaptation:** [host port](13-physical-host-port.md),
  [kernel candidates](14-kernel-candidates.md), [physical verified root](17-physical-verified-root-candidate.md),
  [service content audit](18-physical-service-content-audit.md),
  [host pre-sign audit](19-physical-service-presign-audit.md),
  [A/B release contract](20-physical-verity-ab-transaction.md),
  [boot trust and recovery](23-physical-boot-trust.md).
- **Evidence:** [validation ledger](21-validation-ledger.md) and `artifacts/`.
