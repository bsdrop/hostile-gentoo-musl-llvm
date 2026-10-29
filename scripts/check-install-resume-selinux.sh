#!/usr/bin/env bash
# Refuse to run the initial installer over a disk whose SELinux transition
# already advanced beyond targeted/permissive. This reads, but never edits,
# the mounted target root.
set -euo pipefail
[[ $# -eq 2 && $1 == --root ]] || {
  echo "Usage: $0 --root MOUNTED_TARGET" >&2; exit 2
}
root=$2
[[ -d $root && ! -L $root && -d $root/etc && ! -L $root/etc &&
   ! -L $root/etc/selinux &&
   ( ! -e $root/etc/selinux || -d $root/etc/selinux ) ]] || {
  echo 'Resume target lacks a real /etc directory or has a linked SELinux path' >&2; exit 1
}
config=$root/etc/selinux/config
if [[ ! -e $config && ! -L $config ]]; then
  mode=
  policy=
else
  [[ -f $config && ! -L $config && $(stat -c %s -- "$config") -le 65536 ]] || {
    echo 'Resume target SELinux configuration is not a small regular file' >&2; exit 1
  }
  declare -A seen=()
  mode=
  policy=
  while IFS= read -r line || [[ -n $line ]]; do
    [[ $line =~ ^[[:space:]]*(#|$) ]] && continue
    if [[ $line =~ ^[[:space:]]*(SELINUX|SELINUXTYPE)[[:space:]]*=[[:space:]]*([[:alnum:]_]+)[[:space:]]*(#.*)?$ ]]; then
      key=${BASH_REMATCH[1]}
      value=${BASH_REMATCH[2]}
      [[ ! -v seen[$key] ]] || {
        echo "Duplicate $key in resume target SELinux configuration" >&2; exit 1
      }
      seen[$key]=1
      if [[ $key == SELINUX ]]; then mode=$value; else policy=$value; fi
    elif [[ $line =~ ^[[:space:]]*SELINUX(TYPE)?[[:space:]]*= ]]; then
      echo 'Malformed SELinux setting on resume target' >&2; exit 1
    fi
  done < "$config"
fi
[[ -z $mode || $mode == disabled || $mode == permissive ]] &&
  [[ -z $policy || $policy == targeted ]] || {
    echo "Refusing initial-install --resume over SELinux $policy/$mode; use the verified update path" >&2
    exit 1
  }
progress_dir=$root/var/lib/gentooshit-install
marker=$progress_dir/initial-install-in-progress
[[ ! -L $root/var && ! -L $root/var/lib &&
   -d $progress_dir && ! -L $progress_dir && -O $progress_dir &&
   $(stat -c %a -- "$progress_dir") == 700 &&
   -f $marker && ! -L $marker && -O $marker &&
   $(stat -c %a -- "$marker") == 600 &&
   $(stat -c %s -- "$marker") == 19 &&
   $(<"$marker") == initial-install-v1 ]] || {
  echo 'Refusing --resume without the private initial-install-in-progress marker' >&2
  exit 1
}
echo "PASS  resumable initial install with SELinux ${policy:-not-yet-set}/${mode:-not-yet-set}"
