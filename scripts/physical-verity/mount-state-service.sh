#!/bin/bash
# Physical service trial. Called after strict SELinux policy loading.
set -euo pipefail
umask 077
PATH=/usr/sbin:/usr/bin:/sbin:/bin
export PATH
[[ $# -eq 0 && $EUID -eq 0 ]] || exit 2
fail() { echo "Physical verified state: $*" >&2; exit 1; }

manifest=/etc/gentooshit-physical-verity/physical-file-v1.manifest
[[ -f $manifest && ! -L $manifest &&
   $(stat -c '%u:%g:%a' "$manifest") == 0:0:600 ]] ||
  fail 'service manifest is missing or unsafe'
mapfile -t fields < "$manifest"
[[ ${#fields[@]} -eq 15 && ${fields[0]} == format=physical-file-v1 &&
   ${fields[2]} == slot=B && ${fields[6]} == subvolume=@physical-service-B ]] ||
  fail 'service manifest layout differs from reviewed trial'
fs_uuid=${fields[4]#store_uuid=}
[[ $fs_uuid =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ &&
   ${fields[4]} == "store_uuid=$fs_uuid" &&
   $(blkid -s UUID -o value /dev/mapper/cryptroot) == "$fs_uuid" &&
   $(blkid -s TYPE -o value /dev/mapper/cryptroot) == btrfs ]] ||
  fail 'encrypted state does not share the signed Btrfs filesystem'
[[ $(cat /sys/fs/selinux/enforce) == 1 ]] || fail 'SELinux is not enforcing'
veritysetup status gentooshit-physical-verified-root |
  grep -Eq '^[[:space:]]*status:[[:space:]]+verified[[:space:]]*$' ||
  fail 'verified root mapping is unhealthy'

state=/sysroot/mnt/gentooshit-state
[[ -d $state && ! -L $state && $(stat -c '%u:%g:%a' "$state") == 0:0:700 &&
   -d /sysroot/var && -d /sysroot/home && -d /sysroot/tmp ]] ||
  fail 'verified image lacks private state mountpoints'
for entry in \
  '/dev/mapper/gentooshit-physical-verified-root / ext4 ro,noload 0 0' \
  '/mnt/gentooshit-state/var /var none bind,noauto,nosuid,nodev,noexec 0 0' \
  '/mnt/gentooshit-state/home /home none bind,noauto,nosuid,nodev,noexec 0 0' \
  'tmpfs /tmp tmpfs noauto,nosuid,nodev,noexec,mode=1777 0 0'; do
  grep -Fqx "$entry" /sysroot/etc/fstab || fail 'verified fstab differs from state mount plan'
done
[[ $(stat -c '%u:%g:%a' /run/gentooshit-physical-verity-store/@verity-state-v1) == 0:0:700 &&
   $(stat -c '%C' /run/gentooshit-physical-verity-store/@verity-state-v1) == system_u:object_r:mnt_t &&
   $(btrfs property get /run/gentooshit-physical-verity-store/@verity-state-v1 ro) == ro=false ]] ||
  fail 'writable state subvolume is missing or unsafe'
[[ $(stat -c '%u:%g:%a' /run/gentooshit-physical-verity-store/@verity-state-v1/var) == 0:0:755 &&
   $(stat -c '%C' /run/gentooshit-physical-verity-store/@verity-state-v1/var) == system_u:object_r:var_t &&
   $(stat -c '%u:%g:%a' /run/gentooshit-physical-verity-store/@verity-state-v1/home) == 0:0:711 &&
   $(stat -c '%C' /run/gentooshit-physical-verity-store/@verity-state-v1/home) == system_u:object_r:home_root_t ]] ||
  fail 'writable state directories have unexpected owners or modes'
swap=/run/gentooshit-physical-verity-store/@swap
[[ $(stat -c '%u:%g:%a:%C' "$swap") == 0:0:755:system_u:object_r:var_lib_t &&
   $(btrfs property get "$swap" ro) == ro=false &&
   $(stat -c '%u:%g:%a:%s:%C' "$swap/swapfile") == 0:0:600:2147483648:system_u:object_r:swapfile_t ]] ||
  fail 'encrypted swap subvolume differs from reviewed layout'
resolver=/run/gentooshit-physical-verity-store/@verity-state-v1/var/lib/gentooshit-resolver/resolv.conf
[[ $(stat -c '%u:%g:%a:%C' "$resolver") == 0:0:644:system_u:object_r:net_conf_t &&
   $(stat -c '%d:%i' "$resolver") == "$(stat -c '%d:%i' /sysroot/etc/resolv.conf)" ]] ||
  fail 'writable DNS file is not bound to the verified /etc/resolv.conf'
check_mount() {
  local wanted=$1 expected_source=$2 expected_type=$3
  local source target type options dump pass flag seen=0
  while read -r source target type options dump pass; do
    [[ $target == "$wanted" ]] || continue
    ((++seen))
    [[ $source == "$expected_source" && $type == "$expected_type" ]] ||
      fail "$wanted has the wrong source or filesystem"
    for flag in rw nosuid nodev noexec; do
      [[ ,$options, == *",$flag,"* ]] || fail "$wanted lacks $flag"
    done
  done < /proc/mounts
  [[ $seen -eq 1 ]] || fail "$wanted is missing or mounted more than once"
}
check_mount "$state" /dev/mapper/cryptroot btrfs
check_mount /sysroot/etc/resolv.conf /dev/mapper/cryptroot btrfs

mount --bind "$state/var" /sysroot/var || fail '/var bind mount failed'
mount -o remount,bind,rw,nosuid,nodev,noexec /sysroot/var ||
  fail '/var mount flags could not be restricted'
mount -t btrfs -o rw,noatime,nosuid,nodev,noexec,subvol=@swap \
  /dev/mapper/cryptroot /sysroot/var/lib/gentooshit-swap ||
  fail 'encrypted Btrfs swap subvolume did not mount'
mount --bind "$state/home" /sysroot/home || fail '/home bind mount failed'
mount -o remount,bind,rw,nosuid,nodev,noexec /sysroot/home ||
  fail '/home mount flags could not be restricted'
mount -t tmpfs -o rw,nosuid,nodev,noexec,mode=1777,size=1073741824 \
  tmpfs /sysroot/tmp || fail '/tmp tmpfs did not mount'

for path in /sysroot/var /sysroot/var/lib/gentooshit-swap /sysroot/home; do
  check_mount "$path" /dev/mapper/cryptroot btrfs
done
check_mount /sysroot/tmp tmpfs tmpfs
printf 'Encrypted state mounted separately from read-only dm-verity root.\n'
