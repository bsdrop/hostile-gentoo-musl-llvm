#!/usr/bin/env bash
# Prepare an inactive Btrfs root from an already reviewed read-only snapshot.
# This does not publish a UKI or change UEFI boot selection.
set -euo pipefail
umask 077

usage() {
  echo "Usage: $0 @snapshots/READONLY_NAME @NEW_SLOT" >&2
  exit 2
}
[[ $# -eq 2 ]] || usage
source_name=$1 target_name=$2
[[ $source_name =~ ^@snapshots/[A-Za-z0-9][A-Za-z0-9._-]{0,63}$ &&
   $target_name =~ ^@[A-Za-z0-9][A-Za-z0-9._-]{0,63}$ &&
   $target_name != @home && $target_name != @swap && $target_name != @snapshots ]] || usage
[[ $EUID -eq 0 && -d /sys/firmware/efi/efivars ]] || {
  echo 'Run as root on the UEFI-booted encrypted system' >&2; exit 1
}
for tool in btrfs findmnt cryptsetup getenforce efibootmgr flock mount umount \
            mountpoint mktemp python3 stat sync; do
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
   $(findmnt -no FSROOT /) == /@ &&
   $(findmnt -no FSTYPE /boot) == vfat &&
   $(findmnt -no FSROOT /var/lib/gentooshit-swap) == /@swap ]] &&
cryptsetup status cryptroot >/dev/null || {
  echo 'Expected the encrypted A root, shared ESP, and separate swap subvolume' >&2; exit 1
}
# The root snapshot must contain the Portage configuration, installed files,
# package database and world selection together. A separately mounted /var or
# /usr would make a bootable slot whose package state is split across versions.
for path in /etc /etc/portage /usr /var/db/pkg /var/lib/portage; do
  [[ -d $path && ! -L $path &&
     $(findmnt -T "$path" -no FSTYPE) == btrfs &&
     $(findmnt -T "$path" -no FSROOT) == /@ ]] &&
  path_source=$(findmnt -T "$path" -no SOURCE) &&
  [[ $(readlink -f "${path_source%%\[*}") == $(readlink -f /dev/mapper/cryptroot) ]] || {
    echo "Package-state path is outside the A root snapshot: $path" >&2; exit 1
  }
done
state=$(efibootmgr)
current=$(sed -n 's/^BootCurrent: \([0-9A-Fa-f]\{4\}\)$/\U\1/p' <<< "$state")
order=$(sed -n 's/^BootOrder: \([0-9A-Fa-f,]*\)$/\U\1/p' <<< "$state")
[[ $current =~ ^[0-9A-F]{4}$ && ${order%%,*} == "$current" &&
   $state != *'BootNext:'* ]] || {
  echo 'Prepare a root slot only from the default A boot with no pending BootNext' >&2; exit 1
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
source="$top/$source_name"
target="$top/$target_name"
[[ -d $source && ! -L $source &&
   $(btrfs property get "$source" ro) == ro=true ]] &&
btrfs subvolume show "$source" >/dev/null || {
  echo 'Source must be an existing read-only Btrfs subvolume' >&2; exit 1
}
[[ ! -e $target && ! -L $target ]] || {
  echo "Target already exists: $target_name" >&2; exit 1
}
[[ -f $source/etc/fstab && ! -L $source/etc/fstab &&
   $(stat -c %u "$source/etc/fstab") == 0 &&
   -z $(find "$source/etc/fstab" -perm /022 -print -quit) ]] || {
  echo 'Source fstab is missing or unsafe' >&2; exit 1
}

stage=$(mktemp -d "$top/.root-slot-next.XXXXXXXX")
rmdir "$stage"
btrfs subvolume snapshot "$source" "$stage"
[[ $(btrfs property get "$stage" ro) == ro=false ]] || {
  echo 'Staged root snapshot is not writable' >&2; exit 1
}
before_meta=$(stat -c '%u:%g:%a:%C' "$stage/etc/fstab")
python3 - "$stage/etc/fstab" "$target_name" <<'PY'
import os
import re
import sys
from pathlib import Path

path = Path(sys.argv[1])
target = sys.argv[2]
lines = path.read_text().splitlines(keepends=True)
roots = []
for number, line in enumerate(lines):
    if not line.strip() or line.lstrip().startswith('#'):
        continue
    tokens = list(re.finditer(r'\S+', line))
    if len(tokens) < 4 or tokens[1].group() != '/':
        continue
    if tokens[2].group() != 'btrfs':
        raise SystemExit('Root fstab entry is not Btrfs')
    options = tokens[3].group().split(',')
    if options.count('subvol=@') != 1 or sum(x.startswith('subvol=') for x in options) != 1:
        raise SystemExit('Source fstab must select only subvol=@')
    options[options.index('subvol=@')] = f'subvol={target}'
    start, end = tokens[3].span()
    lines[number] = line[:start] + ','.join(options) + line[end:]
    roots.append(number)
if len(roots) != 1:
    raise SystemExit('Source fstab must contain exactly one root entry')
with path.open('r+', encoding='utf-8') as stream:
    stream.seek(0)
    stream.writelines(lines)
    stream.truncate()
    stream.flush()
    os.fsync(stream.fileno())
PY
[[ $(stat -c '%u:%g:%a:%C' "$stage/etc/fstab") == "$before_meta" &&
   $(btrfs property get "$stage" ro) == ro=false ]] || {
  echo 'Staged fstab metadata or writable subvolume state changed' >&2; exit 1
}
mv -T -- "$stage" "$target"
stage=''
btrfs filesystem sync "$top" >/dev/null
[[ $(btrfs property get "$target" ro) == ro=false ]] || {
  echo 'Published root slot is not writable' >&2; exit 1
}
summary=$(btrfs subvolume show "$target" | sed -n '1,11p')
umount "$top"
mounted=0
if ((created_top)); then
  rmdir "$top"
  created_top=0
fi
echo "Created $target_name from $source_name. Build and sign a matching UKI before booting it."
printf '%s\n' "$summary"
