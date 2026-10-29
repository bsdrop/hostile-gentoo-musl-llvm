#!/usr/bin/env bash
# Run the repository's current plain-guest checks over an already pinned SSH
# connection. The guest's older installed verifier is not authoritative.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
case "${1:-}" in
  ""|--final-kernel|--hardware-candidate) ;;
  *) echo "Usage: $0 [--final-kernel|--hardware-candidate]" >&2; exit 2 ;;
esac
[[ $# -le 1 ]] || { echo "Usage: $0 [--final-kernel|--hardware-candidate]" >&2; exit 2; }
command -v tar >/dev/null || { echo 'Host tar is required' >&2; exit 1; }
for name in verify-guest.sh verify-home-boundary.sh; do
  [[ -f "$REPO/scripts/$name" && ! -L "$REPO/scripts/$name" ]] || {
    echo "Missing regular verifier input: $name" >&2; exit 1
  }
done

# The root-owned temporary directory and files disappear on normal SSH exit.
# A lost SSH connection can leave them on /run tmpfs until the next reboot.
guest_command='set -euo pipefail
umask 077
work=$(mktemp -d /run/gentooshit-plain-verify.XXXXXXXX)
trap '\''rm -rf -- "$work"'\'' EXIT
tar -xf - -C "$work" --no-same-owner --no-same-permissions
test -f "$work/verify-guest.sh" && test ! -L "$work/verify-guest.sh"
test -f "$work/verify-home-boundary.sh" && test ! -L "$work/verify-home-boundary.sh"
chmod 700 "$work/verify-guest.sh" "$work/verify-home-boundary.sh"
bash "$work/verify-guest.sh"'
if [[ -n ${1:-} ]]; then
  guest_command+=" $1"
fi
tar -C "$REPO/scripts" -cf - verify-guest.sh verify-home-boundary.sh |
  "$REPO/scripts/gssh" "$guest_command"
