#!/bin/bash
# Authenticate the pinned trial manifest before reading the sector-padded send disk.
# This file and its trust inputs must be included in a signed rescue UKI initramfs.
set -euo pipefail

trust_dir=/etc/gentooshit-recovery
profile=$trust_dir/offdevice-20261026.files
manifest=$trust_dir/SHA256SUMS
signature=$trust_dir/SHA256SUMS.ed25519
key=$trust_dir/recovery-ed25519.pub.pem
key_sha256=4ebb3e37dc5ec1a0e506116825faf1cd0e938532cde940df21b528227c3d876c
stream_name=offline-a-pamd5b.send
stream_bytes=20240404268
disk_bytes=20240404480

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
[[ $# -eq 1 && $1 == /dev/* && -b $1 ]] ||
  fail 'usage: verify-recovery-stream-initrd.sh /dev/READ_ONLY_STREAM_DISK'
device=$1
[[ $(blockdev --getro "$device") == 1 ]] || fail 'stream disk is writable'
[[ $(blockdev --getsize64 "$device") == "$disk_bytes" ]] ||
  fail 'unexpected sector-padded stream disk size'
for input in "$profile" "$manifest" "$signature" "$key"; do
  [[ -f $input && ! -L $input ]] || fail "missing or linked initramfs trust input: $input"
done
[[ $(sha256sum "$key") == "$key_sha256  $key" ]] || fail 'public key pin mismatch'
[[ $(stat -c %s "$signature") == 64 ]] || fail 'signature is not 64 bytes'
[[ $(stat -c %s "$manifest") -le 1048576 ]] || fail 'manifest too large'
openssl pkeyutl -verify -rawin -pubin -inkey "$key" \
  -in "$manifest" -sigfile "$signature" >/dev/null || fail 'Ed25519 signature mismatch'

mapfile -t names < "$profile"
mapfile -t entries < "$manifest"
[[ ${#names[@]} -eq 18 && ${#entries[@]} -eq ${#names[@]} ]] ||
  fail 'profile or manifest line count mismatch'
stream_digest=''
for i in "${!names[@]}"; do
  name=${names[i]}
  line=${entries[i]}
  [[ $name =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || fail "unsafe profile entry $i"
  [[ $line =~ ^([0-9a-f]{64})\ \ ([A-Za-z0-9][A-Za-z0-9._-]*)$ ]] ||
    fail "malformed manifest entry $i"
  [[ ${BASH_REMATCH[2]} == "$name" ]] || fail "profile mismatch at entry $i"
  if [[ $name == "$stream_name" ]]; then
    stream_digest=${BASH_REMATCH[1]}
  fi
done
[[ $stream_digest =~ ^[0-9a-f]{64}$ ]] || fail 'stream absent from signed manifest'

# Only the first stream_bytes bytes belong to btrfs-send. The remaining bytes
# are unavoidable 512-byte disk padding and must not enter the digest.
actual=$(head -c "$stream_bytes" "$device" | sha256sum)
[[ ${actual%% *} == "$stream_digest" ]] || fail 'stream SHA-256 mismatch'
printf 'Authenticated %s bytes of %s using pinned Ed25519 manifest and SHA-256.\n' \
  "$stream_bytes" "$device"
