#!/usr/bin/env bash
# Run inside the Gentoo live ISO with a read-only plain source and a second,
# explicitly selected destination disk. The key file must live on live tmpfs.
set -euo pipefail
umask 077
REPO="${REPO:-/mnt/hostshare}"
G="${TARGET_ROOT:-/mnt/secure-gentoo}"
SOURCE=''; DEST=''; ACTION=''; ROOT_FS=ext4
usage() { echo "Usage: $0 --source /dev/vda --dest /dev/vdb [--root-fs ext4|btrfs] [--preflight|--wipe]" >&2; }
while (($#)); do
  case "$1" in
    --source) SOURCE="$2"; shift 2;;
    --dest) DEST="$2"; shift 2;;
    --root-fs) ROOT_FS="$2"; shift 2;;
    --preflight|--wipe) [[ -z "$ACTION" ]] || { usage; exit 2; }; ACTION="$1"; shift;;
    *) usage; exit 2;;
  esac
done
[[ -n "$SOURCE" && -n "$DEST" && -n "$ACTION" ]] || { usage; exit 2; }
[[ "$ROOT_FS" == ext4 || "$ROOT_FS" == btrfs ]] || { usage; exit 2; }
[[ $EUID -eq 0 && -r /sys/class/dmi/id/sys_vendor ]] && grep -qi QEMU /sys/class/dmi/id/sys_vendor || {
  echo 'Run as root inside the QEMU live ISO' >&2; exit 1
}
for disk in "$SOURCE" "$DEST"; do
  [[ -b "$disk" ]] || { echo "Not a block device: $disk" >&2; exit 1; }
done
SOURCE="$(readlink -f "$SOURCE")"; DEST="$(readlink -f "$DEST")"
[[ "$SOURCE" != "$DEST" ]] || { echo 'Source and destination are identical' >&2; exit 1; }
[[ "$(lsblk -dnro TYPE "$SOURCE")" == disk && "$(lsblk -dnro TYPE "$DEST")" == disk ]] || {
  echo 'Expected two whole disks' >&2; exit 1
}
[[ "$(lsblk -dnro RO "$SOURCE")" == 1 && "$(lsblk -dnro RO "$DEST")" == 0 ]] || {
  echo 'Source must be read-only and destination must be writable' >&2; exit 1
}
[[ "$(lsblk -bdnro SIZE "$DEST")" -ge 42949672960 ]] || {
  echo 'Destination is smaller than 40 GiB; leave room for the encrypted swapfile and later LTO builds' >&2; exit 1
}
[[ ! -e /dev/mapper/cryptroot ]] || { echo 'cryptroot mapper is already open' >&2; exit 1; }
mounts="$(lsblk -nrpo MOUNTPOINTS "$SOURCE" "$DEST")"
if grep -q '[^[:space:]]' <<<"$mounts"; then
  echo 'Both disks must be unmounted' >&2; exit 1
fi
CMDLINE_TEMPLATE="$REPO/config/secure-boot.cmdline.template"
[[ "$ROOT_FS" == ext4 ]] || CMDLINE_TEMPLATE="$REPO/config/secure-boot-btrfs.cmdline.template"
[[ -s "$CMDLINE_TEMPLATE" ]] || { echo "Missing cmdline template: $CMDLINE_TEMPLATE" >&2; exit 1; }
for tool in sgdisk partprobe udevadm blkid lsblk findmnt cryptsetup rsync sha256sum python3 \
            mkfs.vfat mkswap tune2fs e2fsck ssh-keygen mktemp mount umount; do
  command -v "$tool" >/dev/null || { echo "Missing live tool: $tool" >&2; exit 1; }
done
if [[ "$ROOT_FS" == ext4 ]]; then
  for tool in mkfs.ext4 fallocate; do command -v "$tool" >/dev/null || { echo "Missing live tool: $tool" >&2; exit 1; }; done
else
  for tool in mkfs.btrfs btrfs; do command -v "$tool" >/dev/null || { echo "Missing live tool: $tool" >&2; exit 1; }; done
  [[ -s "$REPO/config/openrc/gentooshit-btrfs-swap" && -x "$REPO/config/openrc/gentooshit-btrfs-swap" ]] || {
    echo 'Missing reviewed Btrfs swap OpenRC service' >&2; exit 1
  }
  [[ -x "$REPO/scripts/emerge-without-home.sh" ]] || {
    echo 'Missing reviewed private-home Portage launcher' >&2; exit 1
  }
fi
part() { case "$1" in *[0-9]) printf '%sp%s' "$1" "$2";; *) printf '%s%s' "$1" "$2";; esac; }
SOURCE_ROOT="$(part "$SOURCE" 3)"
SOURCE_ESP="$(part "$SOURCE" 1)"
[[ "$(blkid -s TYPE -o value "$SOURCE_ROOT")" == ext4 ]] || { echo 'Source partition 3 must be ext4' >&2; exit 1; }
[[ "$(blkid -s TYPE -o value "$SOURCE_ESP")" == vfat ]] || { echo 'Source partition 1 must be a vfat ESP' >&2; exit 1; }
[[ "$(tune2fs -l "$SOURCE_ROOT" 2>/dev/null | awk -F: '/^Filesystem state:/ {gsub(/[[:space:]]/, "", $2); print $2}')" == clean ]] || {
  echo 'Source ext4 filesystem is not clean; shut down its VM cleanly before copying' >&2; exit 1
}
KEY_FILE="${GENTOO_LUKS_KEY_FILE:-/run/secure-migrate/luks-key}"
[[ -s "$KEY_FILE" && -O "$KEY_FILE" && "$(stat -c %a "$KEY_FILE")" == 600 ]] || {
  echo 'Create a nonempty mode-600 key file on live tmpfs and set GENTOO_LUKS_KEY_FILE' >&2; exit 1
}
[[ "$(findmnt -T "$KEY_FILE" -no FSTYPE)" == tmpfs ]] || {
  echo 'LUKS key file is not on tmpfs' >&2; exit 1
}
# The encrypted copy preserves source SELinux xattrs. Probe the stopped source
# read-only before touching the destination, including for an ext4 target.
probe_dir=$(mktemp -d /run/source-selinux-probe.XXXXXXXX)
mkdir "$probe_dir/root" "$probe_dir/esp"
cleanup_source_probe() {
  local failed=0
  if findmnt -M "$probe_dir/esp" >/dev/null; then umount "$probe_dir/esp" || failed=1; fi
  if findmnt -M "$probe_dir/root" >/dev/null; then umount "$probe_dir/root" || failed=1; fi
  if [[ -e "$probe_dir/kernel-release" ]]; then
    rm -f -- "$probe_dir/kernel-release" || failed=1
  fi
  rmdir "$probe_dir/esp" 2>/dev/null || failed=1
  rmdir "$probe_dir/root" 2>/dev/null || failed=1
  rmdir "$probe_dir" 2>/dev/null || failed=1
  return "$failed"
}
trap 'cleanup_source_probe || echo "Source probe mounts need manual cleanup: $probe_dir" >&2' EXIT
mount -o ro,noload "$SOURCE_ROOT" "$probe_dir/root"
grep -qx 'SELINUXTYPE=strict' "$probe_dir/root/etc/selinux/config" &&
grep -qx 'SELINUX=enforcing' "$probe_dir/root/etc/selinux/config" || {
  echo 'Source root is not configured for strict/enforcing SELinux' >&2; exit 1
}
source_regular_file() {
  local resolved
  resolved=$(readlink -f -- "$1") || return 1
  [[ "$resolved" == "$probe_dir/root/"* && -f "$resolved" ]]
}
source_executable() {
  local candidate resolved
  for candidate in "$@"; do
    resolved=$(readlink -f -- "$candidate") || continue
    [[ "$resolved" == "$probe_dir/root/"* && -f "$resolved" && -x "$resolved" ]] && return 0
  done
  return 1
}
strict_contexts="$probe_dir/root/etc/selinux/strict/contexts/files/file_contexts"
source_regular_file "$strict_contexts" && [[ -s "$strict_contexts" ]] || {
  echo 'Source strict SELinux file contexts are missing' >&2; exit 1
}
strict_policy=0
for policy in "$probe_dir/root"/etc/selinux/strict/policy/policy.*; do
  if source_regular_file "$policy" && [[ -s "$policy" ]]; then strict_policy=1; break; fi
done
((strict_policy)) || { echo 'Source strict SELinux binary policy is missing' >&2; exit 1; }
python3 -I "$REPO/scripts/audit-source-selinux-labels.py" "$probe_dir/root"
source_bashrc="$probe_dir/root/etc/portage/bashrc"
reviewed_bashrc="$REPO/config/etc-portage/bashrc"
[[ -f "$source_bashrc" && ! -L "$source_bashrc" &&
   $(stat -c '%u:%a' "$source_bashrc") == 0:644 &&
   -f "$reviewed_bashrc" && ! -L "$reviewed_bashrc" ]] || {
  echo 'Source Portage post-merge relabel hook is missing or has unsafe metadata' >&2
  exit 1
}
source_digest=$(sha256sum "$source_bashrc")
reviewed_digest=$(sha256sum "$reviewed_bashrc")
[[ ${source_digest%% *} == "${reviewed_digest%% *}" ]] || {
  echo 'Source Portage post-merge relabel hook differs from the reviewed repository input' >&2
  exit 1
}

# Both encrypted targets need the source's boot tools and a matching strict
# kernel before any destination write. These are saved-file checks only; the
# booted source verifier still proves which kernel and policy actually ran.
source_executable "$probe_dir/root/usr/bin/dracut" "$probe_dir/root/usr/sbin/dracut" &&
source_executable "$probe_dir/root/usr/bin/cryptsetup" "$probe_dir/root/usr/sbin/cryptsetup" || {
  echo 'Source root lacks dracut or cryptsetup for encrypted boot' >&2; exit 1
}
if [[ "$ROOT_FS" == btrfs ]]; then
  source_executable "$probe_dir/root/usr/bin/btrfs" "$probe_dir/root/usr/sbin/btrfs" || {
    echo 'Source root lacks btrfs-progs for a Btrfs target' >&2; exit 1
  }
fi
mount -o ro "$SOURCE_ESP" "$probe_dir/esp"
bootable_kernel=0
for config in "$probe_dir/esp"/config-*-strict; do
  [[ -f "$config" && -s "$config" ]] || continue
  release=${config##*/config-}
  [[ "$release" =~ ^[A-Za-z0-9._+-]+$ &&
     -s "$probe_dir/esp/vmlinuz-$release" ]] || continue
  modules=$(readlink -f -- "$probe_dir/root/lib/modules/$release") || continue
  [[ "$modules" == "$probe_dir/root/"* && -d "$modules" ]] || continue
  grep -qx 'CONFIG_DM_CRYPT=y' "$config" || continue
  grep -qx 'CONFIG_CMDLINE=""' "$config" || continue
  grep -qx 'CONFIG_SECURITY_SELINUX=y' "$config" || continue
  grep -qx '# CONFIG_SECURITY_SELINUX_BOOTPARAM is not set' "$config" || continue
  grep -qx '# CONFIG_SECURITY_SELINUX_DEVELOP is not set' "$config" || continue
  grep -Eq '^(CONFIG_MODULE_SIG_FORCE=y|# CONFIG_MODULES is not set)$' "$config" || continue
  if [[ "$ROOT_FS" == ext4 ]]; then
    grep -qx 'CONFIG_EXT4_FS=y' "$config" || continue
  else
    grep -qx 'CONFIG_BTRFS_FS=y' "$config" || continue
  fi
  printf '%s\n' "$release" > "$probe_dir/kernel-release"
  if ! python3 -I "$REPO/scripts/verify-bzimage-config.py" \
      --kernel "$probe_dir/esp/vmlinuz-$release" --config "$config" \
      --uname "$probe_dir/kernel-release"; then
    echo "Source ESP kernel and config are not bound for $release" >&2
    continue
  fi
  bootable_kernel=1
  break
done
((bootable_kernel)) || {
  echo "Source ESP lacks a matching strict kernel with built-in $ROOT_FS and dm-crypt" >&2; exit 1
}
cleanup_source_probe
trap - EXIT
HEADER_BACKUP="$(dirname "$KEY_FILE")/luks-header.backup"
[[ ! -e "$HEADER_BACKUP" ]] || { echo "Refusing to replace LUKS header backup: $HEADER_BACKUP" >&2; exit 1; }
printf 'Source: %s (read-only), destination to wipe: %s, root FS: %s, key: %s\n' "$SOURCE" "$DEST" "$ROOT_FS" "$KEY_FILE"
[[ "$ACTION" == --wipe ]] || exit 0
e2fsck -fn "$SOURCE_ROOT" || { echo 'Read-only source filesystem check failed' >&2; exit 1; }

sgdisk --zap-all "$DEST"
sgdisk -n1:0:+1G -t1:ef00 -c1:ESP -n2:0:0 -t2:8309 -c2:cryptroot "$DEST"
partprobe "$DEST"; udevadm settle
ESP="$(part "$DEST" 1)"; LUKS="$(part "$DEST" 2)"
mkfs.vfat -F32 -n SECURE_ESP "$ESP"
cryptsetup luksFormat --type luks2 --cipher aes-xts-plain64 --key-size 512 \
  --hash sha256 --pbkdf argon2id --pbkdf-memory 1048576 \
  --pbkdf-parallel 2 --iter-time 3000 --batch-mode --key-file "$KEY_FILE" "$LUKS"
cryptsetup luksHeaderBackup "$LUKS" --header-backup-file "$HEADER_BACKUP"
chmod 600 "$HEADER_BACKUP"
cryptsetup open --key-file "$KEY_FILE" "$LUKS" cryptroot
trap 'sync; umount -R "$G" 2>/dev/null || true; umount /mnt/secure-btrfs-top 2>/dev/null || true; umount /mnt/plain-esp 2>/dev/null || true; umount /mnt/plain 2>/dev/null || true; cryptsetup close cryptroot 2>/dev/null || true' EXIT
if [[ "$ROOT_FS" == ext4 ]]; then
  mkfs.ext4 -F -q -L cryptroot /dev/mapper/cryptroot
else
  mkfs.btrfs -f -L cryptroot /dev/mapper/cryptroot
  install -d -m 700 /mnt/secure-btrfs-top
  mount /dev/mapper/cryptroot /mnt/secure-btrfs-top
  btrfs subvolume create /mnt/secure-btrfs-top/@
  btrfs subvolume create /mnt/secure-btrfs-top/@home
  btrfs subvolume create /mnt/secure-btrfs-top/@swap
  btrfs subvolume create /mnt/secure-btrfs-top/@snapshots
  umount /mnt/secure-btrfs-top
fi
mkdir -p /mnt/plain /mnt/plain-esp "$G"
mount -o ro,noload "$SOURCE_ROOT" /mnt/plain
mount -o ro "$SOURCE_ESP" /mnt/plain-esp
if [[ "$ROOT_FS" == ext4 ]]; then
  mount /dev/mapper/cryptroot "$G"
else
  mount -o noatime,compress=zstd:3,subvol=@ /dev/mapper/cryptroot "$G"
  # Keep private user data outside root snapshots and A/B update slots.
  install -d -m 0711 "$G/home"
  mount -o noatime,compress=zstd:3,subvol=@home,nosuid,nodev \
    /dev/mapper/cryptroot "$G/home"
  # A new subvolume initially appears as unlabeled_t to an enforcing live
  # system. Label its root before rsync sets directory ownership and times.
  if command -v getenforce >/dev/null && [[ $(getenforce) == Enforcing ]]; then
    command -v chcon >/dev/null || { echo 'Enforcing live system needs chcon' >&2; exit 1; }
    chcon --reference=/mnt/plain/home "$G/home"
  fi
fi
mkdir -p "$G/boot"
mount "$ESP" "$G/boot"
rsync -aHAXS --numeric-ids --one-file-system --info=stats2 \
  --exclude='/boot/***' --exclude='/dev/***' --exclude='/proc/***' \
  --exclude='/sys/***' --exclude='/run/***' --exclude='/tmp/***' \
  --exclude='/var/tmp/portage/***' \
  --exclude='/usr/src/linux-*/certs/signing_key.pem' \
  --exclude='/usr/src/linux/certs/signing_key.pem' /mnt/plain/ "$G/"
if [[ "$ROOT_FS" == btrfs ]]; then
  source_key_digest=$(sha256sum /mnt/plain/home/desktop/.ssh/authorized_keys)
  target_key_digest=$(sha256sum "$G/home/desktop/.ssh/authorized_keys")
  [[ $(findmnt -no FSROOT "$G/home") == /@home &&
     -s "$G/home/desktop/.ssh/authorized_keys" &&
     ${source_key_digest%% *} == "${target_key_digest%% *}" ]] || {
    echo 'The separate @home did not receive the desktop account and key' >&2; exit 1
  }
fi
# The kernel build's autogenerated module-signing private key must not become
# a root-accessible signing oracle in the encrypted runtime image.
find "$G/usr/src" -path '*/certs/signing_key.pem' -type f -delete
# This is a new VM, not a second boot of the same machine identity. A cloned
# SSH host key would let the old plaintext image impersonate the encrypted VM.
rm -f "$G"/etc/ssh/ssh_host_*_key "$G"/etc/ssh/ssh_host_*_key.pub
ssh-keygen -A -f "$G"
[[ -s "$G/etc/ssh/ssh_host_ed25519_key" ]] || { echo 'New SSH host key was not generated' >&2; exit 1; }
tr -d '-' < /proc/sys/kernel/random/uuid > "$G/etc/machine-id"
chmod 644 "$G/etc/machine-id"
install -d -m 755 "$G/var/lib/dbus"
ln -sfn /etc/machine-id "$G/var/lib/dbus/machine-id"
for directory in dev proc sys run tmp var/tmp/portage; do
  source_dir="/mnt/plain/$directory"
  [[ -d "$source_dir" ]] || { echo "Source is missing $source_dir" >&2; exit 1; }
  install -d -m "$(stat -c %a "$source_dir")" -o "$(stat -c %u "$source_dir")" \
    -g "$(stat -c %g "$source_dir")" "$G/$directory"
done
install -d -m 700 "$G/root/secure-boot"
install -m 700 "$REPO/scripts/verify-secure-guest.sh" "$G/root/verify-secure-guest.sh"
install -m 700 "$REPO/scripts/verify-home-boundary.sh" "$G/root/verify-home-boundary.sh"
copied_kernels=0
for file in /mnt/plain-esp/vmlinuz-* /mnt/plain-esp/config-*; do
  [[ -f "$file" ]] || continue
  install -m 600 "$file" "$G/root/secure-boot/$(basename "$file")"
  if [[ "$(basename "$file")" == vmlinuz-* ]]; then
    copied_kernels=$((copied_kernels + 1))
  fi
done
((copied_kernels > 0)) || { echo 'No installed kernel found on the source ESP' >&2; exit 1; }
if [[ "$ROOT_FS" == ext4 ]]; then
  [[ ! -e "$G/var/swap" ]] || { echo 'Refusing to replace an existing /var/swap' >&2; exit 1; }
  fallocate -l 8G "$G/var/swap"
  chmod 600 "$G/var/swap"
  mkswap "$G/var/swap"
else
  [[ ! -e "$G/var/lib/gentooshit-swap" ]] || { echo 'Refusing to replace an existing swap mountpoint' >&2; exit 1; }
  install -d -m 700 "$G/var/lib/gentooshit-swap"
  mount -o noatime,compress=zstd:3,subvol=@swap,nosuid,nodev,noexec \
    /dev/mapper/cryptroot "$G/var/lib/gentooshit-swap"
  btrfs filesystem mkswapfile -s 8g "$G/var/lib/gentooshit-swap/swapfile"
  chmod 600 "$G/var/lib/gentooshit-swap/swapfile"
fi
ROOT_UUID="$(blkid -s UUID -o value /dev/mapper/cryptroot)"
ESP_UUID="$(blkid -s UUID -o value "$ESP")"
LUKS_UUID="$(cryptsetup luksUUID "$LUKS")"
[[ -n "$ROOT_UUID" && -n "$ESP_UUID" && -n "$LUKS_UUID" ]] || { echo 'Missing target UUID' >&2; exit 1; }
if [[ "$ROOT_FS" == ext4 ]]; then
  cat > "$G/etc/fstab" <<EOF
UUID=$ROOT_UUID / ext4 noatime 0 1
UUID=$ESP_UUID /boot vfat noatime,nosuid,nodev,noexec,umask=0077 0 2
/var/swap none swap sw 0 0
EOF
else
  cat > "$G/etc/fstab" <<EOF
UUID=$ROOT_UUID / btrfs noatime,compress=zstd:3,subvol=@ 0 0
UUID=$ROOT_UUID /home btrfs noatime,compress=zstd:3,subvol=@home,nosuid,nodev 0 0
UUID=$ROOT_UUID /var/lib/gentooshit-swap btrfs noatime,compress=zstd:3,subvol=@swap,nosuid,nodev,noexec 0 0
UUID=$ESP_UUID /boot vfat noatime,nosuid,nodev,noexec,umask=0077 0 2
/var/lib/gentooshit-swap/swapfile none swap sw 0 0
EOF
  printf 'btrfs-home-v1\n' > "$G/etc/gentooshit-home-layout"
  chmod 600 "$G/etc/gentooshit-home-layout"
  install -d -m 755 "$G/usr/local/sbin"
  install -m 700 "$REPO/scripts/emerge-without-home.sh" \
    "$G/usr/local/sbin/gentooshit-emerge"
  # Strict policy already identifies /var/swap as swapfile_t. Give the
  # isolated Btrfs swap subvolume's file an equally narrow persistent label.
  chroot "$G" semanage fcontext -a -t swapfile_t '/var/lib/gentooshit-swap/swapfile'
  # The top-level snapshot holder is root-only but outside the mounted @
  # tree. Give it a stable policy mapping for recovery-time mounts.
  chroot "$G" semanage fcontext -a -t mnt_t '/mnt/btrfs-top/@snapshots'
  [[ -L "$G/etc/runlevels/boot/swap" ]] || { echo 'Expected the stock boot swap service before replacement' >&2; exit 1; }
  install -m 755 "$REPO/config/openrc/gentooshit-btrfs-swap" "$G/etc/init.d/gentooshit-btrfs-swap"
  chroot "$G" rc-update del swap boot
  chroot "$G" rc-update add gentooshit-btrfs-swap boot
fi
sed -e "s/__LUKS_UUID__/$LUKS_UUID/g" -e "s/__ROOT_UUID__/$ROOT_UUID/g" \
  "$CMDLINE_TEMPLATE" > "$G/root/secure-boot/boot.cmdline"
printf '%s\n' "$LUKS_UUID" > "$G/root/secure-boot/luks.uuid"
printf '%s\n' "$ROOT_UUID" > "$G/root/secure-boot/root.uuid"
chmod 600 "$G/root/secure-boot/"*
# Remove the old unsigned GRUB loader. The host signs and installs BOOTX64.EFI
# after dracut has generated an initramfs for this copied root.
find "$G/boot" -mindepth 1 -maxdepth 1 -exec rm -rf -- {} +
printf 'Encrypted root copied. LUKS UUID: %s; root FS UUID: %s\n' "$LUKS_UUID" "$ROOT_UUID"
printf 'Copy the tmpfs LUKS header backup off-guest now: %s\n' "$HEADER_BACKUP"
trap - EXIT
printf 'Target remains mounted at %s with cryptroot open for dracut and UKI installation.\n' "$G"
printf 'Build dracut initramfs in this root, then sign/install UKI before booting.\n'
printf 'Encrypted guest SSH Ed25519 host-key fingerprint (record over this serial channel):\n'
ssh-keygen -lf "$G/etc/ssh/ssh_host_ed25519_key.pub" -E sha256
