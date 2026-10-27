#!/usr/bin/env bash
# Publish a host-verified signed UKI into the inactive slot of a booted guest.
set -euo pipefail
usage() {
  echo "Usage: $0 A|B STAGED_EFI NEW_SHA256 KNOWN_SHA256 OLD_SLOT_SHA256|absent" >&2
  exit 2
}
[[ $# -eq 5 ]] || usage
slot=$1 staged=$2 new_sha=$3 known_sha=$4 old_sha=$5
[[ $slot == A || $slot == B ]] || usage
for digest in "$new_sha" "$known_sha"; do [[ $digest =~ ^[0-9a-f]{64}$ ]] || usage; done
[[ $old_sha == absent || $old_sha =~ ^[0-9a-f]{64}$ ]] || usage
[[ $new_sha != "$known_sha" && $new_sha != "$old_sha" ]] || {
  echo 'New UKI must differ from the known and previous candidate images' >&2; exit 2
}
[[ $EUID -eq 0 && -d /sys/firmware/efi/efivars ]] || { echo 'UEFI root guest required' >&2; exit 2; }
for tool in efibootmgr findmnt blkid cryptsetup sha256sum od stat getenforce; do
  command -v "$tool" >/dev/null || { echo "Missing $tool" >&2; exit 1; }
done
efi_flag() {
  local file
  file=$(find /sys/firmware/efi/efivars -maxdepth 1 -name "$1-*" -print -quit)
  [[ -n $file && $(od -An -tu1 -j4 -N1 "$file" | tr -d '[:space:]') == "$2" ]]
}
efi_flag SecureBoot 1 && efi_flag SetupMode 0 || { echo 'Secure Boot is not enforced' >&2; exit 1; }
[[ $(getenforce) == Enforcing ]] || { echo 'SELinux is not enforcing' >&2; exit 1; }
[[ $(findmnt -no FSTYPE /boot) == vfat ]] || { echo 'ESP is not mounted at /boot' >&2; exit 1; }
root_source=$(findmnt -no SOURCE /)
[[ $(readlink -f "${root_source%%\[*}") == $(readlink -f /dev/mapper/cryptroot) ]] &&
  cryptsetup status cryptroot >/dev/null || { echo 'Encrypted root is not active' >&2; exit 1; }
[[ -f $staged && ! -L $staged && -s $staged && $(stat -c %u "$staged") == 0 &&
   $(findmnt -T "$staged" -no FSTYPE) == tmpfs ]] || {
  echo 'Staged UKI must be a root-owned regular file on tmpfs' >&2; exit 1
}
(( (8#$(stat -c %a "$staged") & 8#77) == 0 )) || {
  echo 'Staged UKI is readable by non-root' >&2; exit 1
}
[[ $(sha256sum "$staged" | cut -d' ' -f1) == "$new_sha" ]] || {
  echo 'Staged UKI hash mismatch' >&2; exit 1
}
other=A
[[ $slot == A ]] && other=B
target="/boot/EFI/Gentoo/$slot.efi"
known="/boot/EFI/Gentoo/$other.efi"
fallback=/boot/EFI/BOOT/BOOTX64.EFI
[[ -d /boot/EFI/Gentoo && ! -L /boot/EFI/Gentoo ]] || { echo 'UKI slot directory is unsafe' >&2; exit 1; }
for file in "$known" "$fallback"; do
  [[ -f $file && ! -L $file && $(stat -c %u "$file") == 0 ]] || {
    echo "Missing or unsafe known UKI: $file" >&2; exit 1
  }
  (( (8#$(stat -c %a "$file") & 8#77) == 0 )) || { echo "Unsafe ESP mode: $file" >&2; exit 1; }
done
[[ $(sha256sum "$known" | cut -d' ' -f1) == "$known_sha" ]] || {
  echo 'Known slot hash mismatch' >&2; exit 1
}
fallback_sha=$(sha256sum "$fallback" | cut -d' ' -f1)
[[ $fallback_sha == "$known_sha" || ( $old_sha != absent && $fallback_sha == "$old_sha" ) ]] || {
  echo 'Fallback UKI is not the known or previous candidate image' >&2; exit 1
}
if [[ $old_sha == absent ]]; then
  [[ ! -e $target && ! -L $target ]] || { echo 'Target slot already exists' >&2; exit 1; }
else
  [[ -f $target && ! -L $target && $(stat -c %u "$target") == 0 &&
     $(sha256sum "$target" | cut -d' ' -f1) == "$old_sha" ]] || {
    echo 'Previous target slot hash mismatch' >&2; exit 1
  }
  (( (8#$(stat -c %a "$target") & 8#77) == 0 )) || { echo 'Unsafe target slot mode' >&2; exit 1; }
fi

esp_guid=$(blkid -s PARTUUID -o value "$(findmnt -no SOURCE /boot)")
[[ $esp_guid =~ ^[0-9a-fA-F-]{36}$ ]] || { echo 'ESP PARTUUID is unavailable' >&2; exit 1; }
state=$(efibootmgr -v)
[[ $state != *'BootNext:'* ]] || { echo 'Clear a pending BootNext before publishing' >&2; exit 1; }
current=$(sed -n 's/^BootCurrent: \([0-9A-Fa-f]\{4\}\)$/\U\1/p' <<< "$state")
order=$(sed -n 's/^BootOrder: \([0-9A-Fa-f,]*\)$/\U\1/p' <<< "$state")
[[ $current =~ ^[0-9A-F]{4}$ && ${order%%,*} == "$current" ]] || {
  echo 'Current boot is not the default entry' >&2; exit 1
}
entry=$(grep -E "^Boot${current}\\*[[:space:]]" <<< "$state" || true)
grep -Eiq "HD\\([0-9]+,GPT,${esp_guid},[^)]*\\)/\\\\EFI\\\\Gentoo\\\\${other}\\.efi$" <<< "$entry" || {
  echo 'Current boot is not the pinned known slot on this ESP' >&2; exit 1
}
[[ -z $(find /boot -mindepth 1 -type l -print -quit) ]] || { echo 'ESP contains a symlink' >&2; exit 1; }

temporary=''
trap '[[ -z $temporary || ! -e $temporary ]] || rm -f -- "$temporary"' EXIT
if [[ $fallback_sha != "$known_sha" ]]; then
  temporary=$(mktemp /boot/EFI/BOOT/.fallback.next.XXXXXXXX)
  install -m 600 "$known" "$temporary"
  sync -f "$temporary"
  [[ $(sha256sum "$temporary" | cut -d' ' -f1) == "$known_sha" ]] || {
    echo 'Fallback rotation copy hash mismatch' >&2; exit 1
  }
  mv -f -T -- "$temporary" "$fallback"
  temporary=''
  sync -f /boot
  [[ $(sha256sum "$fallback" | cut -d' ' -f1) == "$known_sha" ]] || {
    echo 'Fallback rotation hash mismatch' >&2; exit 1
  }
fi
temporary=$(mktemp "/boot/EFI/Gentoo/.${slot}.next.XXXXXXXX")
install -m 600 "$staged" "$temporary"
sync -f "$temporary"
[[ $(sha256sum "$temporary" | cut -d' ' -f1) == "$new_sha" ]] || {
  echo 'ESP copy hash mismatch' >&2; exit 1
}
mv -f -T -- "$temporary" "$target"
sync -f /boot
[[ $(sha256sum "$target" | cut -d' ' -f1) == "$new_sha" ]] || {
  echo 'Published slot hash mismatch' >&2; exit 1
}
echo "Published $slot ($new_sha). Verify both slots, then set one-shot BootNext separately."
