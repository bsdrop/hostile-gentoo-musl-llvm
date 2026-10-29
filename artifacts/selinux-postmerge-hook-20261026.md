# SELinux labels after live Portage merges · 2026-10-26

An enforcing PAMD5B VM installed `sys-fs/btrfs-progs-7.3` and left two udev
rules with `portage_tmp_t`; udev logged denied `getattr` operations. The
guest verifier's old `find -context` pattern missed them. The corrected
verifier rejects a deliberately mislabeled rule, and restoring the rule to
`udev_rules_t` returns it to a passing state.

The global [Portage bashrc](../config/etc-portage/bashrc) now uses the
`post_pkg_postinst` phase hook. When SELinux is loaded on the live root, it
reads the installed package's VDB manifest, enumerates its files and
directories with `qlist`, and applies `restorecon` to existing paths. It
fails the merge if the manifest or relabel operation fails. It skips an
alternate Portage root and a disabled policy; the installer retains its
separate final `setfiles` pass. Empty `CONTENTS` files are valid for virtual
packages and are handled without relabel work. Gentoo documents the
[`post_pkg_postinst` hook](https://wiki.gentoo.org/wiki/Handbook:PPC/Portage/Advanced).

Evidence in the 2-vCPU PAMD4 guest:

- Before the fix, the updated verifier rejected a udev rule deliberately
  changed to `portage_tmp_t`.
- A direct hook test changed `/usr/include/btrfs` to `portage_tmp_t`; the
  hook restored its `usr_t` label. This caught an initial implementation
  error where `qlist`'s default output omitted package-owned directories.
- An actual `sys-fs/btrfs-progs-7.3` remerge invoked the hook. Its Portage
  phase log (`/var/log/portage/sys-fs:btrfs-progs-7.3:20261026-150301.log`)
  records the hook message and seven `Relabeled` entries, including shared
  library symlinks. `matchpathcon -V` passed for every recorded package
  file and directory afterward.
- `virtual/libiconv-0-r2` has an empty VDB `CONTENTS`; an actual remerge
  completed with the hook installed.
- The final `verify-guest.sh --hardware-candidate` run reported zero
  failures with SELinux Enforcing.

This hook corrects paths recorded for the merged package. It does not replace
a whole-system relabel after policy migrations or recover files created by
an unrelated service under the wrong context. The periodic security sweep
still performs a full persistent-filesystem relabel after an applied update.

## 2026-10-28 recheck of the older musl source image

An owner-only Btrfs reflink of the stopped 2026-10-25 musl qcow2 booted
`7.3.0-gentoo-strict` with musl 1.2.6, OpenRC and strict/Enforcing. The
original disk was not mounted for writing. Root entered `sysadm_t`, an actual
`desktop` SSH login entered `user_t`, audit reported `lost=0`, and the home
boundary check passed. The guest's **installed older** verifier returned
zero failures, but the **current repository** verifier rejected three
`sys-fs/lvm2` udev rules still labeled `portage_tmp_t`. The guest's
`/etc/portage/bashrc` predated the post-merge hook above.

After `restorecon` corrected those three rules, a wider scan found **899
additional** `portage_tmp_t` entries under `/etc`, `/usr` and `/opt`,
including an AsciiDoc Python `entry_points.txt`. The refreshed verifier now
fails on any such entry in those installed system paths. It failed on this
clone before relabeling. The command run in the guest was:

```sh
find /etc /usr /opt -xdev -context '*portage_tmp_t*' -print0 |
  xargs -0 -r restorecon
```

The count became zero. The then-current temporary-label verifier passed with zero failed checks
both before and after a further reboot; the labels persisted. The new boot's
raw audit log had zero denials targeting `portage_tmp_t`, versus udev and
`semanage` denials before relabeling. Six enforced AVCs from other SSH/OpenRC
and DHCP operations remained at the time of inspection; no broad allow rule
was added. The [plain-guest verifier](../scripts/verify-guest.sh) and
[encrypted-guest verifier](../scripts/verify-secure-guest.sh) were extended to
check the installed path set. Only the plain VM path was exercised live in this
first part of the follow-up; this does not claim a fresh full install.

### Separate encrypted VM recheck

A disposable reflink of the older encrypted qcow2 booted its own-key UKI
after the copied OVMF varstore passed the PK/KEK/db gate and the existing
test LUKS key was submitted over an unlogged private serial connection.
The running guest reported musl 1.2.6, strict/Enforcing, `sysadm_t`, audit
`lost=0`, and the widened `/etc`/`/usr`/`/opt` label check **passed without
relabeling**. The current secure-guest verifier failed one other check:
this old snapshot did not yet contain `/root/verify-home-boundary.sh`, which
the current [migration script](../scripts/migrate-to-luks.sh) installs.
The same current helper was copied into **only the disposable clone**, checked
against host SHA-256
`ce8c79c4bac0c3787343cd74600cdf90baaf2a759b084c7faf205e11149f78fc`,
and relabeled with `restorecon`. The complete current secure-guest verifier
then reported **zero failed checks**, including Secure Boot, LUKS2, strict
SELinux, installed-path labels and the single-user home boundary. An actual
`desktop` SSH session entered `user_u:user_r:user_t`, had a `0700` home and
could not read root's authorized-keys file. The raw boot audit log still
contained 21 enforced AVCs at inspection time, none
targeting `portage_tmp_t`; eight were `cryptsetup`'s denied self-`getsched`
requests. No allow rule was added. Neither original qcow2 was altered.

## Live ISO migration preflight

The migration's `--preflight` now reads saved `security.selinux` xattrs from
the stopped source ext4 root, mounted `ro,noload`, before any destination
write. It scans the installed `/etc`, `/usr` and `/opt` trees without following
symlinks or crossing filesystems; it rejects both `portage_tmp_t` and absent
labels in those trees. The source must also be configured for
strict/enforcing SELinux and carry the exact reviewed Portage post-merge hook
at `/etc/portage/bashrc`, owned by root with mode `0644`. The live ISO needs
Python 3 for this check. The booted source still needs the current full
verifier; this offline scan tests the temporary Portage label specifically.

In a 2-vCPU Gentoo 2026-05-31 live ISO VM, the historical musl source was
attached read-only as `/dev/vda` and a blank 60 GiB qcow2 as `/dev/vdb`.
`migrate-to-luks.sh --preflight` exited 1 on **902** installed
`portage_tmp_t` paths. A separate source reflink was relabeled, given the
reviewed hook, rebooted and checked with the current `verify-guest.sh
--final-kernel` (zero failures). With that clone attached read-only, the same
preflight scanned **269,189** installed entries, reported zero temporary and
zero missing labels, and exited 0. Replacing only the live ISO's shared
reviewed-hook input with a modified copy made preflight exit 1 on a digest
mismatch; the input was restored afterward. Neither test ran `--wipe`.
The destination's first and last MiB had the same SHA-256 before and after
both tests (`30e14955ebf1352266dc2ff8067e68104607e750abb9d3b36582b8af909fcb58`).
The temporary source mounts were gone after each run. Both trial qcow2 files
passed `qemu-img check` after VM shutdown; the disposable inputs were deleted.

## Current plain verifier and home-label negative trial

The plain install now places the same home-boundary helper used by the
encrypted guest beside `/root/verify-hostile.sh`. To check an older image
without trusting its installed scripts, the host runs the current pair through
`scripts/verify-current-plain-guest.sh --final-kernel` over pinned SSH. It
extracts them into a private `/run` directory and removes that directory when
the check exits.

A new 2-vCPU reflink of the unchanged historical musl source booted
`7.3.0-gentoo-strict`, strict/Enforcing and root `sysadm_t`. The current pair
failed **two** checks for its existing temporary Portage labels while the
home-boundary check passed. In that disposable clone, this command corrected
all 902 affected installed paths:

```sh
find /etc /usr /opt -xdev -context '*portage_tmp_t*' -print0 |
  xargs -0 -r restorecon
```

The count fell to zero and the then-current pair reported **zero** failed
checks. To exercise the new boundary gate, `/home/desktop` was deliberately
relabeled from `user_home_dir_t` to `default_t` while retaining mode `0700`.
The old DAC-mode check still passed, but the home-boundary check failed; a
`restorecon /home/desktop` restored the label and the full check passed again.
After a reboot, strict/Enforcing, audit `lost=0`, both label checks and the
then-current verifier still passed. The wrapper left no temporary files under
`/run`. The original qcow2 was never modified; the trial clone was shut down
and removed after `qemu-img check`.

## 2026-10-29 full installed-context sweep

The temporary-label gate above did not check other SELinux types. A new
2-vCPU reflink of the unchanged plain musl source booted strict/Enforcing with
audit `lost=0`. After `restorecon` corrected the known 902 `portage_tmp_t`
paths, the following complete comparison checked **269,189** installed paths:

```sh
find /etc /usr /opt -xdev -print0 |
  xargs -0 -n64 matchpathcon -V
```

There were **150** non-temporary mismatches: 145 under `/usr/lib/dracut`
(`lib_t` instead of policy `bin_t`), three generated kernel module index
files (`modules_object_t` instead of `modules_dep_t`), and `/etc/csh.env`
and `/etc/profile.env` (`etc_t` instead of `etc_runtime_t`). In the clone we
ran this version-specific repair:

```sh
restorecon -RF /etc/csh.env /etc/profile.env /usr/lib/dracut \
  /usr/lib/modules/7.3.0-gentoo-strict/modules.builtin \
  /usr/lib/modules/7.3.0-gentoo-strict/modules.builtin.modinfo \
  /usr/lib/modules/7.3.0-gentoo-strict/modules.order
```

A second complete pass found
**zero** mismatches. The plain verifier now checks both the explicit
`portage_tmp_t` condition and the expected context of every installed path.
A deliberate `chcon -t etc_t /etc/profile.env` made the current verifier
fail exactly that full-context check; `restorecon` restored it. After reboot,
strict/Enforcing, audit `lost=0`, the home check and the full current verifier
all passed with zero failures. No local allow rule was added.

The separate own-key Secure Boot/LUKS2 image was also booted from a disposable
reflink using two host-bound vCPUs. It reported strict/Enforcing and audit
`lost=0`; the complete comparison of **267,795** installed paths had **zero**
mismatches without relabeling. The current secure verifier passed all checks.
Its historical installed home helper was absent, so
`scripts/verify-current-secure-guest.sh` transported the current verifier and
helper through pinned SSH to private guest `/run`; the full check still
passed without installing the helper persistently, and the temporary files
were removed. The originals were not modified. These counts describe the
recorded images, not a fresh install on a later Gentoo tree.

## 2026-10-29 source reconciliation helper

The [source helper](../scripts/reconcile-installed-selinux-labels.sh) now
checks the loaded strict/enforcing policy, rejects `portage_tmp_t`, and
compares every installed path under `/etc`, `/usr` and `/opt` with
`matchpathcon -V`. Its `--apply` mode runs `restorecon -RF` on those roots
before checking. The LUKS source-preparation script calls that mode after
kernel installation and GRUB refresh, before declaring the source ready.

On another 2-vCPU reflink of the same historical plain source, the exact
current helper was streamed over pinned SSH. These were the commands from
the host repository root:

```sh
scripts/gssh 'bash -s -- --check' < scripts/reconcile-installed-selinux-labels.sh
scripts/gssh 'bash -s -- --apply' < scripts/reconcile-installed-selinux-labels.sh
```

The first command exited 1 and named `/etc/init.d/dmcrypt` as a path still
labeled `portage_tmp_t`. The second exited 0, cleared all 902 temporary
labels and the 150 other mismatches recorded above, and reported that the
installed roots matched strict policy. A subsequent `--check` and the
current plain-guest verifier both passed with zero failed checks. After
deliberately changing `/etc/profile.env` to the wrong non-temporary `etc_t`,
`--check` exited 1 and named its expected `etc_runtime_t`; `--apply`
restored it. Reboot preserved strict/Enforcing, audit `lost=0`, and a
zero-failure current verifier result.

We also tried `prepare-luks-source.sh --finalize-installed` in that clone.
It stopped at its existing kernel-config gate (`CONFIG_NF_TABLES=y` missing
from this historical build), before the new final relabel call. The
standalone helper's live result **does not** prove that complete kernel
finalization succeeded. No kernel rebuild or LUKS migration was run in this
trial. The original source disk remained unchanged.

## 2026-10-29 common source boot preflight

The 2026-05-31 Gentoo minimal ISO's squashfs inventory had no
`matchpathcon`, `setfiles`, `restorecon`, or `libselinux` entry. The migration
preflight therefore keeps its offline label check to saved xattrs and does
not run source-owned executables in a chroot. It now also requires saved
strict policy files, `dracut` and `cryptsetup` within the source root, and a
matching strict kernel on the source ESP for **both** ext4 and Btrfs targets.
The trusted repository [`verify-bzimage-config.py`](../scripts/verify-bzimage-config.py)
extracts the kernel's embedded release and config and compares them with the
separate ESP config before any destination write.
The tested image was a gzip-compressed x86 bzImage; the verifier rejects
unsupported compression formats.

For the positive 2-vCPU live ISO trial, a reflink of the historical plain
source was reconciled with the strict policy, given the reviewed post-merge
hook, rebooted, and passed the current plain verifier with zero failures.
It was attached read-only as `/dev/vda`; a blank 60 GiB qcow2 was `/dev/vdb`.
`--preflight` scanned **269,189** installed paths with zero temporary and
zero missing labels, verified embedded Kconfig SHA-256
`aea455acb0b323892d2e6a7dec89c8dec53570f43326fbc56453d69ab78e106b`,
and exited 0. The source-probe mounts were removed.

In a separate derivative clone, changing the saved ESP config to remove
`CONFIG_DM_CRYPT=y` made the same ext4 preflight exit 1 before destination
writes. Restoring that required line but appending one extra comment to the
saved config also exited 1: the trusted bzImage verifier reported that its
embedded config differed. The original kernel binary was not changed.
The destination's first and last MiB retained SHA-256
`30e14955ebf1352266dc2ff8067e68104607e750abb9d3b36582b8af909fcb58`
through the positive and both negative runs. None ran `--wipe`. This proves
the common preflight rejects these saved-file defects; it does not replace
the earlier running-source check or prove a new encrypted boot.

After changing the offline auditor to stream directory entries and retain
only eight example paths per error type, a separate 2-vCPU live ISO read-only
recheck of the unchanged historical source still found **902**
`portage_tmp_t` paths and exited 1. It printed the first eight paths,
including relative path `etc/init.d/dmcrypt`; the temporary root mount was removed and
the disposable target image passed `qemu-img check`. The live ISO runtime
and output were deleted after the result was recorded. The previously
recorded clean-source preflight used the earlier traversal implementation;
the refactor's clean-result path was covered by the focused host tests.

## 2026-10-29 retirement of `qa_local`

The historical [`qa_local` module](qa-local-legacy-20261025.te) contains
`udev_t` and `systemd_tmpfiles_t` access to `portage_tmp_t` objects. Those
grants would mask the installed-label defects found above. The file was
moved out of `config/selinux/`, so a new live install no longer copies it into
`/root/selinux-setup`. `setup-enforcing.sh` no longer accepts the option that
loaded it; a call with `--load-reviewed-local-policy` exited 2 during argument
parsing, before guest state checks or writes. Both current final verifiers now
require that `qa_local` be absent from the strict policy store.

A 2-vCPU disposable reflink of the historical plain source booted
strict/Enforcing. `semodule -s strict -l` did not list `qa_local`. After
reconciling that clone's known installed-label drift, the current full plain
verifier passed with zero failures, including the new module-absence check.
The VM was shut down and deleted; the original image was not modified. A
separate own-key Secure Boot/LUKS2 clone booted strict/Enforcing, and the
current secure verifier also passed with zero failures, including the
`qa_local` absence check. Its clone was shut down and deleted after
`qemu-img check`; the encrypted original was not modified.

## 2026-10-29 root key label boundary

In a 2-vCPU disposable reflink of the historical plain musl VM, a full
`matchpathcon -V` pass over `/root`, `/home` and `/var/log/audit` checked
**188** paths and found zero mismatches. The root SSH login's `/root` and
`.ssh` directories were root-owned `0700`; its `authorized_keys` was
root-owned `0600` and labeled `sysadm_u:object_r:ssh_home_t`. The home
boundary helper now checks the ownership, modes and policy contexts of
these three root key paths too.

The current helper passed on the clone. Deliberately changing only
`/root/.ssh/authorized_keys` to `default_t` made it exit 1. The same
already-open SSH session restored the label, and a new root SSH connection
verified all three paths again. After correcting the historical installed
label drift in the clone, the current complete plain verifier reported zero
failed checks. A separate own-key Secure Boot/LUKS2 clone booted
strict/Enforcing with audit `lost=0`; it had the same root key ownership,
modes and expected labels, and the current complete secure verifier also
reported zero failures. Both clones were shut down and deleted; neither
original source image was modified.

## 2026-10-29 WirePlumber config type

The earlier `desktop_runtime.te` contained
`allow wireplumber_t etc_t:file map;`. SELinux grants that permission by
type, so the rule covered every readable `etc_t` file, while the observed
need was WirePlumber's `/etc/wireplumber/*.conf` audio profile. A 2-vCPU
strict/Enforcing musl VM clone initially had that profile labeled `etc_t`.
A confined `user_u:user_r:user_t` desktop SSH session started PipeWire and
WirePlumber (`wireplumber_t`) and showed two HDA analog stereo sinks.

In that clone we replaced the old map rule with a new
`gentooshit_wireplumber_conf_t` grant and mapped only
`/etc/wireplumber(/.*)?[.]conf` to it. The first candidate gave the new type
only `file_type`; `sysadm_t` then received a `getattr` denial on the file.
The corrected module also gives it the existing `etc_t` attributes
`configfile`, `non_auth_file_type`, and `non_security_file_type`, preserving
ordinary configuration access. After installation, `sesearch` found **zero**
`wireplumber_t` map rules for `etc_t` and **one** for the dedicated type.
The file was root-owned `0644` and `matchpathcon -V` accepted its new label.
The confined audio probe still found both HDA sinks and no new AVC targeting
the dedicated type in that probe's raw-audit interval.

The repository [installer](../config/selinux/install-desktop-runtime.sh)
successfully repeated the update from a restored old policy and `etc_t`
label, and passed again when rerun. A deliberately conflicting local
file-context mapping made it fail before replacing the policy. After a
reboot, strict/Enforcing, audit `lost=0`, the current plain verifier and
confined HDA audio probe passed.

A separate own-key Secure Boot/LUKS2 clone initially failed exactly the new
WirePlumber scope check in the current secure verifier. Applying the same
installer made the full verifier pass with zero failures. After reboot and
private serial LUKS unlock, strict/Enforcing, audit `lost=0`, the dedicated
label, the full verifier and two HDA sinks still passed; the raw-audit
interval again had no denial targeting the new type. Both disposable images
were shut down and deleted after `qemu-img check`; original plain and
encrypted images remain at the earlier policy. A new full install, package
remerge and physical audio device were not tested in this trial.

## 2026-10-29 WirePlumber label-check follow-up

A later 2-vCPU clone of the unchanged plain source booted strict/Enforcing.
Its WirePlumber profile began as `etc_t`. The first revision of the new
all-configuration check incorrectly required a four-field SELinux context;
this strict policy's `stat -c %C` returned the valid three-field
`system_u:object_r:gentooshit_wireplumber_conf_t`. After the check accepted
either a three-field context or one with a range, two installer runs passed.

We then added a newer overlapping local file-context rule for
`/etc/wireplumber/wireplumber.conf.d/.*` with type `etc_t`. `restorecon`
made the profile `etc_t`; the installer rejected it with exit 123 instead
of reporting success. Removing that rule and rerunning the installer restored
the dedicated type. A `.conf` symlink also caused exit 123; after removing
it, the installer passed again. The installed-path labels on this historical
clone were reconciled separately, and after reboot the current plain verifier
with `--final-kernel` reported **0 checks failed**, including the dedicated
WirePlumber scope gate. The guest remained strict/Enforcing with audit
`enabled=1`, `lost=0`. The clone shut down normally, passed `qemu-img check`
and was deleted. The canonical source image was not modified. This trial
did not rerun the fresh permissive-to-enforcing transition or test a
different Gentoo package tree.

## 2026-10-29 strict transition replay

We reflinked the unchanged historical plain QCOW2, applied its
`strict-permissive-20261025` internal snapshot **only in the clone**, and
paired it with the matching saved OVMF varstore. The 2-vCPU guest booted
strict/Permissive with audit enabled and `lost=0`. Its old
`/root/selinux-setup` still contained `qa_local.te`, but the loaded strict
policy did not contain that module. We copied only the current seven
`config/selinux/` files into a separate root-owned directory and ran its
`setup-enforcing.sh`. It stopped before step 1 because the old snapshot lacked
`/etc/tmpfiles.d/gentooshit-user-runtime.conf`. The current installer writes
that file from `config/tmpfiles-user-runtime.conf.in`; we generated it with
the clone's actual desktop UID `1000` and retried. The current transition
helper completed all six steps, including the dedicated WirePlumber type.

After reboot, the guest reported strict/Enforcing, root
`sysadm_u:sysadm_r:sysadm_t`, audit enabled with `lost=0`, and the
WirePlumber profile labeled `gentooshit_wireplumber_conf_t`. The current
repository plain verifier reported **0 checks failed**. A separate
`desktop` SSH login entered `user_u:user_r:user_t`; PipeWire and
`wireplumber_t` found two Built-in Audio Analog Stereo sinks. The raw audit
log had zero denials targeting the new config type during that probe.

We then shut down the clone, reapplied the same strict/Permissive snapshot,
and tested the new pre-enforcement legacy-module guard. An owner-only
temporary `semodule` wrapper appended `qa_local` to the module **listing**;
the historical module itself was never loaded. The current helper exited 1
before relabeling or changing `/etc/selinux/config`; the config remained
permissive and the real module store lacked `qa_local` and `desktop_runtime`.
After removing the wrapper, the same current helper completed. Reboot again
reached strict/Enforcing with `sysadm_t`, audit `lost=0`, and the full current
plain verifier reported **0 checks failed**. The clone shut down normally;
`qemu-img check` passed before the reset, and the final image was checked
before deletion. The canonical source image was unchanged. This is a replay
from a 2026-10-25 package tree, not a fresh install on a newer tree.

## 2026-10-29 targeted-to-strict replay

Another disposable reflink of the unchanged plain QCOW2 applied its
`pre-strict-20261025` snapshot and matching OVMF varstore. The guest booted
targeted/Permissive with audit `lost=0`. We copied only the current
`config/selinux/` files to a root-owned directory; the old snapshot's
`qa_local.te` source stayed outside it and was not loaded. A temporary
`semodule` wrapper that appended `qa_local` to the **listing only** made the
current `stage-strict.sh` exit 1 before changing labels or boot configuration.
Without the wrapper, the helper staged strict, and reboot reached
strict/Permissive. The desktop login entered `user_t`, but `/run/user/1000`
was `var_run_t`: this old snapshot had no current runtime tmpfiles rule.
After generating that rule from the repo template, the current enforcing
helper and another reboot yielded strict/Enforcing. The current full plain
verifier reported **0 checks failed**; a confined `wireplumber_t` session
found two HDA analog sinks, audit `lost=0`, and the raw audit log had no
denial targeting the dedicated WirePlumber config type during that probe.

The first strict/Permissive boot exposed a preflight gap. We added the same
runtime-rule check to `stage-strict.sh`, requiring a real root-owned file
without group/other write bits, containing the expected UID-specific `d`
and `z` entries. We also tightened `setup-enforcing.sh` to reject a linked or
writable rule. The clone was powered off and reset to the same pre-strict
snapshot. This updated stage helper rejected the missing rule (exit 1) and,
after the template was installed with mode `0666`, rejected that writable
rule (exit 1); `/etc/selinux/config` remained targeted/Permissive in both
negative trials. With the UID-1000 template installed root-owned `0644`,
stage completed. After reboot, strict/Permissive was active with
`/run/user` as `user_runtime_root_t` mode `0755` and `/run/user/1000` as
`user_runtime_t` mode `0700` owned by desktop. The current enforcing helper
completed; the next reboot reached strict/Enforcing, root `sysadm_t`, audit
`lost=0`, and the full current plain verifier again reported **0 checks
failed**. The disposable image passed `qemu-img check` before the reset and
after its final shutdown, then was deleted. The canonical source was not
modified. This exercise still uses the 2026-10-25 package tree; it is not
a fresh download, build or install of a newer tree.

## 2026-10-29 initial-install resume boundary

The initial installer previously accepted `--resume` on an already
strict/Enforcing disk and would later rewrite its SELinux config to
targeted/Permissive. It also activated the disk's swap before any on-disk
SELinux state check. The current installer first mounts the existing ext4
root `ro,noload`, checks its small regular `/etc/selinux/config`, unmounts,
then checks again after the normal mount and **before** swap activation.
Its SELinux-state check accepts an absent config or targeted with disabled
or permissive mode; it rejects strict, enforcing, other policy names,
duplicate or malformed assignments, and linked paths. Resume also requires
the private in-progress marker described below.

For an integration trial, we reflinked the unchanged completed plain QCOW2
into a private 2-vCPU Gentoo minimal-live-ISO VM, with host QEMU threads on
cores 10 and 11. Its scoped read-only 9p share contained the revised
`install.sh` and state guard. The guest saw `/dev/vda` as a 60 GiB disk with
vfat ESP, swap and ext4 root. Running
`timeout 20s bash /mnt/hostshare/scripts/install.sh --disk /dev/vda --resume`
reported `Refusing initial-install --resume over SELinux strict/enforcing`
and exited **1**, not the timeout code. `swapon --show=NAME` was empty both
before and after; `findmnt -n /mnt/gentoo` found no remaining target mount.
No `--wipe`, package merge or installer chroot step ran. Focused host tests
also accepted incomplete targeted states and rejected strict/enforcing,
ambiguous or linked fixtures. The live trial covers the rejection path on
this ext4 clone; no interrupted-install positive path was run in the ISO.
After this first trial, the guard additionally required a real `/etc`
directory; the second live trial below used that final check.

## 2026-10-29 initial-install completion marker

The state guard above still allowed `--resume` on an already completed
targeted/Permissive disk. That would rerun the initial installer, including
root password and authorized-key setup. The `@world` completion digest is
insufficient to distinguish this case: the installer can fail later while
staging PAM, policy or relabeling and still need a safe resume.

The installer now writes a root-only `0600`
`/var/lib/gentooshit-install/initial-install-in-progress` marker after a
successful stage3 extraction and removes it after the final targeted-policy
relabel. The resume guard requires that exact marker in a private `0700`
directory as well as a pre-transition SELinux state. Both checks run before
swap activation; a missing or changed marker fails before package operations.
Focused host fixtures accepted an incomplete targeted/Permissive state with
the marker and rejected the same state without it, a writable marker, and a
changed marker value. The source/launcher gate checks that the helper is
shipped, called on both mounts, and that creation and removal stay in the
reviewed order.

A second 2-vCPU minimal-live-ISO trial used a reflink of the plain disk's
`pre-strict-20261025` snapshot. The mounted root had exactly
`SELINUX=permissive`, `SELINUXTYPE=targeted` and no marker. The guest's
read-only 9p share had the final installer and guard, each matching the host
SHA-256. `timeout 20s ... install.sh --disk /dev/vda --resume` exited **1**
with the missing-marker diagnostic, rather than reaching the timeout.
Swap was empty before and after, and the target mount was absent afterward.
The live ISO and serial bridge exited 0; clone and canonical images passed
`qemu-img check`, and the disposable runtime was deleted. The marker's
positive creation and full interrupted-install resume still require a new
installation trial; neither ran in this record.
