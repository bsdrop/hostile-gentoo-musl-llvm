#!/bin/bash
# Before SELinux policy loading, bind one labeled writable DNS file over the
# verified, read-only /etc/resolv.conf. The later gate checks the exact bind.
set -euo pipefail
umask 077
PATH=/usr/sbin:/usr/bin:/sbin:/bin
export PATH
[[ $# -eq 0 && $EUID -eq 0 ]] || exit 2
fail() { echo "Verified Gentoo resolver: $*" >&2; exit 1; }

manifest=/etc/gentooshit-verified-root/service-v1.manifest
[[ -f $manifest && ! -L $manifest &&
   $(stat -c '%u:%g:%a' "$manifest") == 0:0:600 ]] ||
  fail 'service manifest is missing or unsafe'
mapfile -t fields < "$manifest"
[[ ${#fields[@]} -eq 12 && ${fields[0]} == format=service-v1 &&
   ${fields[3]} == subvolume=@verity-service-v1 ]] ||
  fail 'service manifest layout differs from reviewed trial'
fs_uuid=${fields[2]#filesystem_uuid=}
[[ $fs_uuid =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ &&
   ${fields[2]} == "filesystem_uuid=$fs_uuid" &&
   $(blkid -s UUID -o value /dev/mapper/cryptroot) == "$fs_uuid" ]] ||
  fail 'encrypted state does not match signed filesystem identity'
grep -Eq '^/dev/mapper/gentooshit-verified-root /sysroot ext4 ro,' /proc/mounts ||
  fail 'dm-verity root has not mounted read-only'
veritysetup status gentooshit-verified-root |
  grep -Eq '^[[:space:]]*status:[[:space:]]+verified[[:space:]]*$' ||
  fail 'dm-verity mapping is unhealthy'

state=/sysroot/mnt/gentooshit-state
source_state=/run/gentooshit-verity-store/@verity-state-v1
resolver=$source_state/var/lib/gentooshit-resolver/resolv.conf
[[ -d $state && ! -L $state && $(stat -c '%u:%g:%a' "$state") == 0:0:700 &&
   $(stat -c '%u:%g:%a:%C' "$source_state") == 0:0:700:system_u:object_r:mnt_t &&
   $(btrfs property get "$source_state" ro) == ro=false &&
   $(stat -c '%u:%g:%a:%C' "$resolver") == 0:0:644:system_u:object_r:net_conf_t &&
   -f /sysroot/etc/resolv.conf && ! -L /sysroot/etc/resolv.conf ]] ||
  fail 'state or verified DNS mountpoint differs from reviewed layout'

mount -t btrfs -o rw,noatime,nosuid,nodev,noexec,subvol=@verity-state-v1 \
  /dev/mapper/cryptroot "$state" || fail 'encrypted state did not mount'
mount --bind "$state/var/lib/gentooshit-resolver/resolv.conf" \
  /sysroot/etc/resolv.conf || fail 'writable DNS file bind failed'
mount -o remount,bind,rw,nosuid,nodev,noexec /sysroot/etc/resolv.conf ||
  fail 'writable DNS mount flags could not be restricted'
[[ $(stat -c '%d:%i' "$state/var/lib/gentooshit-resolver/resolv.conf") == \
   "$(stat -c '%d:%i' /sysroot/etc/resolv.conf)" ]] ||
  fail 'writable DNS bind does not refer to the reviewed inode'
printf 'Writable DNS file bound from encrypted state before SELinux load.\n'
