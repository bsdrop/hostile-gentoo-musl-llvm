#!/usr/bin/env bash
# Unlock or close a separately keyed LUKS2/Btrfs @home after the root boots.
set -euo pipefail
umask 077

usage() {
  echo "Usage: $0 status | unlock --key-file /run/gentooshit-home-key | lock" >&2
  exit 2
}
[[ $EUID -eq 0 ]] || usage
action=${1:-}
case $action in
  status|lock) [[ $# -eq 1 ]] || usage ;;
  unlock) [[ $# -eq 3 && $2 == --key-file &&
             $3 == /run/gentooshit-home-key ]] || usage ;;
  *) usage ;;
esac
if [[ $action != status ]]; then
  exec 9>/run/gentooshit-home-operation.lock
  flock -n 9 || { echo 'Another home or package operation is active' >&2; exit 1; }
fi

[[ -f /etc/gentooshit-home-layout && ! -L /etc/gentooshit-home-layout &&
   $(cat /etc/gentooshit-home-layout) == btrfs-home-luks-v1 ]] || {
  echo 'This root does not have the separate-key home layout' >&2; exit 1
}
for name in luks fs; do
  file=/etc/gentooshit-home-$name.uuid
  [[ -f $file && ! -L $file && $(stat -c '%a %u:%g' "$file") == '600 0:0' ]] || {
    echo "Missing protected home UUID record: $file" >&2; exit 1
  }
done
home_luks_uuid=$(cat /etc/gentooshit-home-luks.uuid)
home_fs_uuid=$(cat /etc/gentooshit-home-fs.uuid)
[[ $home_luks_uuid =~ ^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$ &&
   $home_fs_uuid =~ ^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$ ]] || {
  echo 'Malformed recorded home UUID' >&2; exit 1
}
[[ ! -L /home && $(findmnt -no FSTYPE /) == btrfs ]] || {
  echo 'Expected an installed Btrfs root and a real /home directory' >&2; exit 1
}
fstab_home=$(awk '$2 == "/home" {print $1, $3, $4; count++}
                    END {if (count != 1) exit 1}' /etc/fstab)
read -r fstab_device fstab_fs fstab_options <<<"$fstab_home"
[[ $fstab_device == /dev/mapper/crypthome && $fstab_fs == btrfs &&
   ",$fstab_options," == *',noauto,'* &&
   ",$fstab_options," == *',subvol=@home,'* &&
   ",$fstab_options," == *',nosuid,'* &&
   ",$fstab_options," == *',nodev,'* ]] || {
  echo 'Home fstab entry differs from the reviewed manual-unlock layout' >&2; exit 1
}
home_device=/dev/disk/by-uuid/$home_luks_uuid
[[ -b $home_device && $(cryptsetup luksUUID "$home_device") == "$home_luks_uuid" ]] || {
  echo 'The recorded home LUKS2 device is absent or changed' >&2; exit 1
}

locked() {
  [[ ! -e /dev/mapper/crypthome && ! -L /dev/mapper/crypthome ]] &&
  ! mountpoint -q /home &&
  [[ $(stat -c '%a %u:%g %C' /home) == \
     '711 0:0 system_u:object_r:home_root_t' ]] &&
  [[ -z $(find /home -mindepth 1 -print -quit) ]]
}

unlocked() {
  local source mapping
  mountpoint -q /home || return 1
  [[ $(findmnt -no FSROOT /home) == /@home &&
     $(findmnt -no FSTYPE /home) == btrfs &&
     $(blkid -s UUID -o value /dev/mapper/crypthome) == "$home_fs_uuid" ]] || return 1
  source=$(findmnt -no SOURCE /home) || return 1
  [[ $(readlink -f "${source%%\[*}") == \
     $(readlink -f /dev/mapper/crypthome) ]] || return 1
  mapping=$(cryptsetup status crypthome | sed -n 's/^[[:space:]]*device:[[:space:]]*//p') || return 1
  [[ $(readlink -f "$mapping") == $(readlink -f "$home_device") &&
     $(stat -c '%a %u:%g %C' /home) == \
       '711 0:0 system_u:object_r:home_root_t' &&
     $(stat -c '%a %u:%g %C' /home/desktop) == \
       '700 1000:1000 user_u:object_r:user_home_dir_t' ]] || return 1
  matchpathcon -V /home /home/desktop /home/desktop/.ssh >/dev/null
}

case $action in
  status)
    if unlocked; then echo UNLOCKED
    elif locked; then echo LOCKED
    else echo 'Inconsistent home mount or mapper state' >&2; exit 1
    fi ;;
  unlock)
    [[ $(getenforce) == Enforcing ]] &&
      sestatus | grep -Eq 'Loaded policy name:[[:space:]]+strict$' || {
      echo 'Require strict SELinux Enforcing before home unlock' >&2; exit 1
    }
    locked || { echo 'Home is not in the reviewed locked state' >&2; exit 1; }
    key_file=$3
    [[ -f $key_file && ! -L $key_file && -s $key_file &&
       $(stat -c '%a %u:%g' "$key_file") == '600 0:0' &&
       $(findmnt -T "$key_file" -no FSTYPE) == tmpfs ]] || {
      echo 'Home key must be a protected file on /run tmpfs' >&2; exit 1
    }
    cleanup_unlock() {
      mountpoint -q /home && umount /home || true
      [[ ! -e /dev/mapper/crypthome ]] || cryptsetup close crypthome || true
      [[ ! -e $key_file ]] || unlink "$key_file" || true
    }
    trap cleanup_unlock EXIT
    # cryptsetup transitions to lvm_t. A file newly received by sysadm_t in
    # /run can otherwise acquire a type that lvm_t cannot read.
    chcon -t lvm_tmpfs_t "$key_file"
    [[ $(stat -c %C "$key_file") == *:object_r:lvm_tmpfs_t ]] || {
      echo 'Home key did not receive the confined cryptsetup tmpfs type' >&2; exit 1
    }
    cryptsetup open --key-file "$key_file" "$home_device" crypthome
    [[ $(blkid -s UUID -o value /dev/mapper/crypthome) == "$home_fs_uuid" ]] || {
      echo 'Unlocked home filesystem UUID differs from the recorded value' >&2; exit 1
    }
    mount /home
    unlocked || { echo 'Unlocked home failed mount and label checks' >&2; exit 1; }
    unlink "$key_file"
    trap - EXIT
    echo 'UNLOCKED' ;;
  lock)
    unlocked || { echo 'Home is not in the reviewed unlocked state' >&2; exit 1; }
    [[ -z $(ps -u desktop -o pid=) ]] || {
      echo 'Desktop processes still use home' >&2; exit 1
    }
    [[ $(findmnt -rn -S /dev/mapper/crypthome -o TARGET) == /home ]] || {
      echo 'The home mapper has another mount' >&2; exit 1
    }
    umount /home
    cryptsetup close crypthome
    locked || { echo 'Home did not reach the reviewed locked state' >&2; exit 1; }
    echo 'LOCKED' ;;
esac
