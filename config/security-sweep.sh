#!/usr/bin/env bash
# security-sweep.sh — the patch-management half of "security" that hardening flags do NOT cover.
# See docs/08-findings.md F13 (hardening is mitigation, not patch management).
#
# Package report only by default: it still updates local Portage metadata, then
# enumerates applicable advisories and pending @world updates. Pass --apply to
# install GLSA fixes and update @world.
#
# Requires: app-portage/gentoolkit (glsa-check). Run as root.
set -euo pipefail

APPLY=0
case "${1:-}" in
  "") ;;
  --apply) APPLY=1 ;;
  *) echo "Usage: $0 [--apply]" >&2; exit 2 ;;
esac
[[ $# -le 1 ]] || { echo "Usage: $0 [--apply]" >&2; exit 2; }

have() { command -v "$1" >/dev/null 2>&1; }

if ! have glsa-check; then
  echo "[sweep] glsa-check missing — emerge app-portage/gentoolkit first" >&2
  exit 1
fi

echo "=== [1/4] sync portage tree ==="
if have eix-sync; then eix-sync; else emerge --sync; fi

echo "=== [2/4] applicable security advisories (GLSA; ~ dnf updateinfo) ==="
# NOTE: a clean result here is NOT proof of zero vulns — many Gentoo fixes ship as plain version
# bumps with no GLSA, so this under-reports. Always pair with the @world update below.
if glsa-check -t affected; then :; else
  status=$?
  echo "[sweep] glsa-check test exited $status; review the advisory output" >&2
fi
echo "--- detail (test) ---"
if glsa-check -d affected; then :; else
  status=$?
  echo "[sweep] glsa-check detail exited $status; review the advisory output" >&2
fi

echo "=== [3/4] pending @world updates (where silent security bumps actually live) ==="
emerge -puDUv --with-bdeps=y @world

if [ "$APPLY" -eq 1 ]; then
  echo "=== [4/4] APPLY: GLSA fixes + @world update ==="
  glsa-check -f affected
  emerge -uDUv --with-bdeps=y @world
  # A strict SELinux guest can leave newly merged executables with the
  # temporary Portage build type. nftables did exactly that in the VM trial:
  # the binary existed but could not open its netlink socket. Reconcile the
  # persistent filesystem against the installed policy after every update.
  command -v restorecon >/dev/null &&
  [[ $(getenforce) != Disabled ]] || {
    echo '[sweep] active SELinux policy or restorecon missing; cannot validate update labels' >&2
    exit 1
  }
  echo '[sweep] reconciling persistent labels with the active SELinux policy'
  restorecon -RF -e /proc -e /sys -e /dev -e /run -e /boot -e /mnt \
    -e /media -e /var/tmp/portage /
  have etc-update && echo "[sweep] review config updates with etc-update / dispatch-conf"
else
  echo "=== [4/4] report-only (pass --apply to remediate) ==="
  echo "[sweep] to remediate: glsa-check -f affected ; emerge -uDUv @world"
fi
