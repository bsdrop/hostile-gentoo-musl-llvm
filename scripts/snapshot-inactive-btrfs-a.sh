#!/usr/bin/env bash
# Take a read-only snapshot of A only while it is inactive and B is booted.
# This creates source material for create-btrfs-root-slot.sh; it does not
# coordinate application data on other subvolumes or publish a UKI.
set -euo pipefail
umask 077

usage() { echo "Usage: $0 @snapshots/NEW_NAME" >&2; exit 2; }
[[ $# -eq 1 && $1 =~ ^@snapshots/[A-Za-z0-9][A-Za-z0-9._-]{0,63}$ ]] || usage
snapshot_name=$1
b_root=${GENTOO_B_ROOT_SUBVOL:-@trial}
[[ $b_root =~ ^@[A-Za-z0-9][A-Za-z0-9._-]{0,63}$ && $b_root != @home && $b_root != @swap &&
   $b_root != @snapshots && $b_root != @ ]] || {
  echo 'GENTOO_B_ROOT_SUBVOL must name an inactive-A B root' >&2; exit 2
}
[[ $EUID -eq 0 && -d /sys/firmware/efi/efivars ]] || {
  echo 'Run as root in the UEFI-booted encrypted B root' >&2; exit 1
}
for tool in blkid btrfs cryptsetup efibootmgr find findmnt flock getenforce \
            install mktemp mount mountpoint mv od python3 readlink rmdir \
            stat sync umount; do
  command -v "$tool" >/dev/null || { echo "Missing $tool" >&2; exit 1; }
done

efi_flag() {
  local file
  file=$(find /sys/firmware/efi/efivars -maxdepth 1 -name "$1-*" -print -quit)
  [[ -n $file && $(od -An -tu1 -j4 -N1 "$file" | tr -d '[:space:]') == "$2" ]]
}
efi_flag SecureBoot 1 && efi_flag SetupMode 0 &&
[[ $(getenforce) == Enforcing ]] || {
  echo 'Secure Boot and SELinux must be enforcing' >&2; exit 1
}
root_source=$(findmnt -no SOURCE /)
[[ $(readlink -f "${root_source%%\[*}") == $(readlink -f /dev/mapper/cryptroot) &&
   $(findmnt -no FSTYPE /) == btrfs &&
   $(findmnt -no FSROOT /) == "/$b_root" &&
   $(findmnt -no FSTYPE /boot) == vfat &&
   $(findmnt -no FSROOT /var/lib/gentooshit-swap) == /@swap ]] &&
cryptsetup status cryptroot >/dev/null || {
  echo 'Expected the encrypted B root, shared ESP, and separate swap subvolume' >&2; exit 1
}
# Reject a second mount or bind mount of A before opening the top level.
if findmnt -rn -t btrfs -o FSROOT | grep -Eq '^/@(/|$)'; then
  echo 'A is mounted; refusing an online snapshot' >&2; exit 1
fi

state=$(efibootmgr -v)
[[ $state != *'BootNext:'* ]] || { echo 'Pending BootNext' >&2; exit 1; }
current=$(sed -n 's/^BootCurrent: \([0-9A-Fa-f]\{4\}\)$/\U\1/p' <<< "$state")
order=$(sed -n 's/^BootOrder: \([0-9A-Fa-f,]*\)$/\U\1/p' <<< "$state")
[[ $current =~ ^[0-9A-F]{4}$ && $order =~ ^[0-9A-F,]+$ &&
   ${order%%,*} != "$current" ]] || {
  echo 'B must be the current one-shot boot with A first in BootOrder' >&2; exit 1
}
known=${order%%,*}
esp_guid=$(blkid -s PARTUUID -o value "$(findmnt -no SOURCE /boot)")
[[ $esp_guid =~ ^[0-9a-fA-F-]{36}$ ]] || { echo 'ESP PARTUUID unavailable' >&2; exit 1; }
entry_matches() {
  local id=$1 slot=$2 line
  line=$(grep -E "^Boot${id}\\*?[[:space:]]" <<< "$state" || true)
  [[ $line == "Boot${id}"\** ]] &&
  grep -Eiq "HD\\([0-9]+,GPT,${esp_guid},[^)]*\\)/\\\\EFI\\\\Gentoo\\\\${slot}\\.efi$" <<< "$line"
}
entry_matches "$known" A && entry_matches "$current" B || {
  echo 'Current B and default A are not the reviewed UKI entries on this ESP' >&2; exit 1
}
[[ $(tr , '\n' <<< "$order" | grep -cx "$known") == 1 &&
   $(tr , '\n' <<< "$order" | grep -cx "$current") == 1 ]] || {
  echo 'A and B boot entries must occur exactly once' >&2; exit 1
}

exec 9>/run/gentooshit-root-slot.lock
flock -n 9 || { echo 'Another root-slot operation is running' >&2; exit 1; }
top=/mnt/btrfs-top
created_top=0 mounted=0 stage=''
[[ ! -L $top ]] || { echo 'Top-level mount path is a symlink' >&2; exit 1; }
if [[ ! -d $top ]]; then
  install -d -m 700 "$top"
  created_top=1
fi
[[ $(stat -c %u "$top") == 0 &&
   -z $(find "$top" -mindepth 1 -print -quit) ]] &&
(( (8#$(stat -c %a "$top") & 8#077) == 0 )) || {
  echo 'Top-level mount path must be empty and root-only' >&2; exit 1
}
mountpoint -q "$top" && { echo 'Top-level mount path is already mounted' >&2; exit 1; }
cleanup() {
  if [[ -n $stage && -d $stage ]]; then
    btrfs subvolume delete "$stage" >&2 ||
      echo "Manual cleanup required for staging subvolume: $stage" >&2
  fi
  if ((mounted)); then
    umount "$top" || echo "Manual unmount required: $top" >&2
  fi
  if ((created_top)); then
    rmdir "$top" || echo "Manual cleanup required for mount directory: $top" >&2
  fi
}
trap cleanup EXIT
mount -t btrfs -o subvolid=5,noatime,nosuid,nodev,noexec \
  /dev/mapper/cryptroot "$top"
mounted=1
source="$top/@"
container="$top/@snapshots"
target="$top/$snapshot_name"
[[ -d $source && ! -L $source && -d $container && ! -L $container &&
   $(stat -c %u "$container") == 0 ]] &&
(( (8#$(stat -c %a "$container") & 8#022) == 0 )) &&
btrfs subvolume show "$source" >/dev/null &&
btrfs subvolume show "$container" >/dev/null || {
  echo 'A or the snapshot container is missing or unsafe' >&2; exit 1
}
[[ ! -e $target && ! -L $target ]] || {
  echo "Snapshot already exists: $snapshot_name" >&2; exit 1
}
for path in etc/portage usr var/db/pkg var/lib/portage; do
  [[ -d "$source/$path" && ! -L "$source/$path" ]] || {
    echo "Offline A lacks package-state path: $path" >&2; exit 1
  }
done
[[ -f $source/var/lib/portage/world && ! -L $source/var/lib/portage/world &&
   -f $source/etc/fstab && ! -L $source/etc/fstab ]] || {
  echo 'Offline A lacks a regular world file or fstab' >&2; exit 1
}
python3 - "$source/etc/fstab" <<'PY'
import re
import sys
from pathlib import Path

entries = []
for line in Path(sys.argv[1]).read_text().splitlines():
    if not line.strip() or line.lstrip().startswith('#'):
        continue
    fields = re.findall(r'\S+', line)
    if len(fields) >= 4 and fields[1] == '/':
        entries.append(fields)
if (len(entries) != 1 or entries[0][2] != 'btrfs'
        or entries[0][3].split(',').count('subvol=@') != 1
        or sum(x.startswith('subvol=') for x in entries[0][3].split(',')) != 1):
    raise SystemExit('Offline A fstab does not select only subvol=@')
PY
source_uuid=$(btrfs subvolume show "$source" | sed -n 's/^[[:space:]]*UUID:[[:space:]]*//p' | head -1)
[[ $source_uuid =~ ^[0-9a-f-]{36}$ ]] || {
  echo 'Cannot identify A subvolume UUID' >&2; exit 1
}
btrfs filesystem sync "$top" >/dev/null
stage=$(mktemp -d "$container/.offline-a-next.XXXXXXXX")
rmdir "$stage"
btrfs subvolume snapshot -r "$source" "$stage"
[[ $(btrfs property get "$stage" ro) == ro=true ]] || {
  echo 'Staged snapshot is not read-only' >&2; exit 1
}
parent_uuid=$(btrfs subvolume show "$stage" | sed -n 's/^[[:space:]]*Parent UUID:[[:space:]]*//p' | head -1)
[[ $parent_uuid == "$source_uuid" ]] || {
  echo 'Staged snapshot parent does not match A' >&2; exit 1
}
mv -T -- "$stage" "$target"
stage=''
btrfs filesystem sync "$top" >/dev/null
[[ $(btrfs property get "$target" ro) == ro=true ]] || {
  echo 'Published snapshot lost its read-only property' >&2; exit 1
}
summary=$(btrfs subvolume show "$target" | sed -n '1,11p')
umount "$top"
mounted=0
if ((created_top)); then
  rmdir "$top"
  created_top=0
fi
echo "Created inactive-A read-only $snapshot_name from A UUID $source_uuid."
printf '%s\n' "$summary"
