#!/usr/bin/env bash
# Trust one guest SSH Ed25519 host key only after its fingerprint is read from
# the VM's separate serial console. Never trust the key returned by SSH alone.
set -euo pipefail
umask 077
REPO="$(cd "$(dirname "$0")/.." && pwd)"
RUNTIME="${GENTOO_RUNTIME_DIR:-$REPO/qemu-run}"
SSH_PORT="${GENTOO_SSH_PORT:-2224}"
usage() { echo "Usage: $0 --fingerprint SHA256:<serial-console-fingerprint>" >&2; }
[[ $# -eq 2 && "$1" == --fingerprint ]] || { usage; exit 2; }
expected="$2"
[[ "$expected" =~ ^SHA256:[A-Za-z0-9+/]{43}$ ]] || {
  echo 'Expected a SHA-256 Ed25519 host-key fingerprint from the guest serial console' >&2; exit 2
}
[[ "$SSH_PORT" =~ ^[0-9]+$ ]] && ((10#$SSH_PORT >= 1 && 10#$SSH_PORT <= 65535)) || {
  echo 'GENTOO_SSH_PORT must be a valid TCP port' >&2; exit 2
}
for tool in ssh-keyscan ssh-keygen flock; do
  command -v "$tool" >/dev/null || { echo "Missing $tool" >&2; exit 1; }
done
mkdir -p "$RUNTIME"
[[ -O "$RUNTIME" ]] || { echo "Runtime is not owned by you: $RUNTIME" >&2; exit 1; }
chmod 700 "$RUNTIME"
exec 9>"$RUNTIME/hostkey.lock"
flock -x 9
scan="$(mktemp "$RUNTIME/.hostkey-scan.XXXXXX")"
lookup="$(mktemp "$RUNTIME/.hostkey-lookup.XXXXXX")"
updated="$(mktemp "$RUNTIME/.known-hosts.XXXXXX")"
trap 'rm -f -- "$scan" "$lookup" "$updated"' EXIT
ssh-keyscan -T 10 -p "$SSH_PORT" -t ed25519 127.0.0.1 > "$scan" 2>/dev/null || {
  echo 'Could not read the guest SSH host key' >&2; exit 1
}
sed -i '/^#/d' "$scan"
if ((10#$SSH_PORT == 22)); then host=127.0.0.1; else host="[127.0.0.1]:$SSH_PORT"; fi
[[ "$(awk -v host="$host" '$1 == host && $2 == "ssh-ed25519" {count++} END {print count+0}' "$scan")" == 1 &&
   "$(wc -l < "$scan")" -eq 1 ]] || { echo 'Unexpected SSH host-key scan result' >&2; exit 1; }
fingerprint="$(ssh-keygen -lf "$scan" -E sha256 | awk 'NR == 1 {print $2}')"
[[ "$fingerprint" == "$expected" ]] || {
  echo "Guest SSH fingerprint differs from serial-console value: $fingerprint" >&2; exit 1
}
known_hosts="$RUNTIME/guest_known_hosts"
[[ ! -L "$known_hosts" ]] || { echo 'Refusing a linked known-hosts file' >&2; exit 1; }
if [[ -e "$known_hosts" ]]; then
  [[ -f "$known_hosts" && -O "$known_hosts" ]] || {
    echo 'Known-hosts file is not a regular file owned by you' >&2; exit 1
  }
  chmod 600 "$known_hosts"
  if ssh-keygen -F "$host" -f "$known_hosts" > "$lookup"; then
    sed -i '/^#/d' "$lookup"
    [[ "$(wc -l < "$lookup")" -eq 1 ]] || {
      echo 'Multiple existing host keys require manual review' >&2; exit 1
    }
    existing="$(ssh-keygen -lf "$lookup" -E sha256 | awk 'NR == 1 {print $2}')"
    [[ "$existing" == "$expected" ]] || {
      echo 'Existing pinned host key differs; review it before removing that entry' >&2; exit 1
    }
    printf 'Guest SSH host key already pinned: %s\n' "$expected"
    exit 0
  fi
  cat "$known_hosts" > "$updated"
  if [[ -s "$updated" && -n "$(tail -c 1 "$updated")" ]]; then
    printf '\n' >> "$updated"
  fi
fi
cat "$scan" >> "$updated"
chmod 600 "$updated"
mv -- "$updated" "$known_hosts"
printf 'Pinned guest SSH Ed25519 host key for %s: %s\n' "$host" "$expected"
