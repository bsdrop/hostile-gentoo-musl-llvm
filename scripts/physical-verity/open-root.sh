#!/bin/bash
# Signed physical-file-v1 initrd. Probe only: the pre-pivot hook blocks init.
set -euo pipefail
umask 077
PATH=/usr/sbin:/usr/bin:/sbin:/bin
export PATH
[[ $# -eq 0 && $EUID -eq 0 ]] || exit 2
fail() { echo "Physical verified root: $*" >&2; exit 1; }

manifest=/etc/gentooshit-physical-verity/physical-file-v1.manifest
[[ -f $manifest && ! -L $manifest &&
   $(stat -c '%u:%g:%a' "$manifest") == 0:0:600 ]] ||
  fail 'signed manifest is missing or unsafe'
mapfile -t fields < "$manifest"
[[ ${#fields[@]} -eq 15 &&
   ${fields[0]} == format=physical-file-v1 &&
   ${fields[7]} == data_file=root.ext4 &&
   ${fields[9]} == hash_file=root.hash ]] || fail 'manifest layout differs'
names=(format release slot luks_uuid store_uuid root_uuid subvolume data_file
       data_bytes hash_file hash_bytes hash_sha256 data_blocks salt root_hash)
for i in "${!names[@]}"; do
  [[ ${fields[$i]} == "${names[$i]}="* ]] || fail 'manifest field order differs'
done
release=${fields[1]#release=}
slot=${fields[2]#slot=}
luks_uuid=${fields[3]#luks_uuid=}
store_uuid=${fields[4]#store_uuid=}
root_uuid=${fields[5]#root_uuid=}
subvolume=${fields[6]#subvolume=}
data_bytes=${fields[8]#data_bytes=}
hash_bytes=${fields[10]#hash_bytes=}
hash_sha=${fields[11]#hash_sha256=}
data_blocks=${fields[12]#data_blocks=}
salt=${fields[13]#salt=}
root_hash=${fields[14]#root_hash=}
uuid_re='^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
hex_re='^[0-9a-f]{64}$'
[[ $release =~ ^[A-Za-z0-9._+-]+-strict$ && $release == "$(uname -r)" &&
   ( $slot == A || $slot == B ) &&
   $luks_uuid =~ $uuid_re && $store_uuid =~ $uuid_re && $root_uuid =~ $uuid_re &&
   $luks_uuid != "$store_uuid" && $luks_uuid != "$root_uuid" &&
   $store_uuid != "$root_uuid" &&
   $subvolume =~ ^@[A-Za-z0-9][A-Za-z0-9._-]{0,63}$ &&
   $subvolume != @home && $subvolume != @swap && $subvolume != @snapshots &&
   $data_bytes =~ ^[1-9][0-9]{0,15}$ &&
   $hash_bytes =~ ^[1-9][0-9]{0,15}$ &&
   $data_blocks =~ ^[1-9][0-9]{0,15}$ &&
   $hash_sha =~ $hex_re && $salt =~ $hex_re && $root_hash =~ $hex_re ]] ||
  fail 'manifest identity or geometry is malformed'
[[ $data_bytes -ge 4194304 && $data_bytes -le 17592186044416 &&
   $((data_bytes % 4096)) -eq 0 &&
   $hash_bytes -ge 4096 && $hash_bytes -le 1099511627776 &&
   $((hash_bytes % 4096)) -eq 0 &&
   $data_blocks -eq $((data_bytes / 4096)) ]] ||
  fail 'manifest image geometry is inconsistent'

# The signed command line makes the encrypted Btrfs store unmountable as a
# fallback ext4 root. Reject any duplicated or competing storage selector.
read -r -a tokens < /proc/cmdline
for expected in "rd.luks.uuid=$luks_uuid" "rd.luks.name=$luks_uuid=cryptroot" \
                "root=UUID=$store_uuid" rootfstype=ext4 rootflags=noload ro; do
  count=0
  for token in "${tokens[@]}"; do [[ $token != "$expected" ]] || count=$((count + 1)); done
  [[ $count -eq 1 ]] || fail "signed command line lacks one $expected"
done
for token in "${tokens[@]}"; do
  case $token in
    rd.luks.uuid=*|rd.luks.name=*|root=*|rootfstype=*|rootflags=*)
      case " rd.luks.uuid=$luks_uuid rd.luks.name=$luks_uuid=cryptroot root=UUID=$store_uuid rootfstype=ext4 rootflags=noload " in
        *" $token "*) ;;
        *) fail "competing storage token: $token";;
      esac;;
    rd.break*|rw|selinux=0|enforcing=0|init=*) fail "bypass token: $token";;
  esac
done

[[ -b /dev/mapper/cryptroot ]] || fail 'LUKS mapper is absent'
status=$(cryptsetup status cryptroot) || fail 'LUKS mapper status is unavailable'
[[ $status =~ device:[[:space:]]+(/dev/[A-Za-z0-9._/-]+) ]] ||
  fail 'LUKS backing device is not identifiable'
luks_device=${BASH_REMATCH[1]}
[[ $(cryptsetup luksUUID "$luks_device") == "$luks_uuid" &&
   $(blkid -s UUID -o value /dev/mapper/cryptroot) == "$store_uuid" &&
   $(blkid -s TYPE -o value /dev/mapper/cryptroot) == btrfs ]] ||
  fail 'unlocked Btrfs store differs from signed identities'

store=/run/gentooshit-physical-verity-store
mapping=gentooshit-physical-verified-root
[[ ! -e $store && ! -e /dev/mapper/$mapping ]] || fail 'candidate mount or mapping already exists'
mkdir -m 700 "$store"
mounted=0 mapping_open=0 data_loop='' hash_loop=''
cleanup() {
  if ((mapping_open)); then veritysetup close "$mapping" || true; fi
  [[ -z $hash_loop ]] || losetup -d "$hash_loop" || true
  [[ -z $data_loop ]] || losetup -d "$data_loop" || true
  if ((mounted)); then umount "$store" || true; fi
  rmdir "$store" 2>/dev/null || true
}
trap cleanup EXIT
mount -t btrfs -o ro,noatime,nosuid,nodev,noexec,subvolid=5 \
  /dev/mapper/cryptroot "$store" || fail 'cannot mount encrypted Btrfs store'
mounted=1
candidate=$store/$subvolume
data=$candidate/root.ext4
tree=$candidate/root.hash
[[ -d $candidate && ! -L $candidate &&
   $(stat -c '%u:%g:%a' "$candidate") == 0:0:700 &&
   $(btrfs property get -ts "$candidate" ro) == ro=true ]] ||
  fail 'slot is not a private read-only Btrfs subvolume'
[[ -f $data && ! -L $data &&
   $(stat -c '%u:%g:%a:%s' "$data") == "0:0:600:$data_bytes" &&
   -f $tree && ! -L $tree &&
   $(stat -c '%u:%g:%a:%s' "$tree") == "0:0:600:$hash_bytes" ]] ||
  fail 'image or tree metadata differs from signed manifest'
tree_digest=$(sha256sum "$tree")
[[ ${tree_digest%% *} == "$hash_sha" ]] || fail 'hash tree differs from signed manifest'
data_loop=$(losetup --read-only --find --show "$data") || fail 'data loop attachment failed'
hash_loop=$(losetup --read-only --find --show "$tree") || fail 'hash loop attachment failed'
[[ $(blockdev --getro "$data_loop") == 1 &&
   $(blockdev --getro "$hash_loop") == 1 &&
   $(blockdev --getsize64 "$data_loop") == "$data_bytes" &&
   $(blockdev --getsize64 "$hash_loop") == "$hash_bytes" ]] ||
  fail 'loop devices are writable or have unexpected sizes'
veritysetup --no-superblock --format=1 --hash=sha256 \
  --data-block-size=4096 --hash-block-size=4096 --data-blocks="$data_blocks" \
  --salt="$salt" open "$data_loop" "$mapping" "$hash_loop" "$root_hash" ||
  fail 'dm-verity mapping failed'
mapping_open=1
[[ $(blkid -s TYPE -o value /dev/mapper/$mapping) == ext4 &&
   $(blkid -s UUID -o value /dev/mapper/$mapping) == "$root_uuid" ]] ||
  fail 'verified root filesystem identity differs from signed manifest'
verity_status=$(veritysetup status "$mapping") || fail 'dm-verity status is unavailable'
for expected in 'status: verified' 'mode: readonly' "root hash: $root_hash"; do
  grep -Eq "^[[:space:]]*${expected// /[[:space:]]+}[[:space:]]*$" <<< "$verity_status" ||
    fail "dm-verity mapping lacks $expected"
done
trap - EXIT
printf 'Physical verified root slot %s: %s; mapping ready.\n' "$slot" "$root_hash"
