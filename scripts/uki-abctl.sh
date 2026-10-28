#!/usr/bin/env bash
# Change only UEFI boot selection for two already-installed, signed UKI slots.
set -euo pipefail

usage() {
  echo "Usage: $0 [--physical-verity-root ROOT_HASH] trial|promote|rollback KNOWN_SLOT KNOWN_BOOT_ID CANDIDATE_BOOT_ID A_SHA256 B_SHA256" >&2
  exit 2
}
physical_root_hash=''
if [[ ${1:-} == --physical-verity-root ]]; then
  [[ $# -eq 8 && $2 =~ ^[0-9a-f]{64}$ ]] || usage
  physical_root_hash=$2
  shift 2
fi
[[ $# -eq 6 ]] || usage
action=$1 known_slot=$2 known_id=${3^^} candidate_id=${4^^} a_sha=$5 b_sha=$6
[[ $EUID -eq 0 && -d /sys/firmware/efi/efivars ]] || { echo 'UEFI root guest required' >&2; exit 2; }
[[ $action == trial || $action == promote || $action == rollback ]] || usage
[[ $known_slot == A || $known_slot == B ]] || usage
[[ $known_id =~ ^[0-9A-F]{4}$ && $candidate_id =~ ^[0-9A-F]{4}$ && $known_id != "$candidate_id" ]] || usage
[[ $a_sha =~ ^[0-9a-f]{64}$ && $b_sha =~ ^[0-9a-f]{64}$ && $a_sha != "$b_sha" ]] || usage
for tool in efibootmgr findmnt blkid cryptsetup sha256sum od stat getenforce lsblk; do
  command -v "$tool" >/dev/null || { echo "Missing $tool" >&2; exit 1; }
done

efi_flag() {
  local name=$1 expected=$2 root=${3:-/sys/firmware/efi/efivars} file value_hex
  [[ $name == SecureBoot || $name == SetupMode || $name == AuditMode ]] &&
    [[ $expected == 0 || $expected == 1 ]] || return 1
  file=$root/$name-8be4df61-93ca-11d2-aa0d-00e098032b8c
  [[ -f $file && ! -L $file && $(stat -c %s "$file") == 5 ]] || return 1
  printf -v value_hex '%02x' "$expected"
  [[ $(od -An -tx1 -N5 "$file" | tr -d '[:space:]') == "06000000$value_hex" ]]
}
efi_enforced() {
  local root=${1:-/sys/firmware/efi/efivars} audit
  audit=$root/AuditMode-8be4df61-93ca-11d2-aa0d-00e098032b8c
  efi_flag SecureBoot 1 "$root" && efi_flag SetupMode 0 "$root" || return 1
  [[ ! -e $audit && ! -L $audit ]] || efi_flag AuditMode 0 "$root"
}
efi_enforced || { echo 'Secure Boot is not enforced' >&2; exit 1; }
[[ $(getenforce) == Enforcing ]] || { echo 'SELinux is not enforcing' >&2; exit 1; }
[[ $(findmnt -no FSTYPE /boot) == vfat ]] || { echo 'ESP is not mounted at /boot' >&2; exit 1; }
physical_root_active() {
  local expected=$1 root_source root_options store_source store_options status field value
  command -v veritysetup >/dev/null || { echo 'Missing veritysetup' >&2; return 1; }
  root_source=$(findmnt -no SOURCE /)
  root_options=$(findmnt -no OPTIONS /)
  [[ $(readlink -f "${root_source%%\[*}") == \
     $(readlink -f /dev/mapper/gentooshit-physical-verified-root) &&
     $(findmnt -no FSTYPE /) == ext4 &&
     ,$root_options, == *,ro,* && ,$root_options, == *,norecovery,* ]] || {
    echo 'Root is not the read-only physical dm-verity mount' >&2; return 1
  }
  status=$(veritysetup status gentooshit-physical-verified-root) || return 1
  for field in 'type:VERITY' 'status:verified' 'mode:readonly' \
      'hash name:sha256' 'hash type:1' 'data block:4096' 'hash block:4096' \
      'hash offset:0' "root hash:$expected"; do
    value=${field#*:}
    field=${field%%:*}
    [[ $(grep -Eic "^[[:space:]]*${field}:[[:space:]]*${value}[[:space:]]*$" <<< "$status") -eq 1 ]] || {
      echo "Physical dm-verity $field differs from the independent root pin" >&2; return 1
    }
  done
  store_source=$(findmnt -no SOURCE /run/gentooshit-physical-verity-store)
  store_options=$(findmnt -no OPTIONS /run/gentooshit-physical-verity-store)
  [[ $(readlink -f "${store_source%%\[*}") == $(readlink -f /dev/mapper/cryptroot) &&
     $(findmnt -no FSTYPE /run/gentooshit-physical-verity-store) == btrfs &&
     ,$store_options, == *,ro,* && ,$store_options, == *,nosuid,* &&
     ,$store_options, == *,nodev,* && ,$store_options, == *,noexec,* ]] &&
    cryptsetup status cryptroot >/dev/null || {
    echo 'Encrypted physical image store is not the reviewed read-only mount' >&2; return 1
  }
}
if [[ -n $physical_root_hash ]]; then
  physical_root_active "$physical_root_hash" || exit 1
else
  root_source=$(findmnt -no SOURCE /)
  [[ $(readlink -f "${root_source%%\[*}") == $(readlink -f /dev/mapper/cryptroot) ]] || {
    echo 'Root is not mounted from cryptroot' >&2; exit 1
  }
  cryptsetup status cryptroot >/dev/null || { echo 'cryptroot is not active' >&2; exit 1; }
fi
esp_device=$(findmnt -no SOURCE /boot)
esp_guid=$(blkid -s PARTUUID -o value "$esp_device")
[[ $esp_guid =~ ^[0-9a-fA-F-]{36}$ ]] || { echo 'ESP PARTUUID is unavailable' >&2; exit 1; }
esp_devnum=$(lsblk --nodeps --noheadings --raw --output MAJ:MIN "$esp_device")
[[ $esp_devnum =~ ^[0-9]+:[0-9]+$ ]] || { echo 'ESP block identity is unavailable' >&2; exit 1; }
unique_esp_partuuid() {
  local sys_root=$1 guid=$2 device=$3 uevent field count=0 found=''
  for uevent in "$sys_root"/class/block/*/uevent; do
    [[ -r $uevent ]] || continue
    while IFS= read -r field; do
      [[ ${field,,} != "partuuid=${guid,,}" ]] || {
        count=$((count + 1))
        read -r found < "${uevent%/uevent}/dev" || return 1
      }
    done < "$uevent"
  done
  [[ $count -eq 1 && $found == "$device" ]]
}
unique_esp_partuuid /sys "$esp_guid" "$esp_devnum" || {
  echo 'ESP PARTUUID is duplicated or belongs to another partition' >&2; exit 1
}
esp_sys=$(readlink -f "/sys/dev/block/$esp_devnum")
# Linux sysfs start/size use 512-byte sectors; UEFI HD() uses logical LBAs.
[[ -r $esp_sys/partition && -r $esp_sys/start && -r $esp_sys/size &&
   -r $esp_sys/../queue/logical_block_size ]] || {
  echo 'ESP partition geometry is unavailable' >&2; exit 1
}
read -r esp_part_no < "$esp_sys/partition"
read -r esp_start_sectors < "$esp_sys/start"
read -r esp_size_sectors < "$esp_sys/size"
read -r esp_logical < "$esp_sys/../queue/logical_block_size"
[[ $esp_part_no =~ ^[1-9][0-9]*$ && $esp_start_sectors =~ ^[1-9][0-9]*$ &&
   $esp_size_sectors =~ ^[1-9][0-9]*$ && $esp_logical =~ ^[1-9][0-9]*$ ]] || {
  echo 'ESP partition geometry is malformed' >&2; exit 1
}
(( esp_logical >= 512 && esp_logical % 512 == 0 &&
   esp_start_sectors * 512 % esp_logical == 0 &&
   esp_size_sectors * 512 % esp_logical == 0 )) || {
  echo 'ESP partition geometry is not LBA aligned' >&2; exit 1
}
esp_start_lba=$((esp_start_sectors * 512 / esp_logical))
esp_size_lba=$((esp_size_sectors * 512 / esp_logical))
printf -v esp_start_hex '0x%x' "$esp_start_lba"
printf -v esp_size_hex '0x%x' "$esp_size_lba"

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
known_sha=$a_sha
[[ $known_slot != B ]] || known_sha=$b_sha
trial_fallback_ok() {
  [[ $1 != trial || $2 == "$3" ]]
}
if ! trial_fallback_ok "$action" "$fallback_sha" "$known_sha"; then
  echo 'One-shot trial requires the fallback UKI to match the known slot' >&2
  exit 1
fi

candidate_slot=A
[[ $known_slot == A ]] && candidate_slot=B
boot_headers() {
  local raw=$1 next_count
  [[ $(grep -Eic '^BootCurrent:' <<< "$raw") -eq 1 &&
     $(grep -Eic '^BootOrder:' <<< "$raw") -eq 1 ]] || return 1
  current=$(sed -n 's/^BootCurrent: \([0-9A-Fa-f]\{4\}\)$/\U\1/p' <<< "$raw")
  order=$(sed -n 's/^BootOrder: \([0-9A-Fa-f,]*\)$/\U\1/p' <<< "$raw")
  [[ $current =~ ^[0-9A-F]{4}$ &&
     $order =~ ^[0-9A-F]{4}(,[0-9A-F]{4})*$ ]] || return 1
  next_count=$(grep -Eic '^BootNext:' <<< "$raw" || true)
  [[ $next_count -le 1 ]] || return 1
  next=''
  if [[ $next_count -eq 1 ]]; then
    next=$(sed -n 's/^BootNext: \([0-9A-Fa-f]\{4\}\)$/\U\1/p' <<< "$raw")
    [[ $next =~ ^[0-9A-F]{4}$ ]] || return 1
  fi
}
state=$(efibootmgr -v)
boot_headers "$state" || { echo 'UEFI boot headers are missing, duplicated or malformed' >&2; exit 1; }

entry_matches() {
  local id=$1 slot=$2 line
  local -a matches=()
  mapfile -t matches < <(grep -E "^Boot${id}\\*?[[:space:]]" <<< "$state" || true)
  [[ ${#matches[@]} -eq 1 ]] || { echo "Boot$id is missing or duplicated" >&2; return 1; }
  line=${matches[0]}
  [[ $line == "Boot${id}"\** ]] || { echo "Boot$id is not active" >&2; return 1; }
  [[ $(grep -oE 'HD\(' <<< "$line" | wc -l) -eq 1 ]] || {
    echo "Boot$id has an ambiguous device path" >&2; return 1
  }
  grep -Eiq "HD\\(${esp_part_no},GPT,${esp_guid},(0x0*${esp_start_hex#0x}|0*${esp_start_lba}),(0x0*${esp_size_hex#0x}|0*${esp_size_lba})\\)/(\\\\EFI\\\\Gentoo\\\\${slot}\\.efi|File\\(\\\\EFI\\\\Gentoo\\\\${slot}\\.efi\\))$" <<< "$line"
}
entry_matches "$known_id" "$known_slot" || { echo 'Known boot entry does not match the pinned ESP slot' >&2; exit 1; }
entry_matches "$candidate_id" "$candidate_slot" || { echo 'Candidate boot entry does not match the pinned ESP slot' >&2; exit 1; }
parse_unique_order() {
  local value=$1 id
  local -A seen=()
  [[ $value =~ ^[0-9A-F]{4}(,[0-9A-F]{4})*$ ]] || return 1
  IFS=, read -r -a ids <<< "$value"
  for id in "${ids[@]}"; do
    [[ -z ${seen[$id]+yes} ]] || return 1
    seen[$id]=1
  done
}
parse_unique_order "$order" || { echo 'BootOrder is malformed or has duplicate entries' >&2; exit 1; }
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
