#!/usr/bin/env bash
# Verify the separate LUKS2 home boundary in the signed, installed guest.
set -euo pipefail
[[ $EUID -eq 0 && $# -eq 1 && ( $1 == --locked || $1 == --unlocked ) ]] || {
  echo "Usage: $0 --locked|--unlocked (as root in the installed guest)" >&2; exit 2
}
expected=${1#--}
[[ $(getenforce) == Enforcing ]] &&
  sestatus | grep -Eq 'Loaded policy name:[[:space:]]+strict$' || {
  echo 'SELinux is not strict/enforcing' >&2; exit 1
}
efi_flag() {
  local file
  file=$(find /sys/firmware/efi/efivars -maxdepth 1 -name "$1-*" -print -quit)
  [[ -n $file && $(od -An -tu1 -j4 -N1 "$file" | tr -d '[:space:]') == "$2" ]]
}
efi_flag SecureBoot 1 && efi_flag SetupMode 0 || {
  echo 'Firmware Secure Boot is not enforcing' >&2; exit 1
}
root_source=$(findmnt -no SOURCE /)
[[ $(findmnt -no FSTYPE /) == btrfs &&
   $(findmnt -no FSROOT /) == /@ &&
   $(readlink -f "${root_source%%\[*}") == $(readlink -f /dev/mapper/cryptroot) ]] || {
  echo 'Root is not the expected encrypted Btrfs @' >&2; exit 1
}
root_device=$(cryptsetup status cryptroot | sed -n 's/^[[:space:]]*device:[[:space:]]*//p')
root_luks_uuid=$(cryptsetup luksUUID "$root_device")
home_luks_uuid=$(cat /etc/gentooshit-home-luks.uuid)
root_fs_uuid=$(blkid -s UUID -o value /dev/mapper/cryptroot)
home_fs_uuid=$(cat /etc/gentooshit-home-fs.uuid)
[[ $root_luks_uuid != "$home_luks_uuid" &&
   $root_fs_uuid != "$home_fs_uuid" &&
   $(cat /etc/gentooshit-home-layout) == btrfs-home-luks-v1 ]] || {
  echo 'Root and home identifiers are not separate' >&2; exit 1
}
for token in "rd.luks.uuid=$root_luks_uuid" "root=UUID=$root_fs_uuid" \
             rootfstype=btrfs rootflags=subvol=@; do
  tr ' ' '\n' < /proc/cmdline | grep -Fxq "$token" || {
    echo "Missing reviewed UKI command-line token: $token" >&2; exit 1
  }
done
! grep -Fq "$home_luks_uuid" /proc/cmdline || {
  echo 'Home was included in the early root unlock command line' >&2; exit 1
}
[[ $(btrfs subvolume list / | awk '$NF == "@home" {count++} END {print count+0}') == 0 ]] || {
  echo 'Root filesystem still contains an @home subvolume' >&2; exit 1
}
[[ ! -e /run/gentooshit-home-key && ! -L /run/gentooshit-home-key ]] || {
  echo 'A home key file remains in /run' >&2; exit 1
}
actual=$(/usr/local/sbin/gentooshit-homectl status)
[[ ${actual,,} == "$expected" ]] || {
  echo "Expected $expected home, found $actual" >&2; exit 1
}
if [[ $expected == locked ]]; then
  /usr/local/sbin/gentooshit-emerge --check
else
  if /usr/local/sbin/gentooshit-emerge --check >/dev/null 2>&1; then
    echo 'Portage launcher allowed an unlocked home' >&2; exit 1
  fi
fi
echo "PASS  signed strict guest with separate root/home LUKS2; home $expected"
