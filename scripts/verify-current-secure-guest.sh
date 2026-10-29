#!/usr/bin/env bash
# Run the repository's current encrypted-guest checks over pinned SSH.
# This default-mode check needs no signing key or LUKS secret on the host.
set -euo pipefail
[[ $# -eq 0 ]] || { echo "Usage: $0" >&2; exit 2; }
REPO="$(cd "$(dirname "$0")/.." && pwd)"
command -v tar >/dev/null || { echo 'Host tar is required' >&2; exit 1; }
for name in verify-secure-guest.sh verify-home-boundary.sh; do
  [[ -f "$REPO/scripts/$name" && ! -L "$REPO/scripts/$name" ]] || {
    echo "Missing regular verifier input: $name" >&2; exit 1
  }
done

# The root-owned temporary directory is on guest tmpfs and removed on exit.
guest_command='set -euo pipefail
umask 077
work=$(mktemp -d /run/gentooshit-secure-verify.XXXXXXXX)
trap '\''rm -rf -- "$work"'\'' EXIT
tar -xf - -C "$work" --no-same-owner --no-same-permissions
test -f "$work/verify-secure-guest.sh" && test ! -L "$work/verify-secure-guest.sh"
test -f "$work/verify-home-boundary.sh" && test ! -L "$work/verify-home-boundary.sh"
chmod 700 "$work/verify-secure-guest.sh" "$work/verify-home-boundary.sh"
bash "$work/verify-secure-guest.sh"'
tar -C "$REPO/scripts" -cf - verify-secure-guest.sh verify-home-boundary.sh |
  "$REPO/scripts/gssh" "$guest_command"
