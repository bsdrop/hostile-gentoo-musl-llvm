#!/usr/bin/env bash
# Remove boot services that have no work in this installed OpenRC system.
# This changes future runlevels only; it does not stop running services or
# prevent optional OpenRC dependencies (for example, hwclock -> modules).
set -euo pipefail
[[ ( $# -eq 1 || $# -eq 2 ) && ( $1 == --check || $1 == --apply ) ]] || {
  echo "Usage: $0 --check|--apply [--skip-kernel]" >&2; exit 2
}
[[ $# -eq 1 || $2 == --skip-kernel ]] || {
  echo "Usage: $0 --check|--apply [--skip-kernel]" >&2; exit 2
}
[[ $EUID -eq 0 && -r /etc/fstab && -d /etc/runlevels ]] || {
  echo 'Run as root in an installed OpenRC system' >&2; exit 1
}
command -v rc-update >/dev/null || { echo 'OpenRC rc-update is required' >&2; exit 1; }
apply=0
[[ $1 != --apply ]] || apply=1
skip_kernel=0
[[ $# -eq 1 ]] || skip_kernel=1

no_network_mounts() {
  local device mountpoint fstype options rest
  while read -r device mountpoint fstype options rest; do
    [[ -n ${device:-} && $device != \#* ]] || continue
    case $fstype in
      nfs|nfs4|cifs|smb3|sshfs|9p|ceph|glusterfs) return 1 ;;
    esac
    [[ ,${options:-}, != *,_netdev,* ]] || return 1
  done < /etc/fstab
  return 0
}

no_binfmt_entries() {
  local directory
  for directory in /etc/binfmt.d /run/binfmt.d /usr/lib/binfmt.d; do
    [[ ! -d $directory || -z $(find "$directory" -maxdepth 1 -type f -name '*.conf' -print -quit) ]] || return 1
  done
  [[ ! -d /proc/sys/fs/binfmt_misc ||
     -z $(find /proc/sys/fs/binfmt_misc -maxdepth 1 -type f ! -name register ! -name status -print -quit) ]]
}

remove_if_present() {
  local service=$1 level=$2 reason=$3
  [[ -L /etc/runlevels/$level/$service ]] || return 0
  if (( apply )); then
    rc-update del "$service" "$level"
    [[ ! -e /etc/runlevels/$level/$service ]] || {
      echo "Failed to remove $service from $level" >&2; exit 1
    }
    printf 'Removed %s from %s: %s\n' "$service" "$level" "$reason"
  else
    printf 'Would remove %s from %s: %s\n' "$service" "$level" "$reason"
  fi
}

if (( ! skip_kernel )) && [[ -s /proc/config.gz ]] &&
   zcat /proc/config.gz | grep -x '# CONFIG_MODULES is not set' >/dev/null; then
  remove_if_present modules boot 'kernel has no module loader'
  remove_if_present kmod-static-nodes sysinit 'kernel has no loadable modules'
fi
if no_network_mounts; then
  remove_if_present netmount default 'fstab has no network filesystem or _netdev entry'
fi
if no_binfmt_entries; then
  remove_if_present binfmt boot 'no configured or registered extra binary formats'
fi

# A confined administrator can update runlevel symlinks but fail to execute
# service-specific init-script labels while OpenRC rebuilds its persistent
# dependency cache. At the next boot, init_t must regenerate an incomplete
# cache; do not touch the live tree or stop a running service here.
if [[ -r /var/cache/rc/deptree ]]; then
  for service in auditd seatd; do
    [[ -L /etc/runlevels/default/$service ]] || continue
    if ! grep -Eq "^depinfo_[0-9]+_service='$service'$" /var/cache/rc/deptree; then
      if (( apply )); then
        rm -f /var/cache/rc/deptree /var/cache/rc/depconfig
        echo "Invalidated incomplete OpenRC cache: $service was missing; verify it after reboot"
      else
        echo "Would invalidate incomplete OpenRC cache: $service is missing"
      fi
      break
    fi
  done
fi
