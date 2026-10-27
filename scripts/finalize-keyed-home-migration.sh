#!/usr/bin/env bash
# Finish a stopped-source, separately keyed LUKS2 home migration in the live ISO.
# The caller must have copied the old root without /home and then copied /home
# into the separately mounted target home. This script never handles key bytes.
# Fixed virtio devices and kernel release make this a VM trial, not a host installer.
set -euo pipefail
umask 077

[[ $EUID -eq 0 && $# -eq 0 ]] || {
  echo 'Run without arguments as root in the migration live ISO' >&2; exit 2
}
G=${TARGET_ROOT:-/mnt/newroot}
S=${SOURCE_ROOT:-/mnt/oldroot}
tool_dir=${GENTOO_MIGRATION_TOOLS:-/mnt/hostshare}
[[ $G == /mnt/newroot && $S == /mnt/oldroot &&
   $tool_dir == /mnt/hostshare ]] || {
  echo 'Unexpected migration paths' >&2; exit 1
}
root_source=$(findmnt -no SOURCE "$G")
home_source=$(findmnt -no SOURCE "$G/home")
[[ $(blockdev --getro /dev/vda) == 1 &&
   $(findmnt -no FSROOT "$S") == /@restored &&
   ,$(findmnt -no OPTIONS "$S"), == *,ro,* &&
   $(findmnt -no FSROOT "$G") == /@ &&
   $(findmnt -no FSROOT "$G/home") == /@home &&
   $(findmnt -no FSTYPE "$G/boot") == vfat &&
   $(readlink -f "${root_source%%\[*}") == $(readlink -f /dev/mapper/cryptroot) &&
   $(readlink -f "${home_source%%\[*}") == $(readlink -f /dev/mapper/crypthome) ]] || {
  echo 'Source or destination mount layout differs from the reviewed migration' >&2; exit 1
}
root_luks_uuid=$(cryptsetup luksUUID /dev/vdb)
home_luks_uuid=$(cryptsetup luksUUID /dev/vdc)
root_uuid=$(blkid -s UUID -o value /dev/mapper/cryptroot)
home_uuid=$(blkid -s UUID -o value /dev/mapper/crypthome)
esp_uuid=$(blkid -s UUID -o value /dev/vdd1)
root_device=$(cryptsetup status cryptroot | sed -n 's/^[[:space:]]*device:[[:space:]]*//p')
home_device=$(cryptsetup status crypthome | sed -n 's/^[[:space:]]*device:[[:space:]]*//p')
[[ $root_luks_uuid != "$home_luks_uuid" && $root_uuid != "$home_uuid" &&
   $(readlink -f "$root_device") == $(readlink -f /dev/vdb) &&
   $(readlink -f "$home_device") == $(readlink -f /dev/vdc) ]] || {
  echo 'Root and home must be distinct reviewed LUKS2 devices' >&2; exit 1
}
source_auth_hash=$(sha256sum "$S/home/desktop/.ssh/authorized_keys" | cut -d ' ' -f 1)
target_auth_hash=$(sha256sum "$G/home/desktop/.ssh/authorized_keys" | cut -d ' ' -f 1)
[[ -d $G/home/desktop/.ssh && -s $G/home/desktop/.ssh/authorized_keys &&
   $source_auth_hash == "$target_auth_hash" ]] || {
  echo 'Copied home data is missing or differs from the stopped source' >&2; exit 1
}
for script in keyed-homectl.sh emerge-with-locked-home.sh verify-keyed-home.sh; do
  [[ -s $tool_dir/$script && ! -L $tool_dir/$script ]] || {
    echo "Missing reviewed helper: $script" >&2; exit 1
  }
done
[[ ! -e $G/etc/gentooshit-home-layout &&
   ! -e $G/etc/gentooshit-home-luks.uuid &&
   ! -e $G/etc/gentooshit-home-fs.uuid ]] || {
  echo 'A home layout marker already exists; refusing to replace it' >&2; exit 1
}

install -d -m 700 "$G/var/lib/gentooshit-swap" "$G/mnt"
mountpoint -q "$G/var/lib/gentooshit-swap" ||
  mount -t btrfs -o subvol=@swap /dev/mapper/cryptroot "$G/var/lib/gentooshit-swap"
[[ $(findmnt -no FSROOT "$G/var/lib/gentooshit-swap") == /@swap ]] || {
  echo 'Swap subvolume is not @swap' >&2; exit 1
}
[[ ! -e $G/var/lib/gentooshit-swap/swapfile ]] || {
  echo 'Swapfile already exists; refusing to replace it' >&2; exit 1
}
btrfs filesystem mkswapfile -s 8g "$G/var/lib/gentooshit-swap/swapfile"
chmod 600 "$G/var/lib/gentooshit-swap/swapfile"
install -d -m 1777 "$G/tmp" "$G/var/tmp"
install -d -o 250 -g 250 -m 775 "$G/var/tmp/portage"
[[ -d $G/boot ]] || { echo 'ESP mount directory is missing' >&2; exit 1; }
chmod 711 "$G/home"

cat > "$G/etc/fstab" <<EOF
UUID=$root_uuid / btrfs noatime,compress=zstd:3,subvol=@ 0 0
/dev/mapper/crypthome /home btrfs noauto,noatime,compress=zstd:3,subvol=@home,nosuid,nodev 0 0
UUID=$root_uuid /var/lib/gentooshit-swap btrfs noatime,compress=zstd:3,subvol=@swap,nosuid,nodev,noexec 0 0
UUID=$esp_uuid /boot vfat noatime,nosuid,nodev,noexec,umask=0077 0 2
/var/lib/gentooshit-swap/swapfile none swap sw 0 0
EOF
chmod 644 "$G/etc/fstab"
printf '%s\n' btrfs-home-luks-v1 > "$G/etc/gentooshit-home-layout"
printf '%s\n' "$home_luks_uuid" > "$G/etc/gentooshit-home-luks.uuid"
printf '%s\n' "$home_uuid" > "$G/etc/gentooshit-home-fs.uuid"
chmod 600 "$G/etc/gentooshit-home-layout" "$G/etc/gentooshit-home-"{luks,fs}.uuid
install -d -m 700 "$G/usr/local/sbin"
install -m 700 "$tool_dir/keyed-homectl.sh" "$G/usr/local/sbin/gentooshit-homectl"
install -m 700 "$tool_dir/emerge-with-locked-home.sh" "$G/usr/local/sbin/gentooshit-emerge"
install -m 700 "$tool_dir/verify-keyed-home.sh" "$G/usr/local/sbin/gentooshit-verify-keyed-home"

release=7.3.0-gentoo-u20261026PAMD5B-strict
[[ -s $G/root/secure-boot/vmlinuz-$release &&
   -s $G/root/secure-boot/config-$release &&
   -d $G/lib/modules/$release ]] || {
  echo 'The reviewed strict kernel or modules did not copy' >&2; exit 1
}
printf '%s\n' "$root_luks_uuid" > "$G/root/secure-boot/luks.uuid"
printf '%s\n' "$root_uuid" > "$G/root/secure-boot/root.uuid"
sed -e "s/__LUKS_UUID__/$root_luks_uuid/g" \
    -e "s/__ROOT_UUID__/$root_uuid/g" \
    "$tool_dir/secure-boot-btrfs.cmdline.template" > "$G/root/secure-boot/boot.cmdline"
chmod 600 "$G/root/secure-boot/"{luks.uuid,root.uuid,boot.cmdline}

# A new VM identity avoids sharing the stopped source's SSH host key.
find "$G/etc/ssh" -maxdepth 1 -type f -name 'ssh_host_*' -delete
for dir in proc sys dev run; do install -d "$G/$dir"; done
mountpoint -q "$G/proc" || mount -t proc proc "$G/proc"
mountpoint -q "$G/sys" || { mount --rbind /sys "$G/sys"; mount --make-rslave "$G/sys"; }
mountpoint -q "$G/dev" || { mount --rbind /dev "$G/dev"; mount --make-rslave "$G/dev"; }
mountpoint -q "$G/run" || { mount --bind /run "$G/run"; mount --make-slave "$G/run"; }
chroot "$G" ssh-keygen -A
tr -d '-' < /proc/sys/kernel/random/uuid > "$G/etc/machine-id"
chmod 444 "$G/etc/machine-id"

[[ ! -e $G/usr/src/linux/certs/signing_key.pem ]] || {
  echo 'Private module signing key copied into the target root' >&2; exit 1
}
echo "Prepared separate root/home LUKS2 (root $root_luks_uuid, home $home_luks_uuid)."
echo 'Next: build and sign a fresh UKI, then close home before the boot test.'
