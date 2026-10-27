#!/bin/bash
# Open one current-generation root/home send stream through signed dm-verity.
# Install this script and all trust inputs in the same own-key signed rescue UKI.
set -euo pipefail
umask 077

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
[[ $EUID -eq 0 && $# -eq 3 && ( $1 == root || $1 == home ) &&
   $2 == /dev/* && $3 == /dev/* && -b $2 && -b $3 ]] ||
  fail 'usage: open-keyed-recovery-verity.sh root|home /dev/READ_ONLY_DATA /dev/READ_ONLY_HASH'
kind=$1 data=$2 hash=$3
[[ $(readlink -f -- "$data") != $(readlink -f -- "$hash") ]] ||
  fail 'data and hash devices are identical'

trust_dir=${GENTOOSHIT_RECOVERY_TRUST_DIR:-/etc/gentooshit-recovery-keyed}
metadata=$trust_dir/VERITY-METADATA.json
manifest=$trust_dir/SHA256SUMS
signature=$trust_dir/SHA256SUMS.ed25519
key=$trust_dir/recovery-ed25519.pub.pem
key_sha256=4ebb3e37dc5ec1a0e506116825faf1cd0e938532cde940df21b528227c3d876c
metadata_sha256=04ae8bd228be8114d6701d539400d43142b5c206fd65d2f6ab3e9b9971fe996e
manifest_sha256=231a4e728a1d8b1888ab3976cd3dec492574a49ad3abf39a6eba735cad241eef
for input in "$metadata" "$manifest" "$signature" "$key"; do
  [[ -f $input && ! -L $input && $(stat -c %u:%g "$input") == 0:0 ]] ||
    fail "missing, linked or unowned signed trust input: $input"
done
[[ $(stat -c %s "$metadata") -le 16384 &&
   $(stat -c %s "$manifest") -le 1048576 &&
   $(stat -c %s "$signature") == 64 &&
   $(stat -c %s "$key") -le 16384 ]] || fail 'trust input size mismatch'
[[ $(sha256sum "$key" | cut -d' ' -f1) == "$key_sha256" &&
   $(sha256sum "$metadata" | cut -d' ' -f1) == "$metadata_sha256" &&
   $(sha256sum "$manifest" | cut -d' ' -f1) == "$manifest_sha256" ]] ||
  fail 'signed trust input fingerprint mismatch'
grep -Fqx "$metadata_sha256  VERITY-METADATA.json" "$manifest" ||
  fail 'sidecar manifest does not bind the reviewed metadata'
openssl pkeyutl -verify -rawin -pubin -inkey "$key" -in "$manifest" \
  -sigfile "$signature" >/dev/null || fail 'sidecar Ed25519 signature mismatch'

# These constants are copied from the pinned metadata above, not parsed from
# an untrusted runtime file. This script belongs in the signed UKI.
case $kind in
  root)
    stream_bytes=20188620973 disk_bytes=20188622848 data_blocks=4928863
    hash_bytes=158973952
    salt=c9a7babd6cf0648f9af693a80a04e1a64913b000b1f45daa900b130999a39321
    root_hash=6f9829c4f16d749780f86325762dbc50aaba934ba7ab963f54693de9cae52294
    hash_sha256=661cb05697ea53ac938876fde6b5c795ae8c2cea6cc2750ee5f2ae376e51cb53
    stream_sha256=78034df5eb4edf80610eaa6d1db3953518a5aee6e6756b4484f02e986571c143
    ;;
  home)
    stream_bytes=10149 disk_bytes=12288 data_blocks=3 hash_bytes=4096
    salt=bbc53b94124412f673766f82ea55662530b1e28d9b7239bc7a12438041febf4c
    root_hash=f7431cc542aafb68d9285fa4e5393ceab2909a8dfcd7c965f42b709beddd9575
    hash_sha256=9e5df0e68474d69f414e2ac12ea8ff61d92ad204d33eb30b5027737fef9dccb5
    stream_sha256=9c5a4b92114eda2c49ba24f6d829d041f0c0db47e33f7052c1f19b5cd5688db2
    ;;
esac
[[ $(blockdev --getro "$data") == 1 && $(blockdev --getro "$hash") == 1 ]] ||
  fail 'data and hash block devices must be read-only'
[[ $(blockdev --getsize64 "$data") == "$disk_bytes" &&
   $(blockdev --getsize64 "$hash") == "$hash_bytes" ]] ||
  fail 'data or hash block-device size mismatch'
[[ $(sha256sum "$hash" | cut -d' ' -f1) == "$hash_sha256" ]] ||
  fail 'hash tree differs from signed sidecar'
mapping=gentooshit-keyed-$kind
[[ ! -e /dev/mapper/$mapping ]] || fail 'dm-verity mapping already exists'
verity_args=(--no-superblock --format=1 --hash=sha256
             --data-block-size=4096 --hash-block-size=4096
             --data-blocks="$data_blocks" --salt="$salt")
veritysetup "${verity_args[@]}" verify "$data" "$hash" "$root_hash" ||
  fail 'data failed pre-open dm-verity verification'

opened=0
cleanup_failure() {
  local result=$?
  trap - EXIT
  if ((result != 0 && opened)); then
    veritysetup close "$mapping" || true
  fi
  exit "$result"
}
trap cleanup_failure EXIT
veritysetup "${verity_args[@]}" open "$data" "$mapping" "$hash" "$root_hash" ||
  fail 'could not open dm-verity mapping'
opened=1
mapped=/dev/mapper/$mapping
[[ -b $mapped && $(blockdev --getro "$mapped") == 1 &&
   $(blockdev --getsize64 "$mapped") == "$disk_bytes" ]] ||
  fail 'mapping size or read-only state mismatch'
if ! actual=$(head -c "$stream_bytes" "$mapped" | sha256sum); then
  fail 'stream read through dm-verity failed'
fi
[[ ${actual%% *} == "$stream_sha256" ]] ||
  fail 'mapped stream differs from signed source digest'
status=$(veritysetup status "$mapping") || fail 'could not inspect dm-verity status'
[[ $status == *'status:      verified'* ]] ||
  fail 'dm-verity reported corruption after full stream read'
printf 'Authenticated %s stream on %s; %s bytes, dm-verity verified and read-only.\n' \
  "$kind" "$mapped" "$stream_bytes"
