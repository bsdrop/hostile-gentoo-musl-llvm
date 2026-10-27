#!/usr/bin/env bash
# Only run Portage while the separately keyed home mapper is closed.
set -euo pipefail
[[ $EUID -eq 0 && $# -gt 0 ]] || {
  echo "Usage: $0 [--check | EMERGE_ARGUMENT...] (as root)" >&2; exit 2
}
[[ $(getenforce) == Enforcing ]] &&
  sestatus | grep -Eq 'Loaded policy name:[[:space:]]+strict$' || {
  echo 'Require strict SELinux Enforcing for package operations' >&2; exit 1
}
[[ -x /usr/local/sbin/gentooshit-homectl && -x /usr/bin/emerge ]] || {
  echo 'Home control or Portage is missing' >&2; exit 1
}
exec 9>/run/gentooshit-home-operation.lock
flock -n 9 || { echo 'Another home or package operation is active' >&2; exit 1; }
[[ $(/usr/local/sbin/gentooshit-homectl status) == LOCKED &&
   ! -e /run/gentooshit-home-key &&
   ! -L /run/gentooshit-home-key ]] || {
  echo 'Home is open, inconsistent, or its unlock key is still in /run' >&2; exit 1
}
if [[ $# -eq 1 && $1 == --check ]]; then
  echo 'PASS  independently keyed home is locked before Portage'
  exit 0
fi
exec /usr/bin/emerge "$@"
