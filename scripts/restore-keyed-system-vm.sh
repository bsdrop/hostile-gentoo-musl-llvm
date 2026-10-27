#!/usr/bin/env bash
# VM-only fixture: receive the signed root stream on a fresh LUKS2 disk and
# combine it with the stopped, separately restored home disk. Never run on a host.
set -euo pipefail
umask 077
[[ $EUID -eq 0 && $# -eq 1 && ( $1 == --wipe || $1 == --resume-after-esp ) &&
   $(cat /sys/class/dmi/id/sys_vendor) == QEMU ]] || {
  echo 'Usage: restore-keyed-system-vm.sh --wipe|--resume-after-esp (inside the reviewed live VM)' >&2
  exit 2
}
mode=$1
root=/dev/vda
home=/dev/vdb
esp=/dev/vdc
G=/mnt/newroot
share=/mnt/hostshare
root_backup=/mnt/root-backup
home_backup=/mnt/home-backup
key_dir=/run/full-restore
release=7.3.0-gentoo-u20261026PAMD5B-strict

for tag in "$share" "$root_backup" "$home_backup"; do
  [[ $(findmnt -no FSTYPE "$tag") == 9p &&
     ,$(findmnt -no OPTIONS "$tag"), == *,ro,* ]] || {
    echo "Missing read-only scoped share: $tag" >&2; exit 1
  }
done
for name in new-root-key home-key; do
  file=$key_dir/$name
  [[ -f $file && ! -L $file && -s $file &&
     $(stat -c '%a %u:%g' "$file") == '600 0:0' &&
     $(findmnt -T "$file" -no FSTYPE) == tmpfs ]] || {
    echo "Missing private tmpfs key: $name" >&2; exit 1
  }
done
[[ $(sha256sum "$key_dir/new-root-key" | cut -d ' ' -f1) != $(sha256sum "$key_dir/home-key" | cut -d ' ' -f1) ]] || {
  echo 'Root and home keys must differ' >&2; exit 1
}
authenticate_pair() {
  python3 "$share/verify-recovery-pair.py" "$root_backup" "$home_backup" \
    --trusted-key "$share/recovery-ed25519.pub.pem" \
    --trusted-key-sha256 4ebb3e37dc5ec1a0e506116825faf1cd0e938532cde940df21b528227c3d876c \
    --root-profile "$share/keyed-root-20261027.files" \
    --home-profile "$share/keyed-home-20261027.files"
}
if [[ $mode == --wipe ]]; then
[[ $(blockdev --getsize64 "$root") == 68719476736 &&
   $(blockdev --getsize64 "$home") == 1073741824 &&
   $(blockdev --getsize64 "$esp") == 268435456 &&
   $(blockdev --getro "$root") == 0 &&
   $(blockdev --getro "$home") == 0 &&
   $(blockdev --getro "$esp") == 0 &&
   -z $(wipefs -n "$root") && -z $(wipefs -n "$esp") &&
   $(cryptsetup luksUUID "$home") == ce10ef9b-ede4-4038-b34a-5476e25df2a8 &&
   ! -e /dev/mapper/cryptroot && ! -e /dev/mapper/crypthome ]] || {
  echo 'Disk sizes, blank targets or restored home identity differ' >&2; exit 1
}
[[ -z $(lsblk -nrpo MOUNTPOINTS "$root" "$home" "$esp" | tr -d '[:space:]') ]] || {
  echo 'A target disk is already mounted' >&2; exit 1
}
cryptsetup luksOpen --test-passphrase --key-file "$key_dir/home-key" "$home" >/dev/null

# Authenticate both exact profiles and their signed pairing before writing.
authenticate_pair
[[ $(sha256sum "$root_backup/BOOTX64.EFI" | cut -d ' ' -f1) == a98f2be7c4d757222caad012a476c7f4473c72dd0b08eab43cc0e18368bf9093 ]] || {
  echo 'The signed source UKI differs from the trial record' >&2; exit 1
}

cryptsetup luksFormat --type luks2 --cipher aes-xts-plain64 --key-size 512 \
  --hash sha256 --pbkdf argon2id --pbkdf-memory 1048576 \
  --pbkdf-parallel 2 --iter-time 3000 --batch-mode \
  --key-file "$key_dir/new-root-key" "$root"
cryptsetup luksHeaderBackup "$root" \
  --header-backup-file "$key_dir/new-root-header.backup"
chmod 600 "$key_dir/new-root-header.backup"
cryptsetup open --key-file "$key_dir/new-root-key" "$root" cryptroot
cryptsetup open --key-file "$key_dir/home-key" "$home" crypthome
[[ $(blkid -s UUID -o value /dev/mapper/crypthome) == 1b7d3a9c-a27b-4298-951f-32b9fb1814a2 ]] || {
  echo 'Restored home Btrfs UUID changed' >&2; exit 1
}
mkfs.btrfs -f -L recoveredroot /dev/mapper/cryptroot > "$key_dir/mkfs-root.log"
install -d -m 700 /mnt/full-root-top /mnt/full-home-top "$G"
mount -t btrfs -o subvolid=5 /dev/mapper/cryptroot /mnt/full-root-top
[[ -z $(btrfs subvolume list /mnt/full-root-top) ]] || {
  echo 'Fresh root Btrfs is not empty' >&2; exit 1
}
# The verifier hashes the exact bytes sent to receive. Pipefail prevents a
# received subvolume from becoming a writable root if that hash fails.
python3 "$share/verify-recovery-bundle.py" "$root_backup" \
  --trusted-key "$share/recovery-ed25519.pub.pem" \
  --trusted-key-sha256 4ebb3e37dc5ec1a0e506116825faf1cd0e938532cde940df21b528227c3d876c \
  --profile "$share/keyed-root-20261027.files" --exact-directory \
  --stream-payload keyed-root-20261027.send | btrfs receive /mnt/full-root-top
received=/mnt/full-root-top/keyed-root-20261027
root_received_uuid=$(btrfs subvolume show "$received" | sed -n \
  's/^[[:space:]]*Received UUID:[[:space:]]*//p' | head -1)
[[ $(btrfs property get "$received" ro) == ro=true &&
   $root_received_uuid == 874bf350-7423-604f-9469-db1ac3d796b7 ]] || {
  echo 'Root stream received UUID or read-only state differs' >&2; exit 1
}
btrfs subvolume snapshot "$received" /mnt/full-root-top/@
btrfs subvolume create /mnt/full-root-top/@swap
btrfs subvolume create /mnt/full-root-top/@snapshots
mount -t btrfs -o subvolid=5 /dev/mapper/crypthome /mnt/full-home-top
home_snapshot=/mnt/full-home-top/@home-backup-20261027
home_received_uuid=$(btrfs subvolume show "$home_snapshot" | sed -n \
  's/^[[:space:]]*Received UUID:[[:space:]]*//p' | head -1)
[[ $(btrfs property get "$home_snapshot" ro) == ro=true &&
   $home_received_uuid == b7815332-16ef-ef4c-84e7-5f806941d846 &&
   ! -e /mnt/full-home-top/@home ]] || {
  echo 'The independently restored home snapshot is unexpected' >&2; exit 1
}
home_auth_keys=$home_snapshot/desktop/.ssh/authorized_keys
[[ $(sha256sum "$home_auth_keys" | cut -d ' ' -f1) == da1097cd4252c98c48aaf41786912a468870f0350ae74b8531c99fd7ec3000ae &&
   $(stat -c '%a %u:%g' "$home_auth_keys") == '600 1000:1000' &&
   $(getfattr -n security.selinux --only-values "$home_auth_keys" 2>/dev/null | tr -d '\0') == user_u:object_r:ssh_home_t ]] || {
  echo 'Restored home login key contents, ownership or SELinux label differ' >&2; exit 1
}
btrfs subvolume snapshot "$home_snapshot" /mnt/full-home-top/@home
umount /mnt/full-home-top

sgdisk --zap-all "$esp"
sgdisk -n1:1M:0 -t1:ef00 -c1:ESP "$esp"
partprobe "$esp"
udevadm settle
else
  # Resume only after a completed receive and snapshot creation. Never
  # reinterpret --resume-after-esp as permission to reformat the root.
  [[ $(blockdev --getsize64 "$root") == 68719476736 &&
     $(blockdev --getsize64 "$home") == 1073741824 &&
     $(blockdev --getsize64 "$esp") == 268435456 &&
     $(cryptsetup luksUUID "$root") == 0b815f10-fb9b-422e-bdd2-e44b13e1dcd8 &&
     $(cryptsetup luksUUID "$home") == ce10ef9b-ede4-4038-b34a-5476e25df2a8 &&
     $(blkid -s UUID -o value /dev/mapper/cryptroot) == e228f74e-b2d2-4f92-9458-0e801fb141b2 &&
     $(blkid -s UUID -o value /dev/mapper/crypthome) == 1b7d3a9c-a27b-4298-951f-32b9fb1814a2 &&
     $(findmnt -no SOURCE,FSTYPE,FSROOT /mnt/full-root-top) == '/dev/mapper/cryptroot btrfs /' &&
     -z $(findmnt -no SOURCE "$G") &&
     -z $(findmnt -no SOURCE /mnt/full-home-top) ]] || {
    echo 'Resume target does not match the interrupted recovery' >&2; exit 1
  }
  [[ -b /dev/vdc1 && -z $(wipefs -n /dev/vdc1) &&
     $(btrfs property get /mnt/full-root-top/keyed-root-20261027 ro) == ro=true &&
     $(btrfs subvolume show /mnt/full-root-top/keyed-root-20261027 | sed -n 's/^[[:space:]]*Received UUID:[[:space:]]*//p' | head -1) == 874bf350-7423-604f-9469-db1ac3d796b7 &&
     $(btrfs property get /mnt/full-root-top/@ ro) == ro=false &&
     -d /mnt/full-root-top/@swap && -d /mnt/full-root-top/@snapshots ]] || {
    echo 'Received root or blank ESP does not match the interrupted recovery' >&2; exit 1
  }
  mount -t btrfs -o ro,subvolid=5 /dev/mapper/crypthome /mnt/full-home-top
  [[ $(btrfs property get /mnt/full-home-top/@home-backup-20261027 ro) == ro=true &&
     $(btrfs subvolume show /mnt/full-home-top/@home-backup-20261027 | sed -n 's/^[[:space:]]*Received UUID:[[:space:]]*//p' | head -1) == b7815332-16ef-ef4c-84e7-5f806941d846 &&
     $(btrfs property get /mnt/full-home-top/@home ro) == ro=false &&
     $(sha256sum /mnt/full-home-top/@home/desktop/.ssh/authorized_keys | cut -d ' ' -f1) == da1097cd4252c98c48aaf41786912a468870f0350ae74b8531c99fd7ec3000ae ]] || {
    umount /mnt/full-home-top
    echo 'Restored home snapshot or writable slot differs' >&2; exit 1
  }
  umount /mnt/full-home-top
  authenticate_pair
fi
mkfs.vfat -F32 -n RECOVERESP /dev/vdc1
mount -t btrfs -o noatime,compress=zstd:3,subvol=@ /dev/mapper/cryptroot "$G"
[[ $(sha256sum "$G/etc/fstab" | cut -d ' ' -f1) == a56b02ff8e8760109f4cf16100978187597acf3791b667cc42311fbd6748b6b4 &&
   $(sha256sum "$G/var/lib/portage/world" | cut -d ' ' -f1) == f45a001ac88db04689bd812bf8fa6051699fab67b7e6dd0e20de2d7ec07e8fce &&
   -z $(find "$G/home" -mindepth 1 -print -quit) ]] || {
  echo 'Received root files or empty home placeholder differ' >&2; exit 1
}
install -d -m 700 "$G/var/lib/gentooshit-swap"
mount -t btrfs -o noatime,compress=zstd:3,subvol=@swap,nosuid,nodev,noexec \
  /dev/mapper/cryptroot "$G/var/lib/gentooshit-swap"
btrfs filesystem mkswapfile -s 8g "$G/var/lib/gentooshit-swap/swapfile"
chmod 600 "$G/var/lib/gentooshit-swap/swapfile"
mount -t btrfs -o noatime,compress=zstd:3,subvol=@home,nosuid,nodev \
  /dev/mapper/crypthome "$G/home"
mount /dev/vdc1 "$G/boot"

root_luks_uuid=$(cryptsetup luksUUID "$root")
root_fs_uuid=$(blkid -s UUID -o value /dev/mapper/cryptroot)
home_luks_uuid=$(cryptsetup luksUUID "$home")
home_fs_uuid=$(blkid -s UUID -o value /dev/mapper/crypthome)
esp_uuid=$(blkid -s UUID -o value /dev/vdc1)
cat > "$G/etc/fstab" <<EOF
UUID=$root_fs_uuid / btrfs noatime,compress=zstd:3,subvol=@ 0 0
/dev/mapper/crypthome /home btrfs noauto,noatime,compress=zstd:3,subvol=@home,nosuid,nodev 0 0
UUID=$root_fs_uuid /var/lib/gentooshit-swap btrfs noatime,compress=zstd:3,subvol=@swap,nosuid,nodev,noexec 0 0
UUID=$esp_uuid /boot vfat noatime,nosuid,nodev,noexec,umask=0077 0 2
/var/lib/gentooshit-swap/swapfile none swap sw 0 0
EOF
chmod 644 "$G/etc/fstab"
printf '%s\n' "$home_luks_uuid" > "$G/etc/gentooshit-home-luks.uuid"
printf '%s\n' "$home_fs_uuid" > "$G/etc/gentooshit-home-fs.uuid"
printf '%s\n' "$root_luks_uuid" > "$G/root/secure-boot/luks.uuid"
printf '%s\n' "$root_fs_uuid" > "$G/root/secure-boot/root.uuid"
sed -e "s/__LUKS_UUID__/$root_luks_uuid/g" \
    -e "s/__ROOT_UUID__/$root_fs_uuid/g" \
    "$share/secure-boot-btrfs.cmdline.template" > "$G/root/secure-boot/boot.cmdline"
chmod 600 "$G/etc/gentooshit-home-"{luks,fs}.uuid \
  "$G/root/secure-boot/"{luks.uuid,root.uuid,boot.cmdline}
[[ -s $G/root/secure-boot/vmlinuz-$release &&
   -s $G/root/secure-boot/config-$release &&
   -d $G/lib/modules/$release &&
   ! -e $G/usr/src/linux/certs/signing_key.pem ]] || {
  echo 'Recovered strict kernel, modules or signing-key inventory differs' >&2; exit 1
}
[[ -f $G/root/secure-boot/initramfs-$release.img ]] || {
  echo 'Copied source initramfs was absent' >&2; exit 1
}
unlink "$G/root/secure-boot/initramfs-$release.img"

# The recovered OS needs a distinct SSH identity before it first boots.
find "$G/etc/ssh" -maxdepth 1 -type f -name 'ssh_host_*' -delete
for dir in proc sys dev run; do install -d "$G/$dir"; done
mountpoint -q "$G/proc" || mount -t proc proc "$G/proc"
mountpoint -q "$G/sys" || { mount --rbind /sys "$G/sys"; mount --make-rslave "$G/sys"; }
mountpoint -q "$G/dev" || { mount --rbind /dev "$G/dev"; mount --make-rslave "$G/dev"; }
mountpoint -q "$G/run" || { mount --bind /run "$G/run"; mount --make-slave "$G/run"; }
chroot "$G" ssh-keygen -A
tr -d '-' < /proc/sys/kernel/random/uuid > "$G/etc/machine-id"
chmod 444 "$G/etc/machine-id"

echo "Restored root LUKS UUID: $root_luks_uuid"
echo "Restored root Btrfs UUID: $root_fs_uuid"
echo "Restored home LUKS UUID: $home_luks_uuid"
echo "Restored home Btrfs UUID: $home_fs_uuid"
echo "Restored ESP FAT UUID: $esp_uuid"
ssh-keygen -lf "$G/etc/ssh/ssh_host_ed25519_key.pub" -E sha256
echo 'Build a fresh initramfs and sign a new UKI before booting this restored VM.'
