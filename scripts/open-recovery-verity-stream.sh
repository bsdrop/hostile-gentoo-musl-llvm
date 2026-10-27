#!/bin/bash
# Open a read-time authenticated Btrfs send disk in a signed rescue initramfs.
# The metadata, detached signature, key, and this script belong inside the UKI.
set -euo pipefail
umask 077

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
[[ $# -eq 2 && $1 == /dev/* && $2 == /dev/* && -b $1 && -b $2 ]] ||
  fail 'usage: open-recovery-verity-stream.sh /dev/READ_ONLY_DATA /dev/READ_ONLY_HASH'
data=$1 hash=$2
[[ $(readlink -f "$data") != $(readlink -f "$hash") ]] || fail 'data and hash disks are identical'

trust_dir=${GENTOOSHIT_RECOVERY_TRUST_DIR:-/etc/gentooshit-recovery}
metadata=$trust_dir/recovery-stream-verity-20261026.meta
signature=$metadata.ed25519
key=$trust_dir/recovery-ed25519.pub.pem
key_sha256=4ebb3e37dc5ec1a0e506116825faf1cd0e938532cde940df21b528227c3d876c
metadata_sha256=5b9187e17c205fee06b6e249a6400d9f4ac08bb24f98a142e89b641b0b953816
for input in "$metadata" "$signature" "$key"; do
  [[ -f $input && ! -L $input ]] || fail "missing or linked trust input: $input"
done
[[ $(stat -c %s "$metadata") -le 4096 && $(stat -c %s "$signature") == 64 &&
   $(stat -c %s "$key") -le 16384 ]] || fail 'trust input size mismatch'
[[ $(sha256sum "$key" | cut -d' ' -f1) == "$key_sha256" ]] || fail 'public key pin mismatch'
[[ $(sha256sum "$metadata" | cut -d' ' -f1) == "$metadata_sha256" ]] ||
  fail 'verity metadata pin mismatch'
openssl pkeyutl -verify -rawin -pubin -inkey "$key" -in "$metadata" \
  -sigfile "$signature" >/dev/null || fail 'verity metadata signature mismatch'

mapfile -t lines < "$metadata"
[[ ${#lines[@]} == 13 && ${lines[0]} == version=1 &&
   ${lines[1]} == format=1 && ${lines[2]} == algorithm=sha256 &&
   ${lines[3]} == data_block_size=4096 &&
   ${lines[4]} == hash_block_size=4096 &&
   ${lines[5]} == data_blocks=4941505 &&
   ${lines[6]} == disk_bytes=20240404480 &&
   ${lines[7]} == stream_bytes=20240404268 &&
   ${lines[8]} == hash_bytes=159383552 &&
   ${lines[9]} =~ ^salt=([0-9a-f]{64})$ ]] || fail 'verity metadata format mismatch'
salt=${BASH_REMATCH[1]}
[[ ${lines[10]} =~ ^root_hash=([0-9a-f]{64})$ ]] || fail 'invalid root hash'
root_hash=${BASH_REMATCH[1]}
[[ ${lines[11]} =~ ^hash_sha256=([0-9a-f]{64})$ &&
   ${lines[12]} == stream_sha256=e40f61fb4825ecb23980fbe8fa1b6e44bea2cefeecfd1e4e1a33fd7e8cf0376f ]] ||
  fail 'verity provenance mismatch'
hash_sha256=${BASH_REMATCH[1]}

[[ $(blockdev --getro "$data") == 1 && $(blockdev --getro "$hash") == 1 ]] ||
  fail 'data and hash disks must be read-only'
[[ $(blockdev --getsize64 "$data") == 20240404480 &&
   $(blockdev --getsize64 "$hash") == 159383552 ]] || fail 'disk size mismatch'
[[ $(sha256sum "$hash" | cut -d' ' -f1) == "$hash_sha256" ]] ||
  fail 'hash disk digest mismatch'
[[ ! -e /dev/mapper/gentooshit-stream ]] || fail 'mapping already exists'

veritysetup --no-superblock --format=1 --hash=sha256 \
  --data-block-size=4096 --hash-block-size=4096 --data-blocks=4941505 \
  --salt="$salt" open "$data" gentooshit-stream "$hash" "$root_hash" ||
  fail 'could not open dm-verity mapping'
[[ $(blockdev --getro /dev/mapper/gentooshit-stream) == 1 &&
   $(blockdev --getsize64 /dev/mapper/gentooshit-stream) == 20240404480 ]] || {
  veritysetup close gentooshit-stream || true
  fail 'mapping size or read-only state mismatch'
}
# Authenticate every send-stream byte before exposing it to btrfs receive.
# dm-verity also checks later reads, closing the host-writer race after this
# full pass. The verifier and its trust inputs must be in the same signed UKI.
verifier=/usr/bin/verify-recovery-stream-initrd.sh
[[ -x $verifier && ! -L $verifier ]] || {
  veritysetup close gentooshit-stream || true
  fail 'signed stream verifier is absent'
}
if ! "$verifier" /dev/mapper/gentooshit-stream; then
  veritysetup close gentooshit-stream || fail 'stream failed authentication and mapping could not be closed'
  fail 'stream failed full authentication through dm-verity'
fi
status=$(veritysetup status gentooshit-stream) || fail 'could not inspect dm-verity status'
[[ $status == *'status:      verified'* ]] || {
  veritysetup close gentooshit-stream || true
  fail 'dm-verity reported corruption after authentication'
}
printf 'Authenticated and opened /dev/mapper/gentooshit-stream with pinned, signed dm-verity root hash.\n'
