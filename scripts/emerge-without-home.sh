#!/usr/bin/env bash
# Run Portage with the separately mounted @home hidden from its normal path.
# This reduces routine package-build exposure; privileged code can still
# reopen the same LUKS/Btrfs device, so it is not a hostile-ebuild sandbox.
set -euo pipefail

[[ $EUID -eq 0 && $# -gt 0 ]] || {
  echo "Usage: $0 [--check | EMERGE_ARGUMENT...] (as root)" >&2; exit 2
}
[[ $(getenforce) == Enforcing ]] &&
  sestatus | grep -Eq 'Loaded policy name:[[:space:]]+strict$' || {
  echo 'Require strict SELinux Enforcing before a package operation' >&2; exit 1
}
root_subvol=$(findmnt -no FSROOT /)
[[ ( $root_subvol == /@ ||
     $root_subvol =~ ^/@[A-Za-z0-9][A-Za-z0-9._-]{0,63}$ ) &&
   $root_subvol != /@home && $root_subvol != /@swap &&
   $root_subvol != /@snapshots &&
   -f /etc/gentooshit-home-layout && ! -L /etc/gentooshit-home-layout &&
   $(cat /etc/gentooshit-home-layout) == btrfs-home-v1 &&
   $(findmnt -no FSROOT /home) == /@home &&
   $(findmnt -no FSTYPE /home) == btrfs ]] || {
  echo 'Require the reviewed separate @home layout' >&2; exit 1
}
home_source=$(findmnt -no SOURCE /home)
root_source=$(findmnt -no SOURCE /)
[[ $(readlink -f "${home_source%%\[*}") == /dev/dm-* &&
   $(readlink -f "${home_source%%\[*}") == \
     $(readlink -f "${root_source%%\[*}") &&
   $(readlink -f "${root_source%%\[*}") == \
     $(readlink -f /dev/mapper/cryptroot) ]] || {
  echo 'Root and home must be on the same reviewed cryptroot mapper' >&2; exit 1
}
[[ -x /usr/bin/emerge && -x /usr/bin/unshare ]] || {
  echo 'Portage or mount namespace support is missing' >&2; exit 1
}
case $(pwd -P) in
  /home|/home/*)
    echo 'Start the package operation outside the home tree' >&2; exit 1 ;;
esac
for fd in /proc/$$/fd/*; do
  target=$(readlink "$fd") || continue
  case $target in
    /home|/home/*)
      echo 'An inherited file descriptor still reaches home' >&2; exit 1 ;;
  esac
done
cd /

# --propagation unchanged avoids making / private, which strict refpolicy
# denies. Make only the mounts we replace private inside the new namespace.
# A fresh PID namespace plus procfs prevents /proc/1/root from exposing the
# host namespace's original /home after the overmount.
exec /usr/bin/unshare --mount --pid --fork --propagation unchanged -- \
  /bin/bash -c '
    set -euo pipefail
    mount --make-rprivate /home
    mount --make-rprivate /proc
    mount -t tmpfs -o mode=0700,nosuid,nodev,noexec,size=1m tmpfs /home
    mount -t proc -o nosuid,nodev,noexec proc /proc
    [[ $(findmnt -rn -o FSTYPE,FSROOT,PROPAGATION /home | tail -n 1) == "tmpfs / private" &&
       $(stat -f -c %T /home) == tmpfs &&
       $(findmnt -rn -o FSTYPE /proc | tail -n 1) == proc &&
       ! -e /home/desktop &&
       ! -e /proc/1/root/home/desktop ]]
    while read -r fsroot target; do
      [[ $fsroot != /@home || $target != /home ]] || continue
      case $fsroot in
        /|/@home|/@home/*)
          echo "An alternate Btrfs mount exposes home at $target" >&2
          exit 1 ;;
      esac
    done < <(findmnt -rn -t btrfs -o FSROOT,TARGET)
    if [[ $# -eq 1 && $1 == --check ]]; then
      echo "PASS  Portage mount/PID namespace hides the home path"
      exit 0
    fi
    /usr/bin/emerge "$@" &
    child=$!
    trap '\''kill -TERM "$child" 2>/dev/null || true'\'' INT TERM
    wait "$child"
  ' gentooshit-emerge "$@"
