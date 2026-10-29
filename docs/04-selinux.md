# 04 · SELinux

Getting SELinux working on a musl/clang/OpenRC system that is not on a SELinux profile. Most of the
findings came from this work. Cross-references point to [07-exceptions.md](07-exceptions.md) for the
short exception entries.

The sequence below is what worked in the refreshed VM. The [install record](09-reproduce.md)
has the host launch and media commands; the blocks here ran as root **inside
that guest**. The blocker list farther down records failures from particular
Gentoo trees, not policy rules to load wholesale.

Two disposable snapshot replays exercised the current helpers: the
[strict-to-enforcing run](../artifacts/selinux-postmerge-hook-20261026.md#2026-10-29-strict-transition-replay)
and the [targeted-to-strict-to-enforcing run](../artifacts/selinux-postmerge-hook-20261026.md#2026-10-29-targeted-to-strict-replay).
An older snapshot lacked the runtime tmpfiles rule now installed by
`scripts/install.sh`; it produced `var_run_t` at `/run/user/1000`. Both
helpers now require the private, UID-matched rule before relabeling. With it,
the final reboot passed the current plain verifier and showed two HDA sinks
under a confined desktop login. These replays used the 2026-10-25 package
tree; a new-tree full install remains untested.

## What the refreshed musl VM did

The [fresh install](09-reproduce.md) rebuilt the musl/LLVM/OpenRC system and
left SELinux `targeted` and permissive. On the first installed-disk boot we
ran these checks:

```sh
sestatus
getenforce
id -Z
semanage login -l
grep pam_selinux /etc/pam.d/system-login
ls -Zd /home /home/desktop
auditctl -s
```

The loaded policy was `targeted`, root entered `sysadm_t`, ordinary logins
mapped to `user_u`, `/home` was `0711`, the desktop home was `0700`, and audit
reported `lost=0`. The active PAM stack had both SELinux session hooks.
After powering off and taking a qcow2 snapshot, we booted the same disk and
changed the policy:

```sh
/root/selinux-setup/stage-strict.sh
reboot
sestatus
getenforce
```

The next boot loaded `strict` in permissive mode. A `desktop` login entered
`user_t`; Sway and PipeWire reached the VM display and HDA sink. `ausearch`
initially claimed there were no AVCs, but the root-only audit log contained
runtime-directory denials. The
[record](11-refresh-validation.md#strict-policy-permissive-trial) shows those
AVCs. After another powered-off snapshot, we made the first enforcing
transition:

```sh
/root/selinux-setup/setup-enforcing.sh
reboot
```

The first enforcing boot kept SSH working but exposed real desktop failures:
`/run/user` had the wrong labels, and PipeWire/WirePlumber lacked narrow
permissions. We corrected the labels, added the
[reviewed runtime rules](../config/selinux/desktop_runtime.te), and rebooted
again. The current helper includes those fixes. On that later enforcing boot,
we checked:

```sh
getenforce
id -Z
/root/verify-hostile.sh
```

It returned `Enforcing`, root entered
`sysadm_u:sysadm_r:sysadm_t`, and a desktop login reached
`user_u:user_r:user_t`. The verifier had zero failed checks; Sway,
PipeWire and the HDA sink worked under confinement. Audit still had
unrelated denials, so this result does not mean the log was empty. The
separate [final kernel run](11-refresh-validation.md#final-strict-kernel-and-source-image)
booted `7.3.0-gentoo-strict` and passed
`/root/verify-hostile.sh --final-kernel`. A later separate LUKS2 disk booted
that kernel from an own-key signed UKI.

`stage-strict.sh` checked the loaded policy, PAM hooks, SSH settings and
required modules before relabeling. `setup-enforcing.sh` checked those again
and required running auditd. The historical
[`qa_local` policy](../artifacts/qa-local-legacy-20261025.te) was **not** loaded;
the current transition helper cannot load it and the installer does not copy
it into the guest. Someone repeating this on a different Gentoo tree can use the
same commands, but must inspect their own `/var/log/audit/audit.log` and
verify each needed rule before enforcing. The
[denial record](#reviewing-a-denial-without-broadening-home) and
[home boundary audit](#current-home-boundary-audit) show how we did that.
Both current transition helpers also reject an already-loaded `qa_local`
module in the strict store before changing labels or boot mode. The replay
tested the enforcing helper's gate with a synthetic module listing; it did not load the
historical allow rules.

## Earlier targeted-policy result

The first completed image used `targeted`/Enforcing. `/sbin/init` had
`init_exec_t`, `/` had `root_t`, and root login entered
`sysadm_u:sysadm_r:sysadm_t`; `__default__` still mapped to `unconfined_u`.
That older result is distinct from the refreshed strict-policy and encrypted
boots recorded above.

## Blockers, in the order they occurred

1. **The `selinux` USE flag is masked off-profile (E10).** `profiles/base/use.mask` masks `selinux`;
   only the SELinux profiles unmask it. On `musl/llvm` it stays masked, so the userland installs but
   nothing integrates (coreutils, openrc, and pam build with `-selinux`). Fix: add `-selinux` to
   `/etc/portage/profile/use.mask` to unmask it. Without this, boot-time policy loading is not
   possible.

2. **libselinux 3.10 did not compile on musl (E9).** `selinux_restorecon.c` used the glibc-only
   `struct stat64` and `lstat64()` (the Makefile sets `USE_LFS=y`). musl's `stat` and `lstat` are
   already 64-bit. The historical two-line patch is archived under `config/experiments/legacy-patches/`.
   In the 2026-10-25 refresh, `libselinux-3.11-r1` already uses `stat` and `lstat`; the patch must
   not be applied to this version.

3. **`FEATURES=test` makes the userland uninstallable (E7/E8).** Global `test` enables the `test` USE
   flag on `selinux-python` and `setools`, which pull `pyqt6[testlib]` and a Python test tree
   (cryptography, werkzeug, pip, poetry-core, and others) ending at `dev-python/pillow` with an
   unsatisfiable `REQUIRED_USE="test? ( jpeg jpeg2k lcms tiff truetype )"`. Fix: disable tests for the
   SELinux cluster and `dev-python/*` only. C/C++ tests stay enabled.

4. **The sandbox blocks SELinux-aware coreutils (E13).** After coreutils is rebuilt with `selinux`,
   `cp -a` writes the fscreate context to `/proc/*/attr/fscreate`, which Gentoo's build sandbox denies,
   so every later emerge install fails. Fix: a `sandbox.d` entry adding `SANDBOX_WRITE` for the
   `/proc/*/attr/` paths. Enabling SELinux silently breaks all later builds until the sandbox is told
   about the attr procfs.

5. **Integrating SELinux without pulling in X11 (E11/E12).** Rebuilding base packages with `selinux`
   under `FEATURES=test` pulls `dbus` and `glib` test dependencies that need `xorg-server` and
   `mesa[X]`, which would reintroduce X11. Fix: run that one rebuild with command-scoped
   `FEATURES=-test`; global `test` is unchanged. Packages rebuilt with `selinux`: openrc, coreutils,
   util-linux, pam, shadow, procps, findutils, openssh, sysvinit.

The refreshed installer performs a second full `setfiles` pass after the Wayland packages, `@world`
rebuild, and helper deployment. This covers files installed after the first SELinux relabel; the
historical AVC record included udev rules left with Portage temporary labels.
Later package merges can repeat this: the Btrfs tools trial installed two
udev rules as `portage_tmp_t`, and udev was denied access. Relabel the files
owned by the newly merged package with `restorecon` and run
`scripts/verify-guest.sh --hardware-candidate` again. The global Portage
[`post_pkg_postinst` hook](../config/etc-portage/bashrc) now applies the
active policy's file contexts to the merged package's recorded files and
directories when SELinux is loaded. The installer's chroot still uses its
final `setfiles` pass; the live hook skips alternate Portage roots. Gentoo
documents the [phase hook mechanism](https://wiki.gentoo.org/wiki/Handbook:PPC/Portage/Advanced).
The current guest verifiers reject `portage_tmp_t` and compare every installed
path under `/etc`, `/usr` and `/opt` with the loaded strict policy's expected
file context. A [2026-10-28 recheck of an older
musl image](../artifacts/selinux-postmerge-hook-20261026.md#2026-10-28-recheck-of-the-older-musl-source-image)
found three mislabeled LVM2 rules and then 899 more installed paths. That
image predated the post-merge hook: its installed old verifier passed while
the current repository verifier failed. Relabeling those paths in a disposable
clone and rebooting made the then-current temporary-label verifier pass. A
[later full-context sweep](../artifacts/selinux-postmerge-hook-20261026.md#2026-10-29-full-installed-context-sweep)
found 150 other mismatches on that historical plain source. After targeted
`restorecon`, the full check passed; the encrypted image had zero mismatches.
The source-preparation script now finishes with an explicit relabel and full
policy-context check; the same [standalone helper](../scripts/reconcile-installed-selinux-labels.sh)
was tested on an older booted source clone with `--check` and `--apply`.
The same record includes the earlier direct hook test and real Portage remerge.
Do not add an allow rule from `udev_t` to `portage_tmp_t` to hide an install
labeling error.

## Boot-time loading

With `openrc[selinux]`, `sysvinit[selinux]`, and the `selinux-openrc` policy module, the policy loads
automatically at boot (dmesg shows `SELinux: Initializing` and the policy capabilities). The kernel
side is in `kernel-base.fragment` (`SECURITY_SELINUX`, `AUDIT`, `CONFIG_LSM=...,selinux`,
`EXT4_FS_SECURITY`).

## Earlier targeted-policy enforcing transition

In that older permissive boot, auditd recorded denials before the mode change.
The transition relabeled the filesystem and ran `restorecon -RF /root`.
It enabled `ssh_sysadm_login`, mapped root to `sysadm_u`, reviewed the AVCs,
and only then selected enforcing and rebooted. `/root` had initially
been `default_t`; `sshd_t` could not search it and login failed before a
shell appeared. The narrow relabel fixed that failure. OpenRC service control
from `sysadm_t` still required root authentication through `run_init`.

The archived [`qa_local` module](../artifacts/qa-local-legacy-20261025.te)
records the old grants; the current strict helper has no loading path for it.
The old targeted boot reached
`sysadm_u:sysadm_r:sysadm_t`, while the later glibc experiment used `mcs`.
Neither is evidence that an unreviewed module belongs in a new strict-policy
install.

## Tighter policy for the refreshed guest

The PAMD3 and later kernel profiles explicitly build
`CONFIG_SECURITY_LANDLOCK=y` and
`CONFIG_SECURITY_YAMA=y`, and requests `lsm=landlock,lockdown,yama,selinux`.
The Linux kernel documents [Landlock as a stackable, opt-in sandbox](https://docs.kernel.org/userspace-api/landlock.html):
the LSM must be built and enabled at boot, and applications must apply
rulesets for its restrictions to take effect. The kernel's [Yama guide](https://docs.kernel.org/admin-guide/LSM/Yama.html)
documents `kernel.yama.ptrace_scope=2` as limiting ptrace to processes with
`CAP_SYS_PTRACE`; this can affect crash handlers and debugging workflows.
Check the resolved Kconfig, `/sys/kernel/security/lsm`, the live Yama sysctl,
and the application workflow separately. The PAMD2 physical-host experiment
exposed a previous mismatch: command lines named both LSMs while their
Kconfig switches were `n`. PAMD2 booted, but its live LSM list omitted both.
PAMD3 then booted with both LSMs active and Yama mode 2. Build and run
[`tests/landlock-smoke.c`](../tests/landlock-smoke.c) in the guest: it first
opens `/etc/passwd`, then installs an empty Landlock file-read ruleset and
requires the same open to fail with `EACCES`. PAMD3 passed this test. This
proves opt-in enforcement
in that process; it does not mean all applications use Landlock. The separate
strict SELinux policy still controls system-wide access and private homes.

```sh
cc -O2 -Wall -Wextra -Werror -o /tmp/landlock-smoke tests/landlock-smoke.c
/tmp/landlock-smoke
```

The historical result above used `targeted`. On the refreshed Gentoo tree, the installed `targeted`
policy maps `__default__` to `unconfined_u`, while its installed `strict` policy maps ordinary logins
to `user_u` and root to a role-bearing SELinux user. The refreshed installer now changes the targeted
default to `user_u` even for the first permissive boot. It sets `UMASK 077`, `HOME_MODE 0700`, a PAM
session umask of `0077` with `nousergroups`, mode `0711` on `/home` to prevent listing other home
names, and mode `0700` on `/home/desktop`. The fresh disk boot showed that Gentoo's
`/usr/lib/tmpfiles.d/home.conf` otherwise resets `/home` to `0755` during OpenRC startup;
`config/tmpfiles-home.conf` overrides that boot rule while preserving its `/srv` rule.
This protects files
even if SELinux does not load. The setup helper maps root to `sysadm_u` before enforcing.
The installer reconciles pambase's protected `system-login` update after the full
world rebuild. Its active PAM stack must include `pam_selinux.so close` and
`pam_selinux.so multiple open`; otherwise an apparently installed strict policy
does not give a correct login domain transition. The reconciliation helper keeps
a private backup of the prior stack, retains `pam_xdg`, and reapplies the private
session umask. Both strict-transition helpers refuse an active stack without
those SELinux hooks or with a pending `system-login` update. Both transition
helpers also require valid SSH configuration and `UsePAM yes`, so SSH sessions
execute the SELinux hooks. The final guest verifier checks the active state.

After a successful targeted/permissive disk boot, run `stage-strict.sh` from `/root/selinux-setup/`.
Take a powered-off [reflink checkpoint](09-reproduce.md#5-powered-off-checkpoints)
of that bootable state first on a Btrfs host, then start the guest again.
It relabels with the installed strict policy, selects `SELINUXTYPE=strict`, and deliberately leaves
enforcement permissive. Reboot, confirm `sestatus` reports strict, inspect AVCs and both root and
desktop sessions, then use `setup-enforcing.sh` and reboot again. The helper refuses to enforce if the
loaded policy is not strict, the configured policy disagrees, ordinary logins map outside `user_u`,
or the PipeWire, seatd, xserver, and Wayland modules are missing. The
historical module is archived outside the installed configuration because
its `portage_tmp_t` allows would conceal installation label errors.

`strict` does **not** by itself create a separate SELinux type for every person's home: the installed
policy grants `user_t` normal operations on `user_home_t`. Private Unix ownership and mode `0700`
remain necessary. For multiple mutually distrustful users that must be isolated even when DAC is
loosened, use a tested MCS/MLS category design or separate per-user policy types; that is a separate
policy architecture and is not claimed by this single-user VM. Red Hat's
[MCS category guide](https://docs.redhat.com/en/documentation/red_hat_enterprise_linux/10/html/using_selinux/using-multi-category-security-mcs-for-data-confidentiality)
illustrates that distinct user and file categories must be assigned together; merely selecting
the `strict` store does not assign them. Use `semanage login -l`, `matchpathcon`,
`ls -Zd /home/*`, `sesearch`, and `ausearch -m AVC` to check the actual mapping, label, allow rules,
and denials. Service modules and narrow file-context rules should be packaged with the relevant
service; fix labels and configuration before writing local type-enforcement rules. Gentoo's current
`selinux-policy-2.eclass` builds `sec-policy/selinux-*` modules for `targeted`, `strict`, `mcs`, and
`mls` stores by default. The strict transition helper checks that the PipeWire, seatd, Wayland,
and xserver policy modules reached the strict store before relabeling. The
[Red Hat SELinux user guide](https://docs.redhat.com/en/documentation/red_hat_enterprise_linux/10/html/using_selinux/managing-confined-and-unconfined-users)
documents confined-user mapping, and its
[non-standard directory guide](https://docs.redhat.com/en/documentation/red_hat_enterprise_linux/10/html/using_selinux/configuring-selinux-for-applications-and-services-with-non-standard-configurations)
describes label-specific access instead of a broad home-directory allow.

### Current home boundary audit

On the strict/Enforcing guest, `/home` was root-owned `0711` with `home_root_t`;
`/home/desktop` was desktop-owned `0700` with `user_home_dir_t`; and its `.ssh`
directory was `0700` with `ssh_home_t`. `matchpathcon -V` accepted all three.
The root login's `/root` and `.ssh` directories were root-owned `0700`, and
`/root/.ssh/authorized_keys` was root-owned `0600`; their labels also matched
strict policy. The current home-boundary helper checks these root key paths
as well as the desktop paths. A [disposable negative trial](../artifacts/selinux-postmerge-hook-20261026.md#2026-10-29-root-key-label-boundary)
changed only the root key's SELinux type and made the helper fail.
The ordinary login mapping was `user_u`, root was `sysadm_u`, and an SSH login
as desktop actually reached `user_u:user_r:user_t`. That session read its own
home but could not read root's SSH key. The `httpd_enable_homedirs` and
`httpd_read_user_content` booleans were off, and policy search found no
`sshd_t` read rule for `user_home_t`. The separate
[`verify-home-boundary.sh`](../scripts/verify-home-boundary.sh) is installed
with both the current plain and encrypted images and called by their final
verifiers so a later mode, label, login mapping, boolean, or policy regression
fails the check. On an older plain image, run the repository's current pair
with [`verify-current-plain-guest.sh`](../scripts/verify-current-plain-guest.sh)
over pinned SSH rather than trusting its installed verifier.

This is a **single-user** boundary, not a claim that strict policy hides every
home file from every privileged process. In this guest's installed reference
policy, `portage_t` inherits broad `file_type` read and directory-search
allow rules and has `dac_override`/`dac_read_search` capability allows. Its
privileged package-management path can therefore reach private home content.
A future
multiuser system needs a tested category or per-user type design, and
protection against privileged package-management code needs a separate trust
boundary. The checker does not claim either property.
The newer Btrfs installation layout separates `@home` from root snapshots;
the [trial](../artifacts/btrfs-home-subvolume-20261026.md) checked its labels,
desktop login, reboot mount and missing-mount rejection under this policy.
The running Portage domain still has its broad read rules while `@home` is
mounted, so this layout does not change that live-process trust boundary.

For routine package operations on the original shared-key Btrfs system, use the
installed root-only `/usr/local/sbin/gentooshit-emerge` instead of calling
`emerge` directly. It starts a private mount and PID namespace, overmounts
`/home` with an empty 1 MiB tmpfs, mounts a fresh `/proc`, and checks that
the old home is absent both at `/home` and through `/proc/1/root/home` before
running Portage. It also rejects an already mounted Btrfs top level or
second `@home` alias. A plain mount namespace proved insufficient: the live
guest could still read the original home through `/proc/1/root/home`.
The [isolation trial](../artifacts/portage-home-namespace-20261026.md)
records the actual Portage preview and binary merge.

This reduces accidental and ordinary package-build exposure. It is **not**
a sandbox for a malicious privileged ebuild: the installed `portage_t` has
`sys_admin`, DAC bypass and broad file rules, and its process can attempt to
mount the already-unlocked Btrfs device again. The installed checker verifies
the launcher, mount layout, login mapping and SSH read rule, but does not claim
to block a compromised root or Portage process from home data.

The [separate-key VM trial](../artifacts/btrfs-separate-keyed-home-20261026.md)
closes that particular device-reopen path during package work: root and home
have different LUKS2 keys, `/home` is not auto-mounted, and its version of
`gentooshit-emerge` requires the home mapper closed and the transient key
absent. The corresponding [`verify-keyed-home.sh`](../scripts/verify-keyed-home.sh)
checks the locked and unlocked states. An enforcing-mode trial found that
cryptsetup's `lvm_t` could not read an SSH-created key file labeled
`httpd_runtime_t`; the controller now verifies a mode-0600 key on `/run`
tmpfs and relabels it `lvm_tmpfs_t` for the short unlock operation. The
protected root can still bypass the launcher, and home is accessible to
privileged code while deliberately unlocked. This is a VM result; a physical
host needs its own policy, key custody, hardware and recovery tests.

### Reviewing a denial without broadening `/home`

Capture the AVC, including its source domain, target type, object class, and denied permission;
also record the program's real UID and the path's Unix owner/mode. SELinux cannot grant access
that Unix DAC already denies. On the booted strict/permissive guest, inspect one case at a time:

```sh
ausearch -m AVC,USER_AVC -ts boot -i
semanage login -l
ps -eZ
ls -Zd /home /home/desktop /path/to/denied/object
matchpathcon -V /path/to/denied/object
restorecon -nRv /path/to/denied/object
sesearch -A -s SOURCE_DOMAIN -t TARGET_TYPE -c OBJECT_CLASS -p PERMISSION
semodule -s strict -l
```

If the actual label differs from the policy's expected label, fix the file-context mapping and
relabel the affected path; if a service uses a nonstandard directory, define a narrow persistent
mapping with `semanage fcontext` and review its pattern before `restorecon`. Check the service's
existing policy module, interfaces, and relevant booleans next. Only if a required operation still
lacks an allow rule should a small reviewed module be written, with the exact domain, target,
class, and permissions. Do not turn an `audit2allow` dump into blanket access to
`user_home_t`, and do not mark a domain permissive as a lasting fix. This order follows
[Red Hat's current AVC troubleshooting guide](https://docs.redhat.com/en/documentation/red_hat_enterprise_linux/10/html/using_selinux/troubleshooting-problems-related-to-selinux)
and the [upstream Reference Policy module guide](https://github.com/SELinuxProject/refpolicy/blob/main/doc/GETTING_STARTED.md).
In the refreshed VM, `ausearch` unexpectedly returned no matches while direct
inspection of the root-only `/var/log/audit/audit.log` showed AVCs. Check that
raw log when `ausearch` returns an implausible zero. The strict/enforcing boot
revealed a missing XDG runtime-directory label and narrow PipeWire/WirePlumber
policy gaps; `config/tmpfiles-user-runtime.conf.in` and
`config/selinux/desktop_runtime.te` contain the reviewed fixes. The runtime
rule, service, confined Sway session and HDA sink passed after a fresh
strict/enforcing reboot. Further applications and hardware still need their
own label and denial review.

The first local module granted `wireplumber_t` `map` on the whole `etc_t`
file type to load one `/etc/wireplumber/*.conf` audio profile. The current
[module](../config/selinux/desktop_runtime.te) and
[installer](../config/selinux/install-desktop-runtime.sh) instead label only
WirePlumber `.conf` files with `gentooshit_wireplumber_conf_t` and grant
WirePlumber mmap on that type. The strict policy's usual non-sensitive
configuration attributes are retained; `sysadm_t` access and Portage's
type-based file rule were checked, while a package remerge remains untested.
Both current guest verifiers reject a returned
`etc_t:file map` grant. A [plain and encrypted VM trial](../artifacts/selinux-postmerge-hook-20261026.md#2026-10-29-wireplumber-config-type)
confirmed the HDA sink still appears under `wireplumber_t` after reboot.
The original historical images retain the earlier rule until updated.

For a reused strict/Enforcing guest, this is the host command used to ship
the current two files over its already pinned SSH connection and apply the
policy. Set that guest's `GENTOO_RUNTIME_DIR`, `GENTOO_SSH_PORT`, and
`GENTOO_SSH_KEY` first:

```sh
tar -C config/selinux -cf - desktop_runtime.te install-desktop-runtime.sh |
  scripts/gssh 'set -eu; install -d -m 700 /root/selinux-setup;
    tar -xf - -C /root/selinux-setup --no-same-owner --no-same-permissions;
    chown root:root /root/selinux-setup/desktop_runtime.te /root/selinux-setup/install-desktop-runtime.sh;
    chmod 600 /root/selinux-setup/desktop_runtime.te;
    chmod 700 /root/selinux-setup/install-desktop-runtime.sh;
    restorecon /root/selinux-setup/desktop_runtime.te /root/selinux-setup/install-desktop-runtime.sh;
    bash /root/selinux-setup/install-desktop-runtime.sh'
```

The helper refuses a conflicting local file-context rule. Reboot and run
the current plain or secure verifier afterward; the original VM images were
not changed by the trial.
It also checks the actual type of every `.conf` file after relabeling.
In a later disposable strict/Enforcing clone, a newer overlapping local
rule that mapped the profile back to `etc_t` made the helper fail, as did a
`.conf` symlink. Removing each trial rule and rerunning the helper passed;
the current plain verifier then passed after a reboot and correction of
the clone's older installed-file labels. See the
[negative-test record](../artifacts/selinux-postmerge-hook-20261026.md#2026-10-29-wireplumber-label-check-follow-up).

An enforcing Portage update also found that `portage_t` lacked procfs mount
and local resolver bind permissions. The small reviewed
`config/selinux/portage_sandbox.te` grants those operations to Portage's
domain while keeping its build and network sandboxes enabled; an AsciiDoc
package then fetched, built and merged. The helper installs the reviewed
runtime/build modules before switching a fresh guest to enforcing mode.

An encrypted Btrfs A/B update later found that dracut could return success
without essential initramfs device nodes when strict SELinux denied creation
in a generic temporary directory. The
[reviewed dracut policy](../config/selinux/dracut_build.te) defines a dedicated
type for the root-only `/var/tmp/gentooshit-dracut` workspace and grants the
confined admin and `kmod_t` only the operations needed there. The
[installer](../config/selinux/install-dracut-build.sh) adds it to an already
enforcing root; initial `setup-enforcing.sh` installs it too. The
[export helper](../scripts/export-running-btrfs-uki.sh) verifies the label,
device nodes, crypt/Btrfs/SELinux hooks and private-material exclusions
before exporting UKI inputs. See the [boot record](../artifacts/btrfs-versioned-root-20261026.md).

## Lock the SELinux kernel switches

The bring-up kernel deliberately has `CONFIG_SECURITY_SELINUX_BOOTPARAM=y` and
`CONFIG_SECURITY_SELINUX_DEVELOP=y` so permissive boots and rescue are possible. The installed 7.3.0
Kconfig says the former permits `selinux=0`, while the latter starts permissive unless
`enforcing=1` is supplied and permits a runtime enforcing/permissive toggle. After the strict policy
has booted **enforcing** and passed the guest verifier, take another powered-off
checkpoint before the rebuild, merge
`config/kernel-enforcing.fragment` into the kernel config, rebuild/install, regenerate GRUB, and
reboot into the `-strict` kernel. That fragment disables both options and gives the kernel a distinct
release suffix. Inside the installed guest:

```sh
cd /usr/src/linux
./scripts/kconfig/merge_config.sh -m .config /root/kernel-enforcing.fragment
make LLVM=1 olddefconfig
grep -Fx '# CONFIG_SECURITY_SELINUX_BOOTPARAM is not set' .config
grep -Fx '# CONFIG_SECURITY_SELINUX_DEVELOP is not set' .config
make LLVM=1 -j2
make LLVM=1 modules_install install
grub-mkconfig -o /boot/grub/grub.cfg
grep -F "vmlinuz-$(make -s kernelrelease)" /boot/grub/grub.cfg
```

Confirm GRUB will select the strict entry before rebooting. Run
`/root/verify-hostile.sh --final-kernel` after the reboot. The refreshed
plain-disk VM **did** boot `7.3.0-gentoo-strict` and pass this check; the
[run record](11-refresh-validation.md#final-strict-kernel-and-source-image)
also verifies its confined desktop. The earlier permissive-capable kernel
remains a selectable GRUB entry until it is removed after verification;
leaving it available is a console-access bypass of the final hardening.
Recovery from a failed final kernel uses the powered-off checkpoint. That
plain-disk VM has no Secure Boot protection against an operator replacing
its disk or firmware. The [separate encrypted image](12-secureboot-luks.md)
later booted the final kernel from an own-key signed UKI and LUKS2; neither
VM result certifies physical hardware.
