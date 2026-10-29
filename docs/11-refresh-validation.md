# 11 · Refresh validation (2026-10-25–26)

This page separates checks performed against the 2026-10-24 Gentoo tree from the earlier completed
musl and glibc experiments. It records what the refreshed scripts have actually reached.
It is a dated evidence log. The [VM command sequence](09-reproduce.md)
contains the commands; the [experiment map](00-overview.md) summarizes the
current validation boundary.

| Refreshed stage | Observed state through 2026-10-26 |
| --- | --- |
| New disposable ISO and stage3 install | Booted; partitioning, signed tree sync, base packages, GRUB, and initial kernel install completed |
| Wayland, PipeWire, sway, foot | Disk-booted desktop login, Sway headless output, foot launch, PipeWire ALSA device, and session cleanup passed after adding swaybg and wmenu |
| Full-LTO-configured `@world` rebuild | Completed 471/471 with Portage's successful exit at 22:48 UTC; target reconciliation completed |
| Plain disk boot and strict SELinux | Targeted/permissive, strict/permissive and strict/enforcing boots passed; the final `7.3.0-gentoo-strict` kernel, confined desktop and HDA sink passed after reboot |
| Own-key Secure Boot and LUKS Gentoo boot | Real signed Gentoo UKI booted twice from LUKS2; Secure Boot, strict/enforcing SELinux, encrypted swap, SSH, and confined headless desktop passed after reboot |
| Physical Intel/AMD/NVIDIA host | One AMD host inventoried and kernel-config candidates checked; no physical installation |

**2026-10-28 follow-up:** The historical plain qcow2 still had three LVM2
udev rules and 899 additional installed paths labeled `portage_tmp_t`. Its
installed older verifier had passed; the then-current repository verifier rejected
the labels. A disposable clone passed after targeted relabeling and reboot.
The separate older encrypted snapshot had no such temporary labels but lacked
the newer home-boundary helper; the then-current complete secure-guest gate passed
after that helper was copied into a disposable clone. The original images
remain unchanged. See the [follow-up record](../artifacts/selinux-postmerge-hook-20261026.md#2026-10-28-recheck-of-the-older-musl-source-image).

**2026-10-29 full-context follow-up:** The temporary-label-only check above
did not establish that every installed path had its policy context. A new
`matchpathcon -V` pass over `/etc`, `/usr` and `/opt` found 150 other mismatches
in the older plain source after the 902 temporary labels were corrected.
They were relabeled in a disposable clone and the expanded verifier passed
after reboot. The older encrypted image had zero installed-path mismatches.
See the [full-context record](../artifacts/selinux-postmerge-hook-20261026.md#2026-10-29-full-installed-context-sweep).

The installed-disk and migration QEMUs were limited to host logical CPUs 4 and 5, which
map to different physical cores. It has two guest vCPUs and nice level 10.
The earlier live VM's affinity change did not restart its active `@world` build.

## Fresh disposable guest

The test used the repository's 2026-05-31 minimal ISO and 2026-06-14 musl/LLVM stage3 in a new 60 GiB
qcow2, with 4 vCPU and 8 GiB RAM. The test disk and runtime files are under the ignored
`qemu-run/validation-20261025/` directory. This VM is separate from the historical images.

Verified in the live guest:

- The ISO boots through `scripts/launch-vm.sh` to a serial root shell, and `scripts/vmctl.py` forwards
  repeated FIFO writes to that shell.
- The read-only 9p share mounts at `/mnt/hostshare`; the stage3 and repository config are visible.
- `--preflight` recognizes the 60 GiB `/dev/vda`. `--wipe` rejects a nonexistent `/dev/sda`, and
  `--resume` rejects the disk while its root partition is mounted.
- Disk partitioning, formatting, stage3 unpack, and signed `emerge-webrsync` completed. The installer
  then reached the boot package dependency calculation.
- `scripts/gssh` connected to the live guest using a disposable SSH key and recorded its host key.
- After stopping the boot package merge, `--resume` passed the existing-partition checks, preserved a
  marker file on the root filesystem, synced the tree, and reached dependency calculation again. The
  resume check was intentionally stopped after 20 seconds. Guest `poweroff` shut QEMU down cleanly;
  the serial bridge also exited and removed its FIFO.

A second 20 GiB guest tested the revised scoped 9p launcher before the
installer minimum was raised to 40 GiB based on the full-LTO build's observed
disk use. The guest saw exactly `authorized_keys`,
`config/`, `scripts/`, and the stage3 at the share root; `qemu-run/` was absent. Its installer
`--preflight` succeeded. After guest `poweroff`, the launcher removed the temporary share and the
serial bridge removed its FIFO. The disposable second disk was removed after this check.

The host runtime initially had ordinary `755` directory and `644` disk/firmware permissions. Because
the qcow2 contains guest password hashes and SSH host keys, this exposed its contents to other host
accounts. The current runtime directories were changed to `700` and the validation disk and firmware
to `600`. Both launchers, the SSH wrapper, and the serial bridge now set a private umask, require ownership of their runtime directory, make
it mode `700`, and hold a per-runtime lock so two launches cannot use that runtime concurrently.
Local tests confirmed `700`/`600` creation and rejection while that lock is held.
A separate serial-socket test confirmed that the bridge repairs an existing `755` runtime to `700`,
creates its log mode `600`, forwards bytes, and removes its FIFO after disconnect.
The new read-only GitHub Actions workflow pins `actions/checkout` to a reviewed commit and runs
`scripts/check-repo.py` on pushes and pull requests. Its YAML parsed locally and the check passed;
no hosted workflow run is claimed here.

## Current tree dependency result

With global `FEATURES=test`, the boot-tooling emerge asks for `x11-base/xorg-server[xvfb]` through
`libxkbcommon[test]` and `xkeyboard-config[test]`. It also reports Perl virtual package slot
conflicts. This reproduces the general test-induced X11 problem described in
[F2](08-findings.md), now on a newer tree.

With command-scoped `FEATURES=-test`, the pretend plan has 99 packages and no `xorg-server` entry.
Portage still warns that several Perl virtual package updates are skipped because of a slot conflict.
The real boot-tooling merge completed 11 of 99 packages before it was interrupted deliberately; this
is **partial validation**, not
a successful reinstall. Kernel boot, Wayland, full LTO rebuild, and SELinux enforcing remain unverified
on this fresh tree. The historical results in [README.md](../README.md#status) remain the source for
those earlier successful states.

## Continued install and patch drift

The same 60 GiB disk was resumed in an 8 vCPU, 16 GiB VM. The first full boot-tooling merge reached
`sys-libs/libselinux-3.11-r1` and failed during `src_prepare`: the old 3.10 musl patch could no
longer apply. Inspecting the 3.11 source archive showed `struct stat` and `lstat` already present.
The patch was moved to `config/experiments/legacy-patches/` and removed from the installed Portage
tree. The guest was powered off cleanly and relaunched through the new scoped read-only 9p share;
`--preflight` passed and `--resume` preserved the disk. The 3.11 `libselinux` package then built and
merged successfully. The rest of the installation is still running; results below this point must
not be treated as verified until the fresh disk boots and its checks pass.

The original June media remain locally pinned by SHA-256. Their signed sidecar files were no longer
available at the official autobuild paths checked on 2026-10-25, so this refresh does not claim to
have re-established those old downloads' release authenticity. The reproduction instructions require
signed checksum verification for any newly downloaded media.

## Verified continuation at 04:24 UTC

The second run completed all 34 remaining boot packages, including `grub-2.16-r1`. The guest built
`gentoo-sources-7.3.0` with Clang ThinLTO and KCFI. Its generated `.config` has built-in virtio
block, GPU and input, evdev, framebuffer console, ext4, and SELinux. The kernel was installed as
`/boot/vmlinuz-7.3.0-gentoo`; `grub-install` reported success and `grub-mkconfig` found that image.
The Intel i915 driver was also built in by `defconfig`; the repository fragment now disables it for
the next rebuild. A separate configuration merge against that same 7.3.0 source confirmed
`CONFIG_DRM_I915` unset, with virtio GPU, HDA Intel and generic codecs, Clang ThinLTO, and KCFI all
built in or enabled as requested. Rebuilding and booting that revised kernel remain pending.

OpenSSH and dhcpcd merged. The OpenSSH postinst caused SSH on host port 2225 to switch from the live
ISO root to the target chroot, with a different host key. The new key was recorded separately and
the target root was confirmed as `/dev/vda3`. The six SELinux userland packages and twelve
SELinux-integrated base packages merged, including `coreutils-9.12` without the historical sandbox
`fscreate` failure. The installer finished its offline `setfiles` relabel and started the 55-package
Wayland/PipeWire/sway/foot stage. That stage and the subsequent full `@world` rebuild are still in
progress. Disk boot, audio, user session, and enforcing remain unverified on this refreshed image.
The target's `sshd -T` confirms password and keyboard-interactive login disabled, root restricted to
public keys, and agent/X11 forwarding disabled. Its output capitalizes option names on this version,
so the verifier now compares those lines without case sensitivity.

At 06:19 UTC the refreshed Wayland/PipeWire/sway stage completed all 55 packages, including
`llvm-core-22.1.8` built under full LTO, `mesa-26.2.5-r1`, `pipewire-1.6.9-r1`, `foot-1.28.0`,
and `sway-1.12-r1`. The `libLLVM.so` full-LTO link alone used roughly 32 minutes of active CPU
time; the guest stayed clear of OOM and disk exhaustion. The following emptytree `@world` plan
contains **471 packages** (121 upgrades, 33 new, 15 new slots, 302 reinstalls), so this completed
Wayland stage is still not a completed fresh reinstall. The running installer snapshot predates
the added `pam_xdg`, `gentoolkit`, `sound-server pipewire-alsa` flags, desktop account, and final
relabel; those changes must be reconciled after the world rebuild.

The refreshed Wayland dependency set installed `libXau` and `libXdmcp`, while no Xorg or XWayland
server package appeared in the installation plan or package database at this point. The project
therefore states the precise target as **no Xorg/XWayland server**; it does not claim zero X protocol
libraries. The final verifier checks both server packages after the world rebuild.

The installed SELinux policy stores include `targeted`, `strict`, `mcs`, and `mls`. The current
`targeted` store originally mapped `__default__` to `unconfined_u`; `strict` already maps ordinary
logins to `user_u`. The target's `targeted` default was changed to `user_u`, its login definitions now
specify `UMASK 077` and `HOME_MODE 0700`, and the common PAM stack now applies a `0077` session umask
with `nousergroups`. These changes are installed on the running target but have not yet been tested
from a disk-booted session. A new SSH login to the target chroot reported umask `0077`; the live ISO
kernel still reports SELinux disabled, so this does not validate enforcement. A `stage-strict.sh`
helper was added for a later permissive strict-policy
trial; strict boot, desktop behavior, and enforcing remain unverified.
The current running installer snapshot predates the final post-build relabel added to the repository
script, so the target needs that relabel manually before disk boot.
The repository also has a separate final kernel fragment to remove `selinux=0` support and the
runtime permissive toggle after strict/enforcing succeeds. Its `-strict` release and the
`--final-kernel` verifier checks have not yet been built or booted.
The enforcing helper's root-mapping step was corrected to add or modify the login record without
forcing an MCS range onto non-MCS policy stores. Both targeted and strict stores were then tested:
`__default__` maps to `user_u` and root maps to `sysadm_u` in each. This is an offline policy-store
check while the live ISO kernel has SELinux disabled; actual SSH domain transition still needs a disk
boot.

At 07:07 UTC, the 471-package rebuild had passed 182 packages without a build failure. A policy
store audit found that `sec-policy/selinux-wayland` had merged, but `semodule -l` did not list
`wayland` in any policy store. Its post-install log shows a CIL resolution failure at the
`user_fonts_t` requirement. The type is defined by the `xserver` **policy module** in Gentoo
refpolicy; the `selinux-wayland` ebuild does not depend on that module. The repository installer
now installs `sec-policy/selinux-xserver` before `selinux-wayland` and asserts both policies loaded
in targeted and strict stores. This policy-only dependency does not install an Xorg server. The
running snapshot predates this fix and must install `selinux-xserver`, then retry loading
`wayland.pp` after the world rebuild; success has not yet been measured.

By 07:32 UTC, 243 of 471 packages in the emptytree rebuild had completed, including OpenSSL
3.6.5. Python 3.14.9 was actively linking; guest RAM and disk remained healthy. The OpenSSL
ebuild calls `filter-lto`, so its compile commands omit `-flto` even though the global
configuration requests full LTO. [06-full-lto.md](06-full-lto.md) now states that scope
explicitly. The running snapshot's PipeWire package metadata also confirms it lacks the
`sound-server` and `pipewire-alsa` flags added to the repository; it needs a remerge with the
updated `package.use` after the world rebuild.

At 08:07 UTC the same emptytree run had completed 319/471 packages without a recorded emerge
failure, including both Python 3.14.9_p1 and a new Python 3.15.1 slot, GLib 2.88.3, audit 4.2.1,
libinput 1.32.0, and sandbox 2.51. Several LTO links held the top-level counter steady for
minutes while actively using CPU; guest RAM stayed above 14 GiB available and swap was unused.
The disk still had roughly 36–37 GiB free. The remainder, first installed-disk boot, and strict
SELinux remain pending.

At 08:23 UTC the run reached 343/471. SPIR-V Tools 1.4.363.0 and wlroots 0.20.2
completed, and the emptytree plan started rebuilding LLVM 22.1.8 again. Its first
full-LTO build completed in the earlier Wayland stage; the second build is still in
progress and may include another long link. No second LLVM success is claimed yet.

At 09:20 UTC the user limited CPU use because this host also runs server workloads.
The running QEMU process and all its threads were pinned to one host logical CPU and
reniced to 10 without stopping the VM. `pidstat` measured about 94% host CPU for
that VM afterward, down from roughly 300% before the change. The LLVM build was
still progressing at Ninja 2741/3921. The remaining wall time will be much longer;
these limits apply to this live validation run and do not imply a build failure.
At 09:31 UTC, Ninja reached 2797/3921 with no error, and `pidstat` measured 98.5%
CPU for the QEMU process. The guest had about 14 GiB available memory and 34 GiB
free on its root filesystem. A separate temporary cgroup experiment was stopped;
the running VM remained in its original scope with the tested affinity and nice
settings. Future launcher defaults were reduced to 2 vCPU, with two make jobs,
one concurrent Portage job, and two kernel make jobs; this does not change the
configuration of the already running installer snapshot.

The host-side UKI export gate now compares the entire kernel command line with
`config/secure-boot.cmdline.template`, allowing only the actual LUKS and root UUIDs
to differ. A disposable signed fixture passed with the exact template, while a
fixture with `debugfs=on` instead of `debugfs=off` was rejected before signing.
This is a host signing check, not a Gentoo encrypted boot result.

The SSH wrapper now requires an Ed25519 host key pinned from the guest's separate
serial-console fingerprint. A new pinning helper was exercised against the live
target chroot on port 2225: first pin, repeated pin, and a key-only SSH command
all succeeded; an incorrect fingerprint was rejected. This is transport
authentication for operator access, not evidence that strict SELinux has booted.
An existing known-host entry for a different disposable Ed25519 key was also
rejected instead of silently replaced.
The SSH wrapper also refused the same guest when its private runtime had no pin.
The secure UKI path now requires `CONFIG_CMDLINE=""` in the kernel config so an
embedded built-in command line cannot displace the signed `.cmdline`. A positive
dummy UKI fixture and a fixture with that config line removed exercised the
host-side signing gate; no Gentoo encrypted-guest boot is claimed from them.

At 10:48 UTC the second LLVM rebuild had reached Ninja 3510/3921, still within
the single-host-CPU cap. `@world` remained at 343/471 while that one package
compiled. The guest had roughly 14 GiB memory available and 34 GiB free on its
root filesystem at the last resource check; no build failure was observed.
By 10:58 UTC Ninja reached 3594/3921. A concurrent `ld.lld` process was linking
`libLLVM.so.22.1+libcxx` and had been active for about 15 minutes; the guest
still had about 7 GiB available memory with only 181 MiB of swap in use. This
explains slower per-step progress without implying a stalled build.
At 11:08 UTC the same link process was still active after about 26 minutes,
while Ninja had advanced to 3709/3921; guest available memory had recovered to
about 9.8 GiB and swap use remained 181 MiB. The result of the link is still
pending.
At 11:29 UTC Ninja stood at 3826/3921 while several full-LTO links remained
active. The main `libLLVM.so` linker had accumulated over nine minutes of CPU
time; a second executable linker had accumulated over four minutes. Guest
available memory was about 6 GiB and swap use still 181 MiB. Host `pidstat`
measured the QEMU process at 99% of one logical CPU under the user-requested
CPU cap. The current repository configuration was staged under
`/root/repo-refresh-20261025/` in the target chroot for later reconciliation;
its installer and kernel-fragment SHA-256 hashes matched the host copies. The
running Portage configuration was not altered mid-build. Full `@world`, disk
boot, and strict/encrypted validation remain pending.

The read-only physical-host preflight now checks the cumulative x86-64-v3
feature flags on every reported logical CPU. It found the listed flags on all
12 logical CPUs of the inspected AMD host; this remains only a flag hint, not
an XCR0 or physical Gentoo boot test.

At 11:56 UTC the second LLVM 22.1.8 full-LTO build reached Ninja 3921/3921,
installed and merged successfully. The top-level `@world` counter advanced to
344/471 and started `llvm-runtimes/openmp-23.1.4`; guest available memory
returned to about 14 GiB. This establishes success for that package, not for
the remaining world rebuild or a booted disk.
By 13:04 UTC `@world` had reached 400/471 with no recorded package failure.
The run had rebuilt PipeWire 1.6.9-r1, GnuTLS 3.8.13, and the SELinux 3.11
`libsepol`, `libselinux`, `libsemanage`, `setools`, and `checkpolicy` components.
The current target still lacks the `xserver` and `wayland` policy modules in
both targeted and strict stores; the running installer snapshot predates the
policy dependency fix. The remaining plan includes LLVM 23.1.4 and Clang
23.1.4, so completion time remains uncertain under the one-core cap.

By 13:28 UTC the world rebuild reached 421/471 and was compiling CMake 4.3.5.
Its pambase update had left `/etc/pam.d/._cfg0000_system-login`: the new
template contains `pam_selinux.so close`, `pam_selinux.so multiple open`, and
`pam_xdg`, while the active older `system-login` lacked the SELinux hooks.
`scripts/reconcile-pam.sh` was added after this finding and wired into the
repository installer after `@world`. A disposable `/run` fixture using the
guest's actual active and queued PAM files passed the merge and a repeated
idempotent run; the previous file matched the saved backup, the queued update
was consumed, and the resulting stack had the SELinux hooks plus `0077`
umask. A fixture with only the older active file was rejected without changing
it. The helper now also checks that the SELinux hooks precede the private
umask, `pam_xdg`, and `pam_openrc`; the real queued template passed that order
check. The active target PAM file has **not** yet been replaced while Portage
runs; apply this correction after world completes, then relabel and boot-test.
Other currently queued updates for `inittab`, `login.defs`, hostname,
`/etc/selinux/config`, and `sshd_config` were diffed separately. Their active
files retain the project's serial login, `077`/`0700` creation defaults,
hostname, targeted/permissive selection, and SSH include directive. Several
queued defaults would remove or change those selections; the hostname queue
only adds a comment. They were left untouched while
Portage runs and need a final queue review after all remaining merges.

The repository installer now records a completed full-LTO world rebuild against
the active `/etc/portage` tree (including local hardware overrides), selected profile,
Gentoo tree timestamp, and world set. On a later
`--resume`, it skips a matching completed rebuild. If the rebuild was interrupted,
it uses Portage's saved merge list only when that list is an emptytree `@world`
run with the same inputs. Otherwise it starts a fresh graph. This new checkpoint
path passed shell syntax and repository checks but has not been exercised by the
currently running installer snapshot, which predates it. At 13:45 UTC, the live
one-core-capped run was still at 421/471, with CMake 4.3.5 building at 71%.
The checkpoint's saved-list guard was also exercised with the actual live
Portage `mtimedb`: it accepted the active emptytree `@world` list and rejected
a copy whose `--emptytree` option had been changed. An interrupted end-to-end
installer restart remains untested for this new code.

A subsequent ownership audit found `/etc/portage` and its copied files owned by
numeric UID 1000 in the running target. The read-only 9p share carried the host
user's ownership, and the installer used `cp -a`; the planned `desktop` account
could later receive UID 1000 and alter Portage configuration. In particular,
`make.conf` sources `/etc/portage/hardware.conf` when present, so that owner
could later change build variables used by root-run Portage. While the build
continued, the target's `/etc/portage` tree was changed to root ownership and a
read-only check found no remaining UID 1000 entry under `/etc`. The repository
installer now resets ownership after copying Portage and SELinux helper files,
including on `--resume`, and removes group/other write permission. The guest
verifier checks both ownership and Portage write permissions. At this point the
desktop account and final helper copy have not run in the current snapshot.
At 13:55 UTC CMake 4.3.5 completed and merged, advancing the world rebuild to
422/471. Portage then began `llvm-core/llvm-23.1.4`; no result for that package
or the remaining world graph is claimed yet.
The host serial bridge now opens its log without following symlinks, requires a
regular file owned by the operator, and repairs an existing log to mode `0600`
before writing. Disposable Unix-socket tests confirmed normal output and FIFO
cleanup with a previously `0644` log, and refusal of a symlinked log without
changing its target. This does not change the already-running bridge process.
The current validation runtime's older `serial.log` was still mode `0644`
inside its private `0700` directory; it was changed to `0600` in place while
the VM continued, matching the new bridge behavior.
The latest repository `scripts/` and `config/` were recopied into the target's
private `/root/repo-refresh-20261025/` staging directory while Portage kept
building. The staged installer and PAM reconciliation helper SHA-256 hashes
matched the host copies. This was only staging: the active Portage settings and
PAM stack were not changed mid-build.
The running QEMU process still names its original temporary 9p host-share path,
but that path was absent on the host at 14:04 UTC and the live guest's
`/mnt/hostshare` appeared empty. The active `@world` build does not read that
share. Its older installer snapshot may fail when it later copies helper files
from the share; the private staged copy under `/root/repo-refresh-20261025/`
provides the verified inputs for manual post-build reconciliation. This is a
current-run limitation, not a claim that the installer has completed.
The QEMU process still holds descriptors for the old share directory and
`scripts/install.sh`, both marked deleted on the host; simply recreating the
pathname would create a different directory inode and would not repair those
descriptors. The active package build was left undisturbed.
The current launchers now start QEMU as a child and wait for it before cleaning
the temporary 9p share, even if the launcher shell is interrupted. This code
passed shell syntax checks. Disposable launches with a fake QEMU child tested
both the install and migration launchers: a termination signal to the launcher
left the share present while the child ran, and the share disappeared after the
child exited. No second real QEMU was started on the active disk. The
already-running QEMU instance started from the older launcher and cannot gain
its deleted share back.
A second fake-QEMU fixture inspected its inherited descriptors and confirmed
that the runtime `vm.lock` descriptor is held by the QEMU child as well as its
launcher. Thus a future orphaned child retains the per-runtime lock.
The repository checker now streams its private-key-marker scan across all
tracked and untracked source files, including the two historical build logs
larger than its previous 2 MiB cutoff. A disposable marker split across read
blocks was detected, and the full repository check still passed.
The checker also avoids following source-tree symlinks during the scan; Git
stores a link itself, and following it could read an unrelated host path.
The final enforcing kernel fragment now disables automatic local-version
suffixes so the intended `-strict` release name remains stable; the symbol was
confirmed in this guest's 7.3.0 Kconfig. The final kernel has not been built
with this changed fragment yet. At 14:12 UTC LLVM 23 had reached Ninja
424/4035 under the unchanged one-core host cap.

At 14:50 UTC the live rebuild was still on package 423/471, compiling LLVM 23
at Ninja 991/4035. The host QEMU process remained pinned to logical CPU 5 at
nice level 10; a two-second `pidstat` sample averaged 98% of one logical CPU.
The target reported about 14 GiB available memory and 35 GiB free root space.
The refreshed installer's completion digest had included the randomly named
temporary 9p share path in `sha256sum` output. That would cause an unnecessary
emptytree rebuild on a later `--resume` with identical inputs. The digest now
hashes stable repository-relative names and contents. A disposable fixture
confirmed identical digests from two differently named shares and a changed
digest after changing `config/make.conf`. The running installer snapshot does
not use this new stamp and was not interrupted.

At 15:22 UTC the same world run was still on LLVM 23, at Ninja 1318/4035,
with 422/471 packages complete. `pidstat` measured about 97.5% of one host
logical CPU for QEMU; all 14 QEMU threads retained affinity to CPU 5 at nice
level 10. Guest root space stayed near 35 GiB free, and host available memory
near 17 GiB. No concurrent Portage or second QEMU was started.

The next-run launchers now check whether their qcow2 is already open in
addition to taking a runtime lock. Both the live and installed-disk launchers
were tested against the active old-launcher QEMU disk and refused a second
boot before starting QEMU. The secure launcher gained the same check for its
encrypted disk; its secure qcow2 is still empty, so that disk branch has
only syntax validation. The strict-policy and enforcing helpers also require
valid SSH configuration with `UsePAM yes` before changing policy state;
their updated copies were staged privately in the guest and hash-matched.
Neither change touched the active build.

At 16:23 UTC LLVM 23 crossed Ninja 2036/4035 while the full world merge
remained at 422/471. This is a compiler progress marker, not a completed
LLVM package: the later full-LTO link may take substantially longer than the
compile steps. QEMU still used about one host logical CPU at nice 10. The
guest had about 9.7 GiB available memory and 34 GiB free root space at the
16:20 resource check. The active build was not interrupted.

At 19:22 UTC the full-LTO LLVM 23.1.4 build completed all 4035 Ninja steps,
installed successfully, and `@world` advanced to 424/471 packages complete.
It then started LLD 23. The longest overlapping LLVM links held the Ninja
counter near 3934 while their CPU times increased; guest available memory
stayed above 4 GiB and swap use remained 47 MiB. QEMU remained limited to
one host logical CPU. This is an LLVM package result, not a completed
`@world` rebuild or a booted guest.
Since the earlier checkpoint implementation, the installer's world digest
was tightened to hash the active `/etc/portage` tree, including local
`hardware.conf` overrides, while excluding inactive `._cfg` updates. An
extracted-code fixture confirmed stability across temporary root paths and
detected a changed active hardware override. The running installer is still
an older snapshot and has not been restarted.

By 19:34 UTC LLD 23.1.4 also merged successfully, and `@world` advanced to
429/471 before starting Clang 23.1.4-r1. Clang's own Ninja plan contains
2387 steps; it reached 350 by 19:41 UTC. Guest memory and disk remained healthy,
and no parallel VM or Portage task was started. The current install remains
incomplete until the remaining package graph and a real disk boot pass.

At 20:51 UTC the user raised the host CPU allowance to two cores. Affinity
was changed on all threads of the *running* QEMU process from logical CPU 5
to logical CPUs 4 and 5; `lscpu` maps them to different physical cores.
QEMU kept nice level 10 and the build was not restarted. A two-second
`pidstat` sample measured 197.5% host CPU after the change, within that
two-core allowance. Clang 23 remained in progress at 962/2387 by 20:55 UTC.

At 22:19 UTC Clang 23.1.4-r1 completed all 2387 Ninja steps and merged
successfully, followed by `clang-toolchain-symlinks-23`. The full rebuild
reached 431/471 completed packages and started `compiler-rt-23.1.4`.
This is still an active `@world` run; the plain, strict, and encrypted boots
remain unverified on the refreshed image.

At 22:48 UTC the emptytree `@world` run completed all 471 packages and Portage
logged a successful exit. The older installer then failed while copying from
its temporary 9p share, which had been removed by its old launcher. The
one-time guest reconciliation uses the privately staged current config and
helpers instead. Its first attempt exposed an `sshd -T | grep -q` SIGPIPE under
`pipefail`; the live guest reproduced exit 141, and capturing `sshd -T` before
matching returned 0. The same check was corrected in the strict-policy and
enforcing helpers. The next attempt found the older guest's ESP fstab entry
only specified `noatime`; the reconciliation now upgrades that exact UUID
entry to `noatime,nosuid,nodev,noexec,umask=0077`.

The next attempt exposed a Portage parser error in the refreshed `make.conf`:
shell `if` and `${VAR:-default}` syntax were not accepted. The config now sets
defaults as assignments and sources a root-owned `hardware.conf` that the
installer creates empty if absent without replacing a local override on
`--resume`. The guest's Portage parser resolved the defaults to x86-64-v3,
`VIDEO_CARDS="virtio virgl"`, two build jobs, and one concurrent package;
`scripts/check-repo.py` also rejects those unsupported expressions. The
reconciliation then reached the SELinux policy and PipeWire package stage.
No refreshed disk boot is claimed yet.

The reconciliation completed with exit status 0 around 23:20 UTC. The installed
`7.3.0-gentoo` kernel has Clang LTO/KCFI, built-in virtio graphics, HDA audio,
virtio RNG and SELinux; GRUB references that kernel with the reviewed hardened
command line. Targeted and strict policy stores both list PipeWire, seatd,
xserver and Wayland modules. The updated PAM stack has SELinux session
transitions, pam_xdg and umask 0077; PipeWire's installed USE includes
`sound-server` and `pipewire-alsa`. The desktop user exists with a 0700 home
under a 0711 `/home`. A root-only archive under
`/root/selinux-setup/pending-config-20261025/` preserves six reviewed
`._cfg` updates whose upstream defaults would remove the serial getty,
private home defaults, SSH Include, hardening command line or targeted policy.
Their active counterparts remained in place, and no `._cfg` file remains under
`/etc` at this checkpoint. These are installed-target checks; a fresh disk boot
and enforcing-mode test are still required.

## Installed-disk boot and desktop trial

The old live guest shut down cleanly after reconciliation. The same qcow2 then
booted its installed `7.3.0-gentoo` kernel under the current two-vCPU VM, pinned
to host CPUs 4 and 5 at nice 10. SSH with a pinned host key reached the musl
1.2.6, Clang 23/OpenRC target. SELinux loaded `targeted` in permissive mode;
root entered `sysadm_u:sysadm_r:sysadm_t`. Auditd, dbus, dhcpcd, seatd and
sshd started. The virtio DRM node, HDA audio node and virtio RNG appeared.
The ESP was mounted with effective `fmask=0077,dmask=0077,nosuid,nodev,noexec`.
The guest verifier now accepts a valid `sysadm_t` context without an MLS suffix;
its only remaining failures are the expected pending strict policy and
enforcing mode.

The first disk boot exposed two configuration regressions. OpenRC's `sysctl`
service failed because the base sysctl file requested `fq` and `bbr`, but this
kernel does not build those optional network algorithms. Those values now live
in `config/experiments/sysctl-network-performance.conf`; the installed base
file passed `sysctl --system`, and authenticated `rc-service sysctl start`
reported success. Gentoo's vendor sysctl file still emits a nonfatal optional
`fq_codel` warning. The vendor tmpfiles rule also reset `/home` from 0711 to
0755 during boot. `config/tmpfiles-home.conf` now overrides that rule while
preserving its `/srv` rule; applying it returned `/home` to 0711 and kept
`/home/desktop` at 0700. Persistence across the next boot is still to be
checked.

PAM creates a private mode-0700 `/run/user/1000`, applies umask 0077, and maps
the `desktop` SSH user to `user_u:user_r:user_t`. Root's `run_init`
authentication was tested using a private validation password; its normal
password gate remains enabled. No password values are stored in this repository.
The desktop user's first headless Sway trial reached a Wayland display, but the
distribution's default config referenced a missing wallpaper, `swaybg`, and
`wmenu-run`. Both helpers built and merged, and the installer now requests them
and installs a small, owned Sway config. A user-owned
`~/.config/sway/config` takes precedence. A second trial reached a 1280x720
headless output, launched `foot` through Sway IPC, and exited cleanly. The
original PipeWire launcher left daemons attached to an expired D-Bus session;
the new desktop helper supervises its own PipeWire, compatibility server and
WirePlumber processes. During the session, `wpctl` listed the VM's HDA card
and an analog stereo sink; after Sway exited, no audio or compositor process
remained. This does not yet establish physical display or audible playback.

## Strict-policy permissive trial

With the guest cleanly powered off, an internal qcow2 snapshot and a private
copy of its OVMF variable file were taken before changing policy. The guest
rebooted with the `strict` policy loaded in permissive mode and root still in
`sysadm_t`. `/home` stayed 0711, the desktop home stayed 0700, and sysctl,
auditd, dbus, seatd, and sshd started. The verifier passed every check except
the intentionally pending enforcing mode. A `desktop` login entered `user_t`;
headless Sway and PipeWire again reached a Wayland output and the HDA analog
stereo sink, then exited without stray session processes.

Audit was enabled with `lost=0`. Initial `ausearch` commands unexpectedly
reported no matches even though direct inspection of the root-only
`/var/log/audit/audit.log` later found denials. The earlier zero-AVC statement
was wrong. A desktop trial with `semodule -DB` temporarily removing
`dontaudit` rules did work in permissive mode, but the raw log recorded
multiple runtime-directory denials that enforcement would block. The ordinary
policy was rebuilt with `semodule -B`. A second
powered-off internal qcow2 snapshot and OVMF copy preserve this
strict/permissive state before the enforcing transition. This is evidence for
the tested VM workflows, not a blanket claim that every future app is allowed.

## Strict enforcing boot and runtime correction

The first strict/enforcing boot kept SSH, root `sysadm_t`, `/home` mode 0711,
sysctl and auditd working. The guest verifier initially failed only because
`sysadm_t` is correctly barred from executing `sshd` to inspect its settings.
It now checks the first included, root-owned SSH configuration and the running
daemon; a separate host probe confirmed the server advertises only public-key
authentication, and a pinned-key login succeeded. The verifier then passed.

The desktop login exposed the real enforcement blocker: the PAM-created
`/run/user` path lacked its expected `user_runtime_root_t` label and the
per-user directory lacked `user_runtime_t`. Direct raw-log AVCs showed
`sshd_t` could not create the parent and PipeWire could not create a socket in
the wrong type. A generated tmpfiles rule now prepares a mode-0700 runtime
directory for the actual `desktop` UID, with the policy's expected labels.
The small reviewed `desktop_runtime.te` module selects the existing
`pipewire_runtime_t` for PipeWire sockets and its compatibility directory. It
also permits WirePlumber to memory-map Gentoo's readable audio profile in
`/etc`; without that permission, the HDA card appeared only as Dummy Output.
That initial grant covered the whole `etc_t` type. A later
[narrowing trial](../artifacts/selinux-postmerge-hook-20261026.md#2026-10-29-wireplumber-config-type)
gave WirePlumber `.conf` files a dedicated type and retained the HDA sink in
both plain and encrypted disposable VMs after reboot.
With the correct labels and module loaded, enforcing-mode Sway reached a
headless output, `foot` launched, WirePlumber saw the HDA analog stereo sink,
and all session processes exited. The first enforcing reboot with the new
tmpfiles rule failed to create the user directory because strict refpolicy did
not permit `systemd_tmpfiles_t` to create `user_runtime_t`. Granting only
`create` exposed a second failure: the new directory stayed root-owned because
`getattr` and `setattr` were missing. Those three permissions were added to
the same reviewed module. An authenticated `run_init` test of tmpfiles then
succeeded and set `desktop:desktop`, mode 0700, `user_runtime_t`; the whole
OpenRC tmpfiles service started successfully. A further enforcing reboot
started that service without manual action and preserved both runtime labels,
private `/home` modes, and the HDA sink in a confined Sway session. The guest
verifier reported zero failed checks, and auditd reported `lost=0`. No blanket
home-directory allow or permanently permissive domain was added. The raw
audit log still contains denials for unrelated and suppressed operations; a
zero verifier count is not a claim of zero AVCs or complete hardware coverage.

## Package updates under enforcing

Preparing the encrypted image first exposed two strict-policy omissions in
Portage's own domain. `portage_t` could not mount a private procfs or mount it
on `/proc`, so every ebuild failed before its build directory existed. With
those two specific permissions added, the sandbox mount succeeded, but
`wget` could not resolve hosts because `portage_t` could not bind its local
resolver socket. The reviewed `config/selinux/portage_sandbox.te` adds only
the observed procfs mount and `node_bind` operations for `portage_t`; it does
not disable Portage's build, process or network sandboxes. An enforcing-mode
`app-text/asciidoc` fetch, build and merge then exited successfully. The
cryptsetup/dracut dependency merge and final kernel build subsequently completed.

## Final strict kernel and source image

On 2026-10-26 the source guest built `7.3.0-gentoo-strict` with two kernel make
jobs under the two-host-core QEMU affinity. The kernel build and `modules_install`
completed. `make` printed `SIGN` for all 11 installed modules, but this Gentoo
`modinfo` returned an empty signer and `unknown` hash for those modules. The
module trailer contained a detached PKCS#7 signature without an embedded
certificate. Extracting that signature and verifying it with OpenSSL against
the kernel build certificate succeeded. `scripts/verify-module-signatures.py`
now performs that check on **every** installed `.ko`, rejecting absent,
malformed, or mismatched signatures; the source preparation helper also has
`--finalize-installed` to resume after a completed kernel build. All 11 passed,
GRUB was refreshed, and the generated private module-signing key was removed
from `/usr/src/linux` while its public certificate was retained.

The VM then booted the new `-strict` kernel with strict SELinux in enforcing
mode. `scripts/verify-guest.sh --final-kernel` reported zero failed checks,
including the running kernel's built-in dm-crypt, forced module signatures,
disabled hibernation, empty built-in command line, and removed SELinux boot
disable/permissive toggles. A signed `nf_log_syslog` module loaded successfully
under that kernel. A fresh confined `desktop` login reached a Sway headless
output, launched `foot`, saw the HDA analog stereo sink through WirePlumber,
and exited without lingering audio or compositor processes. These are VM
observations; they preceded the encrypted-root run below.

## Real own-key UKI and LUKS boot

On 2026-10-26 the cleanly stopped source qcow2 was snapshotted and attached to
the migration live ISO read-only as `/dev/vda`; a new 60 GiB qcow2 was the
only writable destination. The ISO's SSH host key was pinned from its serial
console before a private test key was transferred to live tmpfs. A read-only
`e2fsck` passed, then `migrate-to-luks.sh` copied the strict/enforcing root
with owners, ACLs, and SELinux xattrs. The destination uses LUKS2 with
AES-256-XTS and Argon2id at 1 GiB memory and two lanes. Its 16 MiB LUKS
header backup was copied to a private host directory and its SHA-256 matched
the live copy. The destination generated a fresh SSH host key, whose
fingerprint was separately read on the live serial console.

The first dracut image contained `crypt` but omitted its optional `selinux`
module. The builder now forces both modules and checks the pre-pivot policy
load hook. The real signed UKI contains the final `7.3.0-gentoo-strict`
kernel, that initramfs, and a reviewed command line with the actual LUKS and
root UUIDs. The final EFI file's SHA-256 was `6a7566f31e03c2d2db40a242455470c7c4180aa7bc928e4f79e34a531755384e`;
the host and new ESP hashes matched. After boot, the EFI stub left two mutable
entropy/mixin files under `loader/` on the plaintext ESP; the verifier now
checks that these are the only files beside the signed UKI. The enrolled
varstore had one locally generated PK, KEK, and db certificate each and no
Microsoft anchor before boot. The plain source and encrypted destination
never ran together.

At the first real boot, the serial unlock helper reported submission but
dracut rejected the key. The same host key file successfully passed a
`cryptsetup --test-passphrase` check against the saved LUKS header. Sending
the 64-character key slowly over the emulated UART and keeping the socket
open through the KDF fixed input loss. A following full reboot also unlocked
with this paced helper. Its confirmation still means only that the line was
submitted; the guest checks establish that unlocking and boot actually
worked.

After both boots, firmware reported Secure Boot enabled and SetupMode off;
the root was mounted from `/dev/mapper/cryptroot`; the embedded UUIDs matched
the encrypted device and filesystem; the running kernel enforced signed
modules and removed SELinux's boot-disable and permissive switches. `dmesg`
showed dracut loading the strict policy before switching root. The first
boot's swap activation failed because `/swapfile` received `default_t` under
strict refpolicy. The stock policy already defines `/var/swap` as
`swapfile_t`, so the file and fstab were moved there. On the next reboot,
OpenRC activated the 8 GiB encrypted swapfile automatically with that label.
The revised `verify-secure-guest.sh` then reported **zero failed checks**.
An SSH password-only probe was denied with `Permission denied (publickey)`.
A confined `desktop` login again reached a Sway headless output, launched
`foot`, saw the HDA analog stereo sink, and exited with no lingering desktop
daemons. The audit backlog reported `lost=0`; the raw audit log still has
enforcing denials, including `sshd_t` reading OpenRC state and test daemons
writing the validation harness's `/tmp` log. Zero failed checks do not mean
zero AVCs. A physical display, audible playback, Intel/NVIDIA driver boot,
and real host installation remain untested.

## Follow-up external-module and UKI update validation

On 2026-10-26 the finished strict source VM rebuilt its kernel with a
host-held external-module public certificate and `CONFIG_MODVERSIONS=y`.
It rejected unsigned and one-byte-modified modules and loaded a module
signed on the host. The signed in-tree modules, strict SELinux desktop, and
post-reboot guest verifier still passed. The detailed source-VM evidence is
in [the module trust record](../artifacts/external-module-trust-20261026.md).

A reflink clone of the original encrypted image then received that kernel,
its modules, and a freshly signed UKI. The clone booted twice with the local
UEFI keys and LUKS2 root, and its final secure-guest verifier had zero
failures. The first online dracut attempt failed under strict SELinux;
another returned success but lacked essential `/dev` nodes. That image was
rejected. The working image was built from a live ISO chroot, and the builder
now checks the five device nodes. The clone's kernel source config and
`Module.symvers` were aligned with the running kernel; an external module
built in the clone, signed on the host, and loaded. A final reboot returned
kernel taint to zero and preserved the confined desktop session.
The [clone update record](../artifacts/secureboot-update-20261026.md) has
hashes and negative-test results. The original encrypted fixture was not
modified, and physical Intel/AMD/NVIDIA boot remains untested.
