#!/usr/bin/env bash
# Publish a host-verified signed UKI into the inactive slot of a booted guest.
set -euo pipefail
usage() {
  echo "Usage: $0 [--physical-verity-root ROOT_HASH] A|B STAGED_EFI NEW_SHA256 KNOWN_SHA256 OLD_SLOT_SHA256|absent" >&2
  exit 2
}
physical_root_hash=''
if [[ ${1:-} == --physical-verity-root ]]; then
  [[ $# -eq 7 && $2 =~ ^[0-9a-f]{64}$ ]] || usage
  physical_root_hash=$2
  shift 2
fi
[[ $# -eq 5 ]] || usage
slot=$1 staged=$2 new_sha=$3 known_sha=$4 old_sha=$5
[[ $slot == A || $slot == B ]] || usage
for digest in "$new_sha" "$known_sha"; do [[ $digest =~ ^[0-9a-f]{64}$ ]] || usage; done
[[ $old_sha == absent || $old_sha =~ ^[0-9a-f]{64}$ ]] || usage
[[ $new_sha != "$known_sha" && $new_sha != "$old_sha" ]] || {
  echo 'New UKI must differ from the known and previous candidate images' >&2; exit 2
}
[[ $EUID -eq 0 && -d /sys/firmware/efi/efivars ]] || { echo 'UEFI root guest required' >&2; exit 2; }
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
  [[ $(readlink -f "${root_source%%\[*}") == $(readlink -f /dev/mapper/cryptroot) ]] &&
    cryptsetup status cryptroot >/dev/null || { echo 'Encrypted root is not active' >&2; exit 1; }
fi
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
[[ -z $next ]] || { echo 'Clear a pending BootNext before publishing' >&2; exit 1; }
[[ ${order%%,*} == "$current" ]] || {
  echo 'Current boot is not the default entry' >&2; exit 1
}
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
entry_matches "$current" "$other" || {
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
