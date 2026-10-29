#!/usr/bin/env bash
# Check or repair the installed roots against the loaded strict SELinux policy.
# Run in the booted source guest; --apply makes the relabel explicit.
set -euo pipefail
case "${1:-}" in
  --check) apply=0 ;;
  --apply) apply=1 ;;
  *) echo "Usage: $0 --check|--apply" >&2; exit 2 ;;
esac
[[ $# -eq 1 && $EUID -eq 0 ]] || { echo 'Run as root with one mode' >&2; exit 2; }
[[ $(getenforce) == Enforcing ]] &&
  sestatus | grep -Eq 'Loaded policy name:[[:space:]]+strict$' || {
  echo 'Boot the strict/enforcing source before checking installed labels' >&2; exit 1
}
roots=(/etc /usr)
[[ -d /etc && ! -L /etc && -d /usr && ! -L /usr ]] || {
  echo 'Installed SELinux roots must be real directories' >&2; exit 1
}
if [[ -e /opt || -L /opt ]]; then
  [[ -d /opt && ! -L /opt ]] || { echo '/opt must be a real directory' >&2; exit 1; }
  roots+=(/opt)
fi
if ((apply)); then
  echo 'Reconciling installed SELinux file contexts before source handoff'
  restorecon -RF "${roots[@]}"
fi
suspect="$(find "${roots[@]}" -xdev -context '*portage_tmp_t*' -print -quit)"
[[ -z "$suspect" ]] || {
  echo "Portage temporary label remains: $suspect" >&2; exit 1
}
(
  export LC_ALL=C
  set -o pipefail
  find "${roots[@]}" -xdev -print0 |
    xargs -0 -r -n64 matchpathcon -V 2>&1 |
    awk '$0 !~ / verified\.$/ {
           bad++
           if (bad <= 8) print > "/dev/stderr"
         }
         END {
           if (bad) {
             printf "%d installed paths differ from strict policy contexts\n", bad > "/dev/stderr"
             exit 1
           }
         }'
)
echo 'PASS  installed /etc, /usr and /opt SELinux contexts match strict policy'
