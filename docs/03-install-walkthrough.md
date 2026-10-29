# 03 · Install walkthrough

The install in order, each step with its reason. The executable form is `scripts/install.sh`. The
harder subsystems have their own pages ([04-selinux.md](04-selinux.md),
[05-wayland-pipewire.md](05-wayland-pipewire.md), [06-full-lto.md](06-full-lto.md)); this page is the
outline. The recorded first run booted the base before adding SELinux and Wayland; the current script
installs those components before its first disk boot.

1. **Partition the explicitly selected guest disk.** `--disk /dev/vda --preflight` checks inputs;
   `--disk /dev/vda --wipe` starts the destructive install. GPT: ESP 512M (vfat), swap 8G, root
   51.5G (ext4) on a 60 GiB image. ext4 is the simplest
   reliable root. The 8G swap covers full-LTO links, which use a lot of RAM, on a 16 GiB guest.
   `--resume` applies only to an interrupted initial install. Its
   [SELinux state guard](09-reproduce.md#3-install-inside-the-guest) refuses
   to reset an already strict or enforcing system to targeted/Permissive; an
   in-progress marker prevents rerunning a completed targeted/Permissive
   install as well.

2. **Unpack `stage3-amd64-musl-llvm-openrc`** to `/mnt/gentoo`. This stage3 ships musl, clang/lld, and
   OpenRC and selects the `musl/llvm` profile, so the toolchain is correct without overrides.

3. **Prepare the chroot and fstab.** Bind `/proc /sys /dev /run`, copy `resolv.conf`, mount the ESP at
   `/mnt/gentoo/boot`. `/boot` must be mounted now because grub and grub-themes use
   `mount-boot.eclass`, which refuses to install when `/boot` is not mounted. Skipping this drops grub
   from the merge without an error. Write UUID-based fstab now so pre-merge checks see `/boot`.

4. **Write `make.conf`** (see [02-configuration.md](02-configuration.md)) and run `emerge-webrsync`;
   the stage3 has no ebuild tree.

5. **Boot tooling and kernel.** `emerge gentoo-sources installkernel grub efibootmgr dosfstools git`,
   then build the kernel with `make LLVM=1` using `defconfig` plus `kernel-base.fragment` and
   `kernel-hardened.fragment` (KCFI, LTO_CLANG, lockdown, KSPP). The kernel is built with clang because
   the LLVM toolchain is the target and the kernel supports `LLVM=1`. No
   initramfs is used because virtio and ext4 are built in, so the root mounts directly. The current
   tree pulls X11 test dependencies during bootstrapping, so this merge uses command-scoped
   `FEATURES=-test` (global `FEATURES=test` remains in `make.conf`). See E4–E6 in
   [07-exceptions.md](07-exceptions.md).

6. **Bootloader.** `grub-install --removable` writes `BOOTX64.EFI`, which OVMF boots without an NVRAM
   entry. `grub-mkconfig` generates the config. The GRUB
   command line includes `console=tty0 console=ttyS0,115200 lsm=...,selinux,...`.

7. **Hostname, SSH, services.** Root gets a random unrecorded password and the
   supplied authorized public key; sshd permits key-only root login; a `ttyS0` agetty goes in
   `/etc/inittab`; `rc-update add sshd dhcpcd`. The VM also installs nftables
   and puts `gentooshit-firewall` in the earlier `boot` runlevel. Its `inet`
   table drops unsolicited IPv4/IPv6 input and forwarding, with SSH allowed
   only from QEMU's `10.0.2.2` gateway.

8. **SELinux (permissive at this stage).** Full account in [04-selinux.md](04-selinux.md). In short:
   unmask the `selinux` USE flag (E10), handle the `FEATURES=test`
   cascades (E5–E8, E11–E13), rebuild the base with `selinux`, and label the filesystem. SELinux is
   active in permissive mode at the first boot. The 3.10 libselinux musl patch (E9) is archived;
   current 3.11 source already contains the fix.

9. **Wayland and PipeWire.** See [05-wayland-pipewire.md](05-wayland-pipewire.md). Install
    pipewire, wireplumber, wayland, seatd, pam_xdg, mesa, sway, and foot with no X server and no elogind
    (seatd instead; E14/E15). Configure an unprivileged `desktop` account with a private runtime
    directory for the graphical session.

10. **Full LTO.** The current `make.conf` starts with `-flto`; the installer runs `emerge -e @world`
    to apply the final flags to the base. It then applies any protected pambase
    `system-login` update with `scripts/reconcile-pam.sh`, verifies the SELinux
    session hooks, and reapplies the private umask before the final relabel.
    See [06-full-lto.md](06-full-lto.md).

11. **First boot from disk** (`scripts/launch-disk.sh`). The recorded base boot reached OpenRC, SSH,
    musl, clang/lld, and working networking; the current path needs verification after a fresh build.

12. **Enforcing.** The installer leaves SELinux targeted/permissive for AVC review. After the first
    disk boot, run `/root/selinux-setup/stage-strict.sh`, reboot and review strict/permissive AVCs,
    then run `/root/selinux-setup/setup-enforcing.sh` and reboot to verify. The latter helper
    refuses to enforce a policy other than strict.

13. **Snapshot** the verified fresh state (`verified-musl-llvm-selinux-wayland-full-lto`). The older
    run used separate base and full-LTO snapshots because it reached those states in separate stages.
