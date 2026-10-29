#!/usr/bin/env bash
###############################################################################
# Reproducible install: hostile musl/LLVM/hardened/SELinux/Wayland Gentoo VM
#
# RUN INSIDE the Gentoo minimal live ISO (booted in QEMU), as root.
# Assumes the stage3 musl-llvm-openrc tarball + this repository are reachable
# (here via a 9p mount at /mnt/hostshare). Requires an explicit disk and action.
#
# This builds the hardened base and leaves SELinux permissive for AVC review:
#   full -flto, -O3, CET, stack-clash, auto-var-init, zero-call-regs (E16);
#   a clang KCFI/LTO hardened kernel (kernel-base.fragment + kernel-hardened.fragment);
#   KSPP sysctl. Stage strict policy, review AVCs, then run the enforcing helper.
# The canonical config files live in this repository's config/ directory.
# Deviations are documented in docs/07-exceptions.md (E1..E22).
###############################################################################
set -euo pipefail
REPO="${REPO:-/mnt/hostshare}"
STAGE3="${STAGE3:-$REPO/stage3-amd64-musl-llvm-openrc-20260614T170130Z.tar.xz}"
G="${TARGET_ROOT:-/mnt/gentoo}"
AUTHORIZED_KEYS_FILE="${AUTHORIZED_KEYS_FILE:-$REPO/authorized_keys}"
KERNEL_JOBS="${GENTOO_KERNEL_JOBS:-2}"
[[ "$KERNEL_JOBS" =~ ^[12]$ ]] || { echo 'GENTOO_KERNEL_JOBS must be 1 or 2' >&2; exit 2; }

usage() {
  echo "Usage: $0 --disk /dev/vdX [--preflight | --wipe | --resume]" >&2
  echo "--wipe partitions the disk; --resume uses existing partitions; --preflight only checks inputs." >&2
}

DISK=""; ACTION=""
while (($#)); do
  case "$1" in
    --disk) [[ $# -ge 2 ]] || { usage; exit 2; }; DISK="$2"; shift 2 ;;
    --preflight|--wipe|--resume) [[ -z "$ACTION" ]] || { usage; exit 2; }; ACTION="$1"; shift ;;
    *) usage; exit 2 ;;
  esac
done
[[ -n "$DISK" && -n "$ACTION" ]] || { usage; exit 2; }
[[ $EUID -eq 0 ]] || { echo "Run as root inside the live guest" >&2; exit 1; }
if [[ ! -r /sys/class/dmi/id/sys_vendor ]] || ! grep -qi QEMU /sys/class/dmi/id/sys_vendor; then
  echo "Refusing to run outside a QEMU guest" >&2; exit 1
fi
[[ -b "$DISK" ]] || { echo "Not a block device: $DISK" >&2; exit 1; }
DISK="$(readlink -f "$DISK")"
[[ "$(lsblk -dnro TYPE "$DISK")" == disk ]] || { echo "Expected a whole disk: $DISK" >&2; exit 1; }
[[ "$(lsblk -bdnro SIZE "$DISK")" -ge 42949672960 ]] || {
  echo 'Disk is smaller than 40 GiB; the full-LTO world rebuild needs more space' >&2; exit 1
}
mounts="$(lsblk -nrpo MOUNTPOINTS "$DISK")"
if grep -q '[^[:space:]]' <<<"$mounts"; then
  echo "Refusing a disk with mounted filesystems: $DISK" >&2; exit 1
fi
[[ -f "$REPO/config/make.conf" ]] || { echo "Repository config missing" >&2; exit 1; }
if [[ "$ACTION" != --resume && ! -f "$STAGE3" ]]; then
  echo "Stage3 missing: $STAGE3" >&2; exit 1
fi
if [[ "$ACTION" != --resume ]]; then
  expected="${STAGE3_SHA256:-$(awk -v name="$(basename "$STAGE3")" '$2 == name {print $1}' "$REPO/config/inputs.sha256")}"
  [[ "$expected" =~ ^[0-9a-fA-F]{64}$ ]] || {
    echo "No pinned stage3 SHA-256; set STAGE3_SHA256 from verified Gentoo checksums" >&2; exit 1
  }
  printf '%s  %s\n' "$expected" "$STAGE3" | sha256sum -c --status - || {
    echo "Stage3 SHA-256 mismatch: $STAGE3" >&2; exit 1
  }
fi
[[ -s "$AUTHORIZED_KEYS_FILE" ]] || { echo "Put a public key in $AUTHORIZED_KEYS_FILE" >&2; exit 1; }
if mountpoint -q "$G"; then
  echo "$G is already mounted" >&2; exit 1
fi
echo "Target disk: $DISK ($(lsblk -dnro SIZE "$DISK")); stage3: $STAGE3; key: $AUTHORIZED_KEYS_FILE"
[[ "$ACTION" != --preflight ]] || exit 0

P=""; case "$DISK" in *[0-9]) P=p ;; esac   # nvme/loop need a 'p' before the partition number
ESP="${DISK}${P}1"; SWAP="${DISK}${P}2"; ROOT="${DISK}${P}3"

############################ 1. partition + format ############################
if [[ "$ACTION" == --wipe ]]; then
  sgdisk --zap-all "$DISK"
  sgdisk -n1:0:+512M -t1:ef00 -c1:ESP \
         -n2:0:+8G   -t2:8200 -c2:swap \
         -n3:0:0     -t3:8300 -c3:root "$DISK"
  partprobe "$DISK"
  udevadm settle
  mkfs.vfat -F32 -n ESP "$ESP"
  mkswap -L swap "$SWAP"
  mkfs.ext4 -F -q -L root "$ROOT"
else
  [[ "$(blkid -s TYPE -o value "$ESP")" == vfat &&
     "$(blkid -s TYPE -o value "$SWAP")" == swap &&
     "$(blkid -s TYPE -o value "$ROOT")" == ext4 ]] || {
    echo "Existing partitions do not match ESP(vfat), swap, root(ext4)" >&2; exit 1
  }
fi
############################ 2. unpack stage3 #################################
if [[ "$ACTION" == --resume ]]; then
  # A completed strict/enforcing guest must never be reset to the initial
  # targeted/permissive state by the interrupted-install recovery path. The
  # first read-only mount avoids journal replay and precedes swap activation.
  mkdir -p "$G"
  mount -o ro,noload "$ROOT" "$G"
  if ! "$REPO/scripts/check-install-resume-selinux.sh" --root "$G"; then
    umount "$G"
    exit 1
  fi
  umount "$G"
fi
mkdir -p "$G" && mount "$ROOT" "$G"
if [[ "$ACTION" == --resume ]]; then
  # Recheck after a normal mount, where ext4 may have replayed its journal.
  if ! "$REPO/scripts/check-install-resume-selinux.sh" --root "$G"; then
    umount "$G"
    exit 1
  fi
fi
if ! swapon --show=NAME --noheadings | grep -Fxq "$SWAP"; then
  swapon "$SWAP"
fi
if [[ "$ACTION" == --wipe ]]; then
  tar xpf "$STAGE3" -C "$G" --xattrs-include='*.*' --numeric-owner
  progress_dir="$G/var/lib/gentooshit-install"
  [[ -d $G/var && ! -L $G/var && -d $G/var/lib && ! -L $G/var/lib &&
     ! -e $progress_dir && ! -L $progress_dir ]] || {
    echo 'Stage3 has an unsafe install-progress path' >&2; exit 1
  }
  install -d -m 700 "$progress_dir"
  install -m 600 /dev/null "$progress_dir/initial-install-in-progress"
  printf 'initial-install-v1\n' > "$progress_dir/initial-install-in-progress"
fi
# profile is already default/linux/amd64/23.0/musl/llvm (clang/lld/llvm-ar set by profile)
install -d -m 700 "$G/var/log"
touch "$G/var/log/hostile-install.log"
chmod 600 "$G/var/log/hostile-install.log"
exec > >(tee -a "$G/var/log/hostile-install.log") 2>&1

############################ 3. chroot prep + fstab #########################
cp --dereference /etc/resolv.conf "$G/etc/"
mount --types proc /proc "$G/proc"
mount --rbind /sys "$G/sys"; mount --make-rslave "$G/sys"
mount --rbind /dev "$G/dev"; mount --make-rslave "$G/dev"
mount --bind /run "$G/run"; mount --make-slave "$G/run"
mkdir -p "$G/boot" && mount "$ESP" "$G/boot"   # REQUIRED: mount-boot.eclass guard
ROOT_UUID="$(blkid -s UUID -o value "$ROOT")"
ESP_UUID="$(blkid -s UUID -o value "$ESP")"
SWAP_UUID="$(blkid -s UUID -o value "$SWAP")"
[[ -n "$ROOT_UUID" && -n "$ESP_UUID" && -n "$SWAP_UUID" ]] || { echo 'Missing filesystem UUID' >&2; exit 1; }
cat > "$G/etc/fstab" <<EOF
UUID=$ROOT_UUID / ext4 noatime 0 1
UUID=$ESP_UUID /boot vfat noatime,nosuid,nodev,noexec,umask=0077 0 2
UUID=$SWAP_UUID none swap sw 0 0
EOF

############################ 4. make.conf + portage overrides ################
# The full hardened make.conf (full -flto, -O3, CET, stack-clash, auto-var-init,
# zero-call-regs, FORTIFY=3; RELRO/BIND_NOW/noexecstack/separate-code LDFLAGS).
# See config/make.conf and docs/02-configuration.md. The historical bring-up
# used ThinLTO first; this clean install starts with the final full LTO flags.

# All the documented portage overrides (the exceptions), shipped in the repository:
#   profile/use.mask (-selinux, E10); package.use (grub -device-mapper E4,
#   *-elogind E14/E15, selinux python bindings); package.env + env/notest.conf
#   (per-package FEATURES=-test, E5-E8); bashrc
#   (net-tools ROSE off, E17); repos.conf.
# A resumed disk may contain historical patches no longer valid on this tree.
rm -f "$G/etc/portage/patches/sys-libs/libselinux/0001-musl-no-stat64.patch" \
      "$G/etc/portage/patches/sys-auth/elogind/0001-musl-sys-stat.patch" \
      "$G/etc/portage/package.use/qa-kde" \
      "$G/etc/portage/repos.conf/eselect-repo.conf"
cp -a "$REPO/config/etc-portage/." "$G/etc/portage/"
# The sourced hardware override is intentionally absent from repository
# inputs so a later --resume cannot overwrite a machine's local choices.
hardware_conf="$G/etc/portage/hardware.conf"
[[ ! -L "$hardware_conf" ]] || { echo 'hardware.conf must not be a symlink' >&2; exit 1; }
if [[ ! -e "$hardware_conf" ]]; then
  install -m 600 /dev/null "$hardware_conf"
fi
[[ -f "$hardware_conf" ]] || { echo 'hardware.conf must be a regular file' >&2; exit 1; }
cp "$REPO/config/make.conf" "$G/etc/portage/make.conf"
# The read-only 9p share is owned by the host user. cp -a also preserves that
# numeric UID on the destination, which could hand a future guest UID 1000
# control over Portage. Reset even pre-existing destination entries on resume.
chown -Rh root:root "$G/etc/portage"
chmod -R go-w "$G/etc/portage"
chmod 600 "$hardware_conf"
# sandbox write for the SELinux fscreate procfs path (E13):
mkdir -p "$G/etc/sandbox.d"
echo 'SANDBOX_WRITE="/proc/self/attr/:/proc/thread-self/attr/"' > "$G/etc/sandbox.d/30selinux-attr"

############################ 5. sync + base config ###########################
if [[ "$ACTION" == --wipe || ! -d "$G/var/db/repos/gentoo/profiles" ]]; then
  chroot "$G" /bin/bash -lc 'emerge-webrsync'
else
  echo "Using existing Gentoo tree on resumed disk"
fi
printf 'C.UTF-8 UTF-8\n' > "$G/etc/locale.gen"
ln -sf /usr/share/zoneinfo/UTC "$G/etc/localtime"

############################ 6. boot tooling + hardened kernel ###############
chroot "$G" /bin/bash -lc 'FEATURES="-test" emerge --keep-going=y sys-kernel/gentoo-sources sys-kernel/installkernel \
    sys-boot/grub sys-boot/efibootmgr sys-fs/dosfstools sys-apps/diffutils dev-vcs/git'
chroot "$G" /bin/bash -lc 'eselect kernel set 1'
cp "$REPO/config/kernel-base.fragment" "$REPO/config/kernel-hardened.fragment" \
   "$REPO/config/kernel-enforcing.fragment" "$REPO/config/kernel-crypt.fragment" "$G/root/"
# clang build (LLVM=1); merge the base virtio/SELinux fragment AND the v2 hardened
# fragment (KCFI: CONFIG_CFI, LTO_CLANG, lockdown LSM, KSPP, IOMMU strict, KFENCE).
chroot "$G" /usr/bin/env KERNEL_JOBS="$KERNEL_JOBS" /bin/bash -lc 'cd /usr/src/linux && make LLVM=1 defconfig \
    && ./scripts/kconfig/merge_config.sh -m .config /root/kernel-base.fragment /root/kernel-hardened.fragment \
    && make LLVM=1 olddefconfig \
    && for option in CONFIG_VIRTIO_BLK=y CONFIG_EXT4_FS=y CONFIG_DRM_VIRTIO_GPU=y \
         CONFIG_VIRTIO_INPUT=y CONFIG_HW_RANDOM_VIRTIO=y CONFIG_INPUT_EVDEV=y CONFIG_FRAMEBUFFER_CONSOLE=y \
         CONFIG_SND_HDA_INTEL=y CONFIG_SND_HDA_GENERIC=y \
         CONFIG_NF_TABLES=y CONFIG_NF_TABLES_INET=y CONFIG_NFT_CT=y \
         CONFIG_SECURITY_SELINUX=y CONFIG_LTO_CLANG=y CONFIG_LTO_CLANG_THIN=y CONFIG_CFI=y; do \
         grep -qx "$option" .config || { echo "Kernel option missing: $option" >&2; exit 1; }; \
       done \
    && for symbol in PCMCIA CARDBUS YENTA AGP X86_IOPL_IOPERM; do \
         grep -qx "# CONFIG_$symbol is not set" .config || { echo "Legacy kernel option remained enabled: CONFIG_$symbol" >&2; exit 1; }; \
      done \
    && { grep -qx "# CONFIG_DRM_I915 is not set" .config || { echo "Unused i915 driver remains enabled" >&2; exit 1; }; } \
    && make LLVM=1 -j"$KERNEL_JOBS" \
    && make LLVM=1 modules_install && make LLVM=1 install'

############################ 7. bootloader (hardened cmdline) ###############
# /etc/default/grub GRUB_CMDLINE_LINUX: serial console, SELinux LSM, and the full
# KSPP + CPU-mitigation + lockdown command line:
#   console=tty0 console=ttyS0,115200 lsm=landlock,lockdown,yama,selinux
#   lockdown=confidentiality mitigations=auto,nosmt spectre_v2=on spec_store_bypass_disable=on
#   l1tf=full,force mds=full,nosmt tsx=off tsx_async_abort=full,nosmt mmio_stale_data=full,nosmt
#   retbleed=auto,nosmt gather_data_sampling=force slab_nomerge init_on_alloc=1 init_on_free=1
#   randomize_kstack_offset=on pti=on vsyscall=none debugfs=off
sed -i '/^GRUB_CMDLINE_LINUX_DEFAULT=/d; /^GRUB_CMDLINE_LINUX=/d' "$G/etc/default/grub"
cat >> "$G/etc/default/grub" <<'EOF'
GRUB_CMDLINE_LINUX_DEFAULT="console=tty0 console=ttyS0,115200"
GRUB_CMDLINE_LINUX="lsm=landlock,lockdown,yama,selinux lockdown=confidentiality mitigations=auto,nosmt spectre_v2=on spec_store_bypass_disable=on l1tf=full,force mds=full,nosmt tsx=off tsx_async_abort=full,nosmt mmio_stale_data=full,nosmt retbleed=auto,nosmt gather_data_sampling=force slab_nomerge init_on_alloc=1 init_on_free=1 randomize_kstack_offset=on pti=on vsyscall=none debugfs=off"
EOF
chroot "$G" /bin/bash -lc 'grub-install --target=x86_64-efi --efi-directory=/boot --removable --boot-directory=/boot'
chroot "$G" /bin/bash -lc 'grub-mkconfig -o /boot/grub/grub.cfg'

############################ 8. sysctl hardening #############################
# KSPP-style runtime hardening + perf tuning (applies to both images):
mkdir -p "$G/etc/sysctl.d"
cp "$REPO/config/sysctl-hardening.conf" "$G/etc/sysctl.d/99-hardening.conf"
install -d -m 755 "$G/etc/modprobe.d"
install -m 644 "$REPO/config/modprobe.d/hostile-vm.conf" "$G/etc/modprobe.d/99-hostile-vm.conf"
install -d -m 755 "$G/etc/tmpfiles.d"
install -m 644 "$REPO/config/tmpfiles-home.conf" "$G/etc/tmpfiles.d/home.conf"

############################ 9. services + root + ssh #######################
echo 'hostname="gentoo-hostile"' > "$G/etc/conf.d/hostname"
# New user homes and files must be private even before SELinux is enforcing.
# The tmpfiles override above stops systemd-tmpfiles-setup from resetting
# /home to its upstream 0755 default during every OpenRC boot.
chmod 0711 "$G/home"
sed -i -E 's/^[[:space:]]*UMASK[[:space:]]+[0-7]+[[:space:]]*$/UMASK 077/; s/^#?HOME_MODE[[:space:]]+[0-7]+[[:space:]]*$/HOME_MODE 0700/' "$G/etc/login.defs"
grep -Eq '^UMASK[[:space:]]+077$' "$G/etc/login.defs"
grep -Eq '^HOME_MODE[[:space:]]+0700$' "$G/etc/login.defs"
install -d -m 700 "$G/root/.ssh"
install -m 600 "$AUTHORIZED_KEYS_FILE" "$G/root/.ssh/authorized_keys"
chroot "$G" /bin/bash -lc 'password=$(od -An -tx1 -N32 /dev/urandom | tr -d "[:space:]"); printf "root:%s\n" "$password" | chpasswd'
chroot "$G" /bin/bash -lc 'FEATURES="-test" emerge net-misc/openssh net-misc/dhcpcd net-firewall/nftables'
install -m 600 "$REPO/config/firewall/nftables-vm.conf" "$G/etc/nftables.conf"
install -m 755 "$REPO/config/firewall/gentooshit-firewall.init" "$G/etc/init.d/gentooshit-firewall"
mkdir -p "$G/etc/ssh/sshd_config.d"
cat > "$G/etc/ssh/sshd_config.d/99-hostile-vm.conf" <<'EOF'
PermitRootLogin prohibit-password
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitEmptyPasswords no
PubkeyAuthentication yes
AuthenticationMethods publickey
UsePAM yes
X11Forwarding no
AllowAgentForwarding no
PermitTunnel no
EOF
if ! grep -Eq '^Include[[:space:]]+/etc/ssh/sshd_config.d/\*' "$G/etc/ssh/sshd_config"; then
  sed -i '1i Include /etc/ssh/sshd_config.d/*.conf' "$G/etc/ssh/sshd_config"
fi
chroot "$G" /bin/bash -lc 'ssh-keygen -A && sshd -t'
echo 'Target SSH Ed25519 host-key fingerprint (for serial-verified SSH access during the build):'
chroot "$G" ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub -E sha256
if ! grep -q '^s0:' "$G/etc/inittab"; then
  printf '\ns0:12345:respawn:/sbin/agetty 115200 ttyS0 vt100\n' >> "$G/etc/inittab"
fi
chroot "$G" /bin/bash -lc 'rc-update add gentooshit-firewall boot; rc-update add sshd default; rc-update add dhcpcd default'

########################### 10. SELinux: install + permissive first #########
# selinux USE unmasked (E10). The old libselinux 3.10 musl patch is archived;
# current libselinux 3.11 already uses struct stat and lstat.
chroot "$G" /bin/bash -lc 'emerge sec-policy/selinux-base-policy sys-apps/policycoreutils \
    sys-libs/libselinux sys-apps/checkpolicy sys-apps/selinux-python sys-process/audit'
chroot "$G" /bin/bash -lc 'rc-update add auditd default'
# Gentoo targeted defaults to unconfined_u. Keep ordinary logins in user_t,
# including accounts created after this installation; root is mapped by the
# enforcing helper after the first-boot AVC review.
chroot "$G" /bin/bash -lc 'semanage login -m -s user_u __default__'
printf 'SELINUX=permissive\nSELINUXTYPE=targeted\n' > "$G/etc/selinux/config"
# Rebuild base with selinux integration WITHOUT tests (E11/E12 avoid the X11 cascade):
chroot "$G" /bin/bash -lc 'FEATURES="-test" emerge -1 sys-apps/openrc sys-apps/coreutils \
    sys-apps/util-linux sys-libs/pam sys-apps/shadow sys-apps/findutils sys-process/procps \
    net-misc/openssh sys-apps/dbus sys-apps/sysvinit'
chroot "$G" /bin/bash -lc 'setfiles -F -e /proc -e /sys -e /dev -e /run \
    /etc/selinux/targeted/contexts/files/file_contexts /'

########################### 11. PipeWire / Wayland (no X server, no elogind) #
# Refpolicy's Wayland module references user_fonts_t from the xserver *policy*
# module. Install that policy first; it does not install an Xorg server.
chroot "$G" /bin/bash -lc 'FEATURES="-test" emerge sec-policy/selinux-xserver'
chroot "$G" /bin/bash -lc 'FEATURES="-test" emerge media-video/pipewire media-video/wireplumber \
    dev-libs/wayland dev-libs/wayland-protocols sys-auth/seatd sys-auth/pam_xdg media-libs/mesa \
    gui-wm/sway gui-apps/foot gui-apps/swaybg gui-apps/wmenu sec-policy/selinux-wayland app-portage/gentoolkit'
chroot "$G" /bin/bash -lc 'for policy in targeted strict; do
    modules=$(semodule -s "$policy" -l)
    for module in pipewire seatd xserver wayland; do
      grep -qx "$module" <<< "$modules" || {
        echo "Missing $module in $policy SELinux policy store" >&2; exit 1
      }
    done
  done'
chroot "$G" /bin/bash -lc 'rc-update add dbus default; rc-update add seatd default'
# pam_xdg creates XDG_RUNTIME_DIR for OpenRC user services and Wayland. It must
# run before pam_openrc in the common login stack.
if ! grep -q 'pam_xdg\.so' "$G/etc/pam.d/system-login"; then
  sed -i '/pam_openrc\.so/i session optional pam_xdg.so notroot' "$G/etc/pam.d/system-login"
fi
if ! grep -q 'pam_umask\.so' "$G/etc/pam.d/system-login"; then
  sed -i '/pam_openrc\.so/i session optional pam_umask.so umask=0077 nousergroups' "$G/etc/pam.d/system-login"
fi
grep -q 'pam_xdg\.so' "$G/etc/pam.d/system-login" || {
  echo 'Could not configure pam_xdg in system-login' >&2; exit 1
}
grep -q 'pam_umask\.so umask=0077 nousergroups' "$G/etc/pam.d/system-login" || {
  echo 'Could not configure private session umask' >&2; exit 1
}
# A desktop must run as an unprivileged account. The random password is never
# recorded; the operator can set a known console password after SSH login.
chroot "$G" /bin/bash -lc 'if ! id -u desktop >/dev/null 2>&1; then
    useradd -m -G seat,video,audio -s /bin/bash desktop
    password=$(od -An -tx1 -N32 /dev/urandom | tr -d "[:space:]")
    printf "desktop:%s\n" "$password" | chpasswd
  fi
  chmod 700 /home/desktop
  install -d -m 700 -o desktop -g desktop /home/desktop/.ssh
  install -m 600 -o desktop -g desktop /root/.ssh/authorized_keys /home/desktop/.ssh/authorized_keys
  setfiles -F /etc/selinux/targeted/contexts/files/file_contexts /home/desktop'
desktop_uid="$(chroot "$G" id -u desktop)"
[[ "$desktop_uid" =~ ^[0-9]+$ ]] || { echo 'Invalid desktop UID' >&2; exit 1; }
sed "s/@DESKTOP_UID@/$desktop_uid/g" "$REPO/config/tmpfiles-user-runtime.conf.in" \
  > "$G/etc/tmpfiles.d/gentooshit-user-runtime.conf"
chmod 644 "$G/etc/tmpfiles.d/gentooshit-user-runtime.conf"

########################### 12. full LTO rebuild ############################
# These four installed components are intentional runtime/admin roots. An
# emerge --keep-going graph can leave them installed but outside @world;
# depclean would then offer to remove the launcher, wallpaper helper, strict
# xserver policy module, and GLSA tooling. Record them before hashing @world.
chroot "$G" /bin/bash -lc 'FEATURES="-test" emerge --noreplace \
    gui-apps/swaybg gui-apps/wmenu sec-policy/selinux-xserver app-portage/gentoolkit'
# Rebuild the whole base under the final flags. CFLAG changes are not tracked by
# -uDN and require emptytree. E11: tests would pull X11 or hit REQUIRED_USE.
# A successful emptytree rebuild is expensive. A later --resume may need to
# finish PAM, policy, or relabel work without recompiling the same world again.
# Bind the completion stamp to the package configuration, Gentoo tree timestamp,
# and world set; a changed input forces a new rebuild.
world_stamp_dir="$G/var/lib/gentooshit-install"
install -d -m 700 "$world_stamp_dir"
world_profile="$(chroot "$G" readlink -f /etc/portage/make.profile)"
[[ "$world_profile" == /* && -d "$G$world_profile" ]] || {
  echo 'Portage profile is missing' >&2; exit 1
}
world_digest="$(
  {
    # Hash the active Portage tree, including operator hardware overrides and
    # local package edits. The temporary 9p share path changes each boot and
    # must not enter the digest.
    while IFS= read -r -d '' file; do
      printf '%s\0' "${file#"$G/"}"
      if [[ -L "$file" ]]; then
        printf 'link=%s\n' "$(readlink "$file")"
      fi
      if [[ -f "$file" ]]; then
        sha256sum "$file" | cut -d' ' -f1
      fi
    done < <(find "$G/etc/portage" \( -type f -o -type l \) \
             ! -name '._cfg*' -print0 | sort -z)
    for name in var/db/repos/gentoo/metadata/timestamp.chk var/lib/portage/world; do
      file="$G/$name"
      if [[ -f "$file" ]]; then
        printf '%s\0' "$name"
        sha256sum "$file" | cut -d' ' -f1
      fi
    done
    printf 'profile=%s\n' "$world_profile"
  } | sha256sum | cut -d' ' -f1
)"
world_stamp="$world_stamp_dir/world-full-lto.sha256"
world_pending="$world_stamp_dir/world-in-progress.sha256"
if [[ -f "$world_stamp" && "$(<"$world_stamp")" == "$world_digest" ]]; then
  echo "The full-LTO @world rebuild already completed for these inputs; continuing post-build setup"
else
  # Portage preserves the unfinished merge list in mtimedb. Use it only when
  # it belongs to our unfinished emptytree @world run with identical inputs;
  # otherwise start a fresh graph rather than trusting a stale resume list.
  resume_world=0
  if [[ -f "$world_pending" && "$(<"$world_pending")" == "$world_digest" ]] && \
     python3 - "$G/var/cache/edb/mtimedb" <<'PY'
import json
import sys
try:
    with open(sys.argv[1], encoding="utf-8") as stream:
        saved = json.load(stream).get("resume", {})
    if (saved.get("favorites") != ["@world"] or
            saved.get("myopts", {}).get("--emptytree") is not True or
            not saved.get("mergelist")):
        sys.exit(1)
except (OSError, ValueError, KeyError, TypeError, AttributeError):
    sys.exit(1)
PY
  then
    resume_world=1
  fi
  printf '%s\n' "$world_digest" > "$world_pending"
  chmod 600 "$world_pending"
  if ((resume_world)); then
    echo 'Resuming the saved incomplete full-LTO @world merge list'
    chroot "$G" /bin/bash -lc 'FEATURES="-test" emerge --resume --keep-going=y'
  else
    chroot "$G" /bin/bash -lc 'FEATURES="-test" emerge -e --keep-going=y @world'
  fi
  printf '%s\n' "$world_digest" > "$world_stamp"
  chmod 600 "$world_stamp"
  rm -f -- "$world_pending"
fi

# A newer pambase can leave a protected ._cfg system-login update. The fresh
# template supplies pam_selinux close/open and pam_xdg; keeping the older active
# file would break strict-domain logins even when the package merge succeeded.
"$REPO/scripts/reconcile-pam.sh" --root "$G"

########################### 13. SELinux -> enforcing ########################
# After the first boot, review AVC denials, then run the setup helper inside the
# guest. It loads the local policy, maps root to sysadm_t, and enables enforcing.
install -d -m 700 "$G/root/selinux-setup"
cp -a "$REPO/config/selinux/." "$G/root/selinux-setup/"
chown -Rh root:root "$G/root/selinux-setup"
chmod -R go-w "$G/root/selinux-setup"
chmod 700 "$G/root/selinux-setup"
install -m 700 "$REPO/scripts/verify-guest.sh" "$G/root/verify-hostile.sh"
install -m 700 "$REPO/scripts/verify-home-boundary.sh" "$G/root/verify-home-boundary.sh"
install -m 700 "$REPO/scripts/verify-vm-firewall.sh" "$G/root/verify-vm-firewall.sh"
install -d -m 755 "$G/usr/local/sbin"
install -m 700 "$REPO/config/security-sweep.sh" "$G/usr/local/sbin/security-sweep"
install -m 700 "$REPO/scripts/prune-openrc-surface.sh" "$G/usr/local/sbin/prune-openrc-surface"
chroot "$G" /usr/local/sbin/prune-openrc-surface --apply --skip-kernel
install -d -m 755 "$G/usr/local/bin"
install -m 755 "$REPO/scripts/start-desktop.sh" "$G/usr/local/bin/start-gentoo-desktop"
install -d -m 755 "$G/etc/gentooshit"
install -m 644 "$REPO/config/sway.conf" "$G/etc/gentooshit/sway.conf"
# Portage may leave files installed after the earlier relabel with a temporary
# build context. Relabel the complete final filesystem, including these helpers.
chroot "$G" /bin/bash -lc 'setfiles -F -e /proc -e /sys -e /dev -e /run -e /mnt -e /var/tmp/portage \
    /etc/selinux/targeted/contexts/files/file_contexts /'
"$REPO/scripts/check-install-resume-selinux.sh" --root "$G"
rm -- "$G/var/lib/gentooshit-install/initial-install-in-progress"

echo "DONE. Boot targeted/permissive, review AVCs, stage strict, review again, then enforce and verify."
echo "See /root/selinux-setup/stage-strict.sh and setup-enforcing.sh; snapshot while powered off before each kernel/policy transition."
echo 'Installed guest SSH Ed25519 host-key fingerprint (record over this serial channel):'
chroot "$G" ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub -E sha256
