#!/usr/bin/env bash
# Change only UEFI boot selection for two already-installed, signed UKI slots.
set -euo pipefail

usage() {
  echo "Usage: $0 trial|promote|rollback KNOWN_SLOT KNOWN_BOOT_ID CANDIDATE_BOOT_ID A_SHA256 B_SHA256" >&2
  exit 2
}
[[ $# -eq 6 ]] || usage
action=$1 known_slot=$2 known_id=${3^^} candidate_id=${4^^} a_sha=$5 b_sha=$6
[[ $EUID -eq 0 && -d /sys/firmware/efi/efivars ]] || { echo 'UEFI root guest required' >&2; exit 2; }
[[ $action == trial || $action == promote || $action == rollback ]] || usage
[[ $known_slot == A || $known_slot == B ]] || usage
[[ $known_id =~ ^[0-9A-F]{4}$ && $candidate_id =~ ^[0-9A-F]{4}$ && $known_id != "$candidate_id" ]] || usage
[[ $a_sha =~ ^[0-9a-f]{64}$ && $b_sha =~ ^[0-9a-f]{64}$ && $a_sha != "$b_sha" ]] || usage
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
[[ $(readlink -f "${root_source%%\[*}") == $(readlink -f /dev/mapper/cryptroot) ]] || {
  echo 'Root is not mounted from cryptroot' >&2; exit 1
}
cryptsetup status cryptroot >/dev/null || { echo 'cryptroot is not active' >&2; exit 1; }
esp_device=$(findmnt -no SOURCE /boot)
esp_guid=$(blkid -s PARTUUID -o value "$esp_device")
[[ $esp_guid =~ ^[0-9a-fA-F-]{36}$ ]] || { echo 'ESP PARTUUID is unavailable' >&2; exit 1; }

for slot in A B; do
  file="/boot/EFI/Gentoo/$slot.efi"
  [[ -f $file && ! -L $file && $(stat -c %u "$file") == 0 ]] &&
    (( (8#$(stat -c %a "$file") & 8#77) == 0 )) || {
    echo "Missing or unsafe $file" >&2; exit 1
  }
  if [[ $slot == A ]]; then expected=$a_sha; else expected=$b_sha; fi
  [[ $(sha256sum "$file" | cut -d' ' -f1) == "$expected" ]] || {
    echo "Hash mismatch: $file" >&2; exit 1
  }
done
fallback=/boot/EFI/BOOT/BOOTX64.EFI
[[ -f $fallback && ! -L $fallback && $(stat -c %u "$fallback") == 0 ]] &&
  (( (8#$(stat -c %a "$fallback") & 8#77) == 0 )) || {
  echo 'Missing or unsafe fallback UKI' >&2; exit 1
}
fallback_sha=$(sha256sum "$fallback" | cut -d' ' -f1)
[[ $fallback_sha == "$a_sha" || $fallback_sha == "$b_sha" ]] || {
  echo 'Fallback UKI does not match either pinned slot' >&2; exit 1
}

candidate_slot=A
[[ $known_slot == A ]] && candidate_slot=B
state=$(efibootmgr -v)
current=$(sed -n 's/^BootCurrent: \([0-9A-Fa-f]\{4\}\)$/\U\1/p' <<< "$state")
next=$(sed -n 's/^BootNext: \([0-9A-Fa-f]\{4\}\)$/\U\1/p' <<< "$state")
order=$(sed -n 's/^BootOrder: \([0-9A-Fa-f,]*\)$/\U\1/p' <<< "$state")
[[ $current =~ ^[0-9A-F]{4}$ && -n $order ]] || { echo 'Cannot read UEFI boot state' >&2; exit 1; }

entry_matches() {
  local id=$1 slot=$2 line
  line=$(grep -E "^Boot${id}\\*?[[:space:]]" <<< "$state" || true)
  [[ $line == "Boot${id}"\** ]] || { echo "Boot$id is not active" >&2; return 1; }
  grep -Eiq "HD\\([0-9]+,GPT,${esp_guid},[^)]*\\)/\\\\EFI\\\\Gentoo\\\\${slot}\\.efi$" <<< "$line"
}
entry_matches "$known_id" "$known_slot" || { echo 'Known boot entry does not match the pinned ESP slot' >&2; exit 1; }
entry_matches "$candidate_id" "$candidate_slot" || { echo 'Candidate boot entry does not match the pinned ESP slot' >&2; exit 1; }
IFS=, read -r -a ids <<< "$order"
known_count=0 candidate_count=0
for id in "${ids[@]}"; do
  [[ $id != "$known_id" ]] || known_count=$((known_count+1))
  [[ $id != "$candidate_id" ]] || candidate_count=$((candidate_count+1))
done
[[ $known_count -eq 1 && $candidate_count -eq 1 ]] || {
  echo 'Both slots must occur exactly once in BootOrder' >&2; exit 1
}
if [[ $action == rollback ]]; then
  [[ ${ids[0]} == "$known_id" || ${ids[0]} == "$candidate_id" ]] || {
    echo 'Neither pinned slot is first in BootOrder' >&2; exit 1
  }
else
  [[ ${ids[0]} == "$known_id" ]] || { echo 'Known slot is not first in BootOrder' >&2; exit 1; }
fi

case $action in
  trial)
    [[ $current == "$known_id" && -z $next ]] || { echo 'Trial requires the known slot running and no BootNext' >&2; exit 1; }
    efibootmgr -n "$candidate_id" >/dev/null
    [[ $(efibootmgr | sed -n 's/^BootNext: \([0-9A-Fa-f]\{4\}\)$/\U\1/p') == "$candidate_id" ]] || {
      echo 'BootNext write did not persist' >&2; exit 1
    }
    echo "One-shot trial set: $candidate_slot (Boot$candidate_id). Reboot to test; default remains $known_slot."
    ;;
  promote)
    [[ $current == "$candidate_id" && -z $next ]] || { echo 'Promotion requires the candidate to be the current one-shot boot' >&2; exit 1; }
    new_order=$candidate_id
    for id in "${ids[@]}"; do [[ $id == "$candidate_id" ]] || new_order+=",$id"; done
    efibootmgr -o "$new_order" >/dev/null
    [[ $(efibootmgr | sed -n 's/^BootOrder: \([0-9A-Fa-f,]*\)$/\U\1/p') == "$new_order" ]] || {
      echo 'BootOrder write did not persist' >&2; exit 1
    }
    echo "Promoted $candidate_slot (Boot$candidate_id); $known_slot remains the next fallback entry."
    ;;
  rollback)
    [[ -z $next ]] || efibootmgr -N >/dev/null
    [[ -z $(efibootmgr | sed -n '/^BootNext:/p') ]] || { echo 'BootNext clear did not persist' >&2; exit 1; }
    new_order=$known_id
    for id in "${ids[@]}"; do [[ $id == "$known_id" ]] || new_order+=",$id"; done
    efibootmgr -o "$new_order" >/dev/null
    [[ $(efibootmgr | sed -n 's/^BootOrder: \([0-9A-Fa-f,]*\)$/\U\1/p') == "$new_order" ]] || {
      echo 'Rollback BootOrder write did not persist' >&2; exit 1
    }
    echo "Default rolled back to $known_slot (Boot$known_id); pending trial cleared."
    ;;
esac
