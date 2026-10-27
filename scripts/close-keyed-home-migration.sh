#!/usr/bin/env bash
# Close a separately keyed trial home and label the empty root mountpoint.
set -euo pipefail
[[ $EUID -eq 0 && $# -eq 0 ]] || {
  echo 'Run without arguments as root in the migration live ISO' >&2; exit 2
}
G=/mnt/newroot
root_source=$(findmnt -no SOURCE "$G")
[[ $(findmnt -no FSROOT "$G") == /@ &&
   $(readlink -f "${root_source%%\[*}") == $(readlink -f /dev/mapper/cryptroot) &&
   $(cat "$G/etc/gentooshit-home-layout") == btrfs-home-luks-v1 ]] || {
  echo 'The reviewed keyed-home target is not mounted' >&2; exit 1
}
if mountpoint -q "$G/home"; then
  home_source=$(findmnt -no SOURCE "$G/home")
  [[ $(findmnt -no FSROOT "$G/home") == /@home &&
     $(readlink -f "${home_source%%\[*}") == $(readlink -f /dev/mapper/crypthome) ]] || {
    echo 'Refusing to unmount an unexpected home filesystem' >&2; exit 1
  }
  umount "$G/home"
fi
if [[ -e /dev/mapper/crypthome ]]; then
  [[ -z $(findmnt -rn -S /dev/mapper/crypthome -o TARGET) ]] || {
    echo 'The home mapper still has a mount' >&2; exit 1
  }
  cryptsetup close crypthome
fi
[[ ! -e /dev/mapper/crypthome && ! -L /dev/mapper/crypthome &&
   ! -L $G/home && $(stat -c '%a %u:%g' "$G/home") == '711 0:0' &&
   -z $(find "$G/home" -mindepth 1 -print -quit) ]] || {
  echo 'The closed home mountpoint is not empty and private' >&2; exit 1
}
chroot "$G" setfiles -F /etc/selinux/strict/contexts/files/file_contexts /home
label=$(getfattr -n security.selinux --only-values "$G/home" | tr -d '\0')
[[ $label == system_u:object_r:home_root_t ]] || {
  echo 'The closed home mountpoint lacks its strict SELinux label' >&2; exit 1
}
[[ $(btrfs subvolume list "$G" | awk '$NF == "@home" {count++} END {print count+0}') == 0 ]] || {
  echo 'The root Btrfs filesystem unexpectedly contains @home' >&2; exit 1
}
echo 'PASS  separate home mapper is closed; root placeholder is empty and labeled'
