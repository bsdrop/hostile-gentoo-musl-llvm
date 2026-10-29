# 09 · Reproduce from scratch

This is the runnable path for a fresh **disposable QEMU/KVM guest**. It pairs with
[`scripts/install.sh`](../scripts/install.sh) and the reasons in
[03-install-walkthrough.md](03-install-walkthrough.md). The install and the full `@world` rebuild can
take many hours; the historical results in this repository are evidence from earlier runs, not a
guarantee that the current Gentoo tree still builds the same way.

## Inputs

- Linux host with KVM and an x86-64-v3-capable CPU (`make.conf` uses `-march=x86-64-v3`; QEMU uses
  `-cpu host`), plus `qemu-system-x86_64`, `qemu-img`, `bsdtar`, `socat`, `flock`,
  `fuser` (psmisc), and OpenSSH.
- The matching minimal ISO and `stage3-amd64-musl-llvm-openrc` archive. The default filenames are
  pinned in the scripts; use `GENTOO_ISO` and host-side `GENTOO_STAGE3` to select different downloads.
- At least 40 GiB of guest disk space, with 60 GiB recommended for build headroom; the launchers default to 2 vCPU and 16 GiB RAM. The
  recorded run used a 60 GiB disk and initially had 8 vCPU before its host CPU use was capped.
- An SSH public key for the installed guest. The installer requires it and disables SSH passwords.

Verify newly downloaded media against Gentoo's signed checksum files first; see the
[Gentoo Handbook's verification procedure](https://wiki.gentoo.org/wiki/Handbook:AMD64/Installation/Stage).
The repo's [`config/inputs.sha256`](../config/inputs.sha256) pins the two local archives used here so
the launcher catches later corruption or replacement. A local hash pin does not establish release
authenticity. For different archives, set `GENTOO_ISO_SHA256` and `GENTOO_STAGE3_SHA256` to values
obtained from verified Gentoo checksums; the launcher refuses media with no expected hash. The guest
installer checks the stage3 again; for a differently named archive, pass the same value as
`STAGE3_SHA256` inside the guest.

## 1. Prepare a fresh VM on the host

From the repository root:

```sh
umask 077
mkdir -p qemu-run
chmod 700 qemu-run
qemu-img create -f qcow2 qemu-run/gentoo-musl-llvm.qcow2 60G
bsdtar -xOf install-amd64-minimal-20260531T160106Z.iso boot/gentoo > qemu-run/gentoo-kernel
bsdtar -xOf install-amd64-minimal-20260531T160106Z.iso boot/gentoo.igz > qemu-run/gentoo-initrd.igz
cp ~/.ssh/id_ed25519.pub qemu-run/authorized_keys
scripts/launch-vm.sh
```

On a shared server, cap the **host** CPU used by QEMU when launching any of the
VM scripts. For example, replace the last command with
`nice -n 10 taskset -c 10,11 env GENTOO_CPUS=2 scripts/launch-vm.sh` after choosing
two suitable physical cores for that host. `GENTOO_CPUS` controls the virtual CPU
count; the `taskset` mask limits where all QEMU threads can run. The 2026-10-25
validation VM was initially restricted to one host logical CPU, then raised to
two distinct physical cores while its LLVM rebuild remained active.
The VM launchers reject `GENTOO_CPUS` outside 1–2, and `install.sh`
and `prepare-luks-source.sh` reject kernel job counts outside 1–2. The
launcher itself confines QEMU threads to at most two host CPUs. Set
`GENTOO_HOST_CPUSET` or use `taskset` when you need specific cores on a shared host.
`config/make.conf` defaults to two build jobs and one concurrent Portage job; set
`GENTOO_BUILD_JOBS` and `GENTOO_EMERGE_JOBS` through `/etc/portage/hardware.conf`;
pass `GENTOO_KERNEL_JOBS=1` to use fewer kernel jobs. Neither guest job setting caps total
host CPU as reliably as the QEMU process affinity.
The cap slows package builds substantially and keeps the rest of a shared host
available. Apply the same prefix to `launch-disk.sh`, `launch-migration.sh`, and
`launch-secure-disk.sh` during later stages on that host.

The installation and migration QEMU launchers use Virtio 1 PCI devices explicitly. The
final static VM kernel sets `CONFIG_VIRTIO_PCI_LEGACY=n`; the old implicit
`-drive if=virtio` device cannot boot it. If QEMU rejects `disable-legacy=on`,
update the host QEMU before using that kernel. The installed and Secure Boot
launchers keep the disk on PCI slot `00:07.0` so existing OVMF boot entries
continue to point at the same device. Verify `1af4:1042` for the disk and
`1af4:1041` for the NIC inside the guest.

The launcher keeps its runtime directory private, creates writable OVMF variables there, and derives the live CD label from the
ISO filename. Set `GENTOO_LIVE_LABEL` if your ISO uses a different label. `GENTOO_RUNTIME_DIR` places
the disk, firmware variables, sockets, logs, and public key in a separate directory for an isolated
run; put `authorized_keys` there when using this option. Both launchers lock that runtime directory
and refuse a disk already open by an older or manual QEMU process. The active 2026-10-25
live VM predates the lock; the `fuser` guard was tested against its open qcow2 without
starting another VM. Each launcher also rejects linked or unowned disk/OVMF state files
and sets owner-only `0600` permissions before boot. The launcher creates
a temporary read-only 9p share containing the installer files under `config/` and `scripts/`, the
selected stage3, and the public key. It removes that share when QEMU exits. Host private keys and
other repository files are not exported. The launcher waits for QEMU before removing the share,
including when its own shell receives a termination signal; deleting the share during an active
install would break later helper copies. If you select a different stage3 filename, set
`STAGE3=/mnt/hostshare/<filename>` in the guest when invoking the installer.
A forced kill of the launcher can leave a private `hostshare.*` directory behind;
inspect the runtime and remove that stale directory only after QEMU has exited.

## 2. Enter the live environment

In another terminal, start the serial bridge:

```sh
python3 scripts/vmctl.py
```

Read `qemu-run/serial.log` and send input with `printf 'command\n' > qemu-run/vmctl.cmd`. The live ISO
root account may need a temporary password before SSH is available. The installer itself uses the
serial console and requires no live SSH. Mount the read-only 9p share in the **guest**:

```sh
mkdir -p /mnt/hostshare
mount -t 9p -o trans=virtio,version=9p2000.L hostshare /mnt/hostshare
ls /mnt/hostshare/config/make.conf /mnt/hostshare/authorized_keys
```

The host `qemu-run/authorized_keys` file is ignored by Git. It is a public key, but it still
identifies the operator of this VM; keep it local. The launcher copies it to the share root.

## 3. Install inside the guest

Check inputs and the actual guest disk first. The preflight does not write to the disk:

```sh
bash /mnt/hostshare/scripts/install.sh --disk /dev/vda --preflight
lsblk -o NAME,SIZE,TYPE,MOUNTPOINTS /dev/vda
bash /mnt/hostshare/scripts/install.sh --disk /dev/vda --wipe
```

`--wipe` destroys the specified **guest** disk. The script refuses a disk with mounted filesystems or
a host outside QEMU. It requires the stage3 and public key, writes UUID-based fstab and the hardened
GRUB command line,
installs the SSH key, rebuilds `@world` under the final LTO flags, and leaves SELinux **permissive** for
first-boot AVC review. It copies the enforcing helper to `/root/selinux-setup/` in the guest. The
installer logs to `/var/log/hostile-install.log` on the target disk and does not automatically reboot
or flip to enforcing. It excludes the historical KDE attempt
and optional overlays in `config/experiments/`; the KDE flags enable X contrary to the no-X11 base.
The VM install also builds nftables, installs a default-deny `inet` input policy,
and enables `gentooshit-firewall`. Its SSH allow rule is pinned to QEMU's
`10.0.2.2` gateway; use the console if a local network change prevents SSH access.
After booting the installed guest through SSH, run
`/root/verify-vm-firewall.sh` to check the loaded IPv4/IPv6 table, default
policies, and a counted SSH packet through the intended management rule.
On the current tree, the boot-tooling merge also uses command-scoped `FEATURES=-test` because global
tests pull `xorg-server` into that dependency graph. The global setting remains in `make.conf`.
After `@world`, the installer reconciles a protected pambase `system-login`
update and checks that the active stack has SELinux close/open session hooks,
`pam_xdg`, and a private umask. It saves the replaced file under
`/root/selinux-setup/`. Review the recorded backup and any other pending
Portage configuration updates before treating the disk as ready for boot.
The installer resets `/etc/portage` and copied SELinux helper ownership to
root after reading the 9p share; the host user's numeric UID must not become
the future desktop user's ownership of system configuration.

If a package build fails, save its Portage log, fix the cause, then shut down the live guest and boot
the same qcow2 again. Mount the 9p share and run:

```sh
bash /mnt/hostshare/scripts/install.sh --disk /dev/vda --resume
```

Resume verifies the existing partition types and reruns the chroot stages without reformatting,
unpacking stage3, or replacing an existing Gentoo tree. Package merges are retried, so review the
previous failure before resuming. A completed full-LTO `@world` rebuild is recorded with a digest
of the package configuration, selected profile, Gentoo tree timestamp, and world set. It hashes
the active `/etc/portage` files, including `hardware.conf` and local overrides, by stable guest
paths so a new temporary 9p share path does not invalidate the stamp; a later `--resume` skips that
same completed rebuild while still running post-build setup. If that rebuild was interrupted,
the installer resumes Portage's saved merge list only when it identifies the unfinished emptytree
`@world` run and the inputs match; otherwise it starts a fresh graph. Portage's `--resume` reuses
the original emerge options. The guest partitions must be unmounted when you invoke the installer
again.
`--resume` is only for the **initial** install while the target is not yet
past targeted/Permissive SELinux. Before enabling swap or changing installed
files, it mounts the existing ext4 root read-only without journal replay and
checks `/etc/selinux/config`; after a normal mount it checks again in case
journal replay changed the visible state. It rejects strict, enforcing,
other policies, malformed or linked configurations. Do not use this installer
to update a completed strict/Enforcing guest; follow the relevant update
procedure instead. The [live ISO rejection trial](../artifacts/selinux-postmerge-hook-20261026.md#2026-10-29-initial-install-resume-boundary)
used a disposable clone of the completed plain disk and left swap off and
the target root unmounted.

## 4. Boot and verify

Shut down the live VM, then boot the installed disk:

```sh
scripts/launch-disk.sh
scripts/pin-guest-hostkey.sh --fingerprint 'SHA256:REPLACE_WITH_43_CHARACTERS_FROM_SERIAL'
scripts/gssh 'uname -a; ldd --version; clang --version; cat /proc/1/comm; sestatus; rc-status'
```

Replace the placeholder with the installed guest's Ed25519 host-key fingerprint printed at the
end of `install.sh` on the VM's serial console. Pin it only after checking that independent
serial value; the pinning helper rejects a key returned by SSH with a different fingerprint.
`scripts/gssh` requires this pin and accepts only an Ed25519 host key. During a live ISO install,
OpenSSH's post-install restart can switch SSH from the live environment to the target chroot,
which has a different host key. Verify the new target fingerprint over serial before removing
the old known-host entry and pinning the new one.

Use `GENTOO_DISPLAY=gtk scripts/launch-disk.sh` for an interactive QEMU window when the host has a
graphical session. The default remains headless with serial and SSH access; both modes attach a
virtio GPU and input devices.
The disk launcher also exposes a virtual HDA audio device. Its default QEMU backend is silent;
set `GENTOO_AUDIO_BACKEND=pipewire` when the host has a PipeWire session and you want audible output.

For the unprivileged Wayland desktop, open a root SSH shell with `scripts/gssh`, set a console
password with `passwd desktop`, then log in as `desktop` in the QEMU window and run
`start-gentoo-desktop`. The installer creates its `seat` membership and `XDG_RUNTIME_DIR` PAM
hook. It does not grant sudo or enable autologin.

`scripts/gssh` uses your SSH agent. Set `GENTOO_SSH_KEY` if the matching private key is elsewhere.
Host keys are pinned in `qemu-run/guest_known_hosts`. If you replace the guest image, remove
its old entry with `ssh-keygen -R '[127.0.0.1]:2224' -f qemu-run/guest_known_hosts` only after
verifying the replacement fingerprint on the serial console, then run the pinning helper again.

Review boot logs and AVC denials. For the stricter policy, shut down the verified
targeted/permissive guest and take a powered-off checkpoint if you need rollback
(see [checkpoint example](#5-powered-off-checkpoints)). Restart it, run
`/root/selinux-setup/stage-strict.sh`, reboot into strict/permissive, and review AVCs and
login/desktop behavior there. Then run `/root/selinux-setup/setup-enforcing.sh` **inside the guest** under the loaded strict
policy and reboot again. The helper loads only its reviewed runtime/build
modules. Review current AVC denials before selectively granting permissions.
Both transition helpers require the installer-generated, root-owned
`/etc/tmpfiles.d/gentooshit-user-runtime.conf`. They stop before relabeling
if it is missing, linked, writable by another user, or inconsistent with the
actual desktop UID. A [targeted-to-strict replay](../artifacts/selinux-postmerge-hook-20261026.md#2026-10-29-targeted-to-strict-replay)
showed why: an older snapshot without it reached strict/Permissive with
`/run/user/1000` labeled `var_run_t` until the rule was installed.
The historical
[`qa_local` module](../artifacts/qa-local-legacy-20261025.te) is archived and
the current transition helpers refuse to proceed if it is already present in
the strict policy store. Inspect and remove such a legacy module before
trying the transition again; do not treat its old allow rules as a fix for
stale installed file labels. Keep the VM
permissive until these checks pass; see [04-selinux.md](04-selinux.md).
After that reboot, run `/root/verify-hostile.sh`; it checks the actual libc, compiler selection, kernel
hardening, SELinux domain, absence of Xorg/PulseAudio/systemd, key-only SSH, and relevant services.
The current installer places `/root/verify-home-boundary.sh` beside it; the
final verifier checks home labels, confined login mapping, and the SSH read
rule through that helper. A missing helper fails this check.
See [04-selinux.md](04-selinux.md) for the expected `sysadm_u:sysadm_r:sysadm_t` context and the
policy-review steps.

Once strict/enforcing is verified, [04-selinux.md](04-selinux.md) describes the final kernel rebuild
that removes the SELinux disable and permissive toggles. Boot that distinct `-strict` kernel and run
`/root/verify-hostile.sh --final-kernel`; keep a powered-off checkpoint from before the rebuild until that check passes.
The [later recheck](../artifacts/selinux-postmerge-hook-20261026.md#2026-10-28-recheck-of-the-older-musl-source-image)
found that a verifier already installed in an old VM can miss newly detected
label errors. On a reused source image, run both current repository checks
over the pinned SSH connection as well:

```sh
scripts/verify-current-plain-guest.sh --final-kernel
```

A disposable reflink of the recorded old image failed this current check.
Relabeling its installed paths and rebooting made that clone pass the then-current
temporary-label verifier. A [2026-10-29 full policy-context sweep](../artifacts/selinux-postmerge-hook-20261026.md#2026-10-29-full-installed-context-sweep)
found 150 more mislabeled installed paths; the current wrapper also checks
these. The wrapper sends the current verifier and home-boundary helper to a
private `/run` directory and removes them afterward; it does not rely on the
guest's installed copies. Review any new failures on an older image.
The [tested repair helper](../scripts/reconcile-installed-selinux-labels.sh)
has explicit `--check` and `--apply` modes for an already booted
strict/Enforcing source; reboot and run the current wrapper again after
repairing a clone.

## 5. Powered-off checkpoints

The historical VM used internal qcow2 snapshots at policy transitions. On
this Btrfs host, later experiments used reflink copies: they share unchanged
disk extents and let us delete a trial without editing the source qcow2's
snapshot table. With the guest powered off, this is the command for one
rollback point before a risky transition:

```sh
test ! -e qemu-run/rollback-before-strict.qcow2 && test ! -L qemu-run/rollback-before-strict.qcow2
cp --reflink=always -- qemu-run/gentoo-musl-llvm.qcow2 qemu-run/rollback-before-strict.qcow2
qemu-img check qemu-run/rollback-before-strict.qcow2
```

This requires a reflink-capable filesystem; a full copy uses real disk space.
Keep only checkpoints you still need for rollback, and remove disposable
copies after the next boot and verifier pass. A reflink's apparent qcow2 size
is not its unique Btrfs usage; `btrfs filesystem du -s` shows both. The
host SSH port defaults to `2224`; set
`GENTOO_SSH_PORT` to change it for both launchers and `scripts/gssh`.

## Separate encrypted Secure Boot image

After the plain source VM has finished and is powered off, use
[12-secureboot-luks.md](12-secureboot-luks.md) to create a second disk with LUKS2 root, a signed
UKI, and a VM-owned PK/KEK/db key hierarchy. The source image stays plaintext until explicitly
disposed of; the secure migration launcher refuses to open it while another QEMU process uses it.
