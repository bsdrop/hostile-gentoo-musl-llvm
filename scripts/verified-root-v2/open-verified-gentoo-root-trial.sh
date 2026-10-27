#!/bin/bash
# Disposable full-root trial. A signed initrd manifest authenticates the
# dm-verity root. The service variant has a separate pre-pivot state gate.
set -euo pipefail
umask 077
PATH=/usr/sbin:/usr/bin:/sbin:/bin
export PATH
[[ $# -eq 0 && $EUID -eq 0 ]] || { echo 'Run as root in the trial initrd without arguments' >&2; exit 2; }

fail() { echo "Verified Gentoo root: $*" >&2; exit 1; }
full_manifest=/etc/gentooshit-verified-root/full-v1.manifest
service_manifest=/etc/gentooshit-verified-root/service-v2.manifest
[[ -f $full_manifest && ! -e $service_manifest ||
   -f $service_manifest && ! -e $full_manifest ]] ||
  fail 'expected exactly one signed-initrd root manifest'
if [[ -f $service_manifest ]]; then
  manifest=$service_manifest
  expected_format=format=service-v2
  expected_subvolume=subvolume=@verity-service-v2
else
  manifest=$full_manifest
  expected_format=format=full-v1
  expected_subvolume=subvolume=@verity-full-candidate
fi
[[ -f $manifest && ! -L $manifest && $(stat -c '%u:%g:%a' "$manifest") == 0:0:600 ]] ||
  fail 'signed-initrd manifest is missing or unsafe'
mapfile -t fields < "$manifest"
[[ ${#fields[@]} -eq 12 && ${fields[0]} == "$expected_format" &&
   ${fields[3]} == "$expected_subvolume" &&
   ${fields[4]} == data_file=root.ext4 &&
   ${fields[5]} == data_bytes=34359738368 &&
   ${fields[6]} == hash_file=root.hash &&
   ${fields[9]} == data_blocks=8388608 ]] || fail 'manifest layout differs from this reviewed trial'
luks_uuid=${fields[1]#luks_uuid=}
fs_uuid=${fields[2]#filesystem_uuid=}
hash_bytes=${fields[7]#hash_bytes=}
hash_sha=${fields[8]#hash_sha256=}
salt=${fields[10]#salt=}
root_hash=${fields[11]#root_hash=}
uuid_regex='^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
hex_regex='^[0-9a-f]{64}$'
[[ ${fields[1]} == "luks_uuid=$luks_uuid" && $luks_uuid =~ $uuid_regex &&
   ${fields[2]} == "filesystem_uuid=$fs_uuid" && $fs_uuid =~ $uuid_regex &&
   ${fields[7]} == "hash_bytes=$hash_bytes" && $hash_bytes =~ ^[1-9][0-9]*$ &&
   ${#hash_bytes} -le 10 &&
   $hash_bytes -ge 4096 && $hash_bytes -le 1073741824 &&
   $((hash_bytes % 4096)) -eq 0 &&
   ${fields[8]} == "hash_sha256=$hash_sha" && $hash_sha =~ $hex_regex &&
   ${fields[10]} == "salt=$salt" && $salt =~ $hex_regex &&
   ${fields[11]} == "root_hash=$root_hash" && $root_hash =~ $hex_regex ]] ||
  fail 'malformed manifest identity, size or digest'

# Dracut unlocks the Btrfs store from these signed parameters. No second
# selector or break option may redirect it to a writable root.
read -r -a tokens < /proc/cmdline
for expected in "rd.luks.uuid=$luks_uuid" "rd.luks.name=$luks_uuid=cryptroot" \
                "root=UUID=$fs_uuid" rootfstype=ext4 rootflags=noload ro; do
  count=0
  for token in "${tokens[@]}"; do [[ $token != "$expected" ]] || count=$((count + 1)); done
  [[ $count -eq 1 ]] || fail "signed command line lacks exactly one $expected"
done
for token in "${tokens[@]}"; do
  case $token in
    rd.luks.uuid=*|rd.luks.name=*|root=*|rootfstype=*|rootflags=*)
      case " rd.luks.uuid=$luks_uuid rd.luks.name=$luks_uuid=cryptroot root=UUID=$fs_uuid rootfstype=ext4 rootflags=noload " in
        *" $token "*) ;;
        *) fail "unexpected signed storage token: $token";;
      esac;;
    rd.break*|rw|selinux=0|enforcing=0|init=*) fail "bypass token: $token";;
  esac
done

[[ -b /dev/mapper/cryptroot ]] || fail 'expected LUKS mapper is absent'
status=$(cryptsetup status cryptroot) || fail 'cryptroot is not active'
[[ $status =~ device:[[:space:]]+(/dev/[A-Za-z0-9._/-]+) ]] ||
  fail 'could not identify LUKS backing device'
luks_device=${BASH_REMATCH[1]}
[[ $(cryptsetup luksUUID "$luks_device") == "$luks_uuid" &&
   $(blkid -s UUID -o value /dev/mapper/cryptroot) == "$fs_uuid" &&
   $(blkid -s TYPE -o value /dev/mapper/cryptroot) == btrfs ]] ||
  fail 'unlocked filesystem differs from signed manifest'

store=/run/gentooshit-verity-store
verified=/run/gentooshit-verified-root
mapping=gentooshit-verified-root
[[ ! -e /dev/mapper/$mapping && ! -e $store && ! -e $verified ]] ||
  fail 'trial mapping or mountpoint already exists'
mkdir -m 700 "$store" "$verified"
store_mounted=0 verified_mounted=0 data_loop='' hash_loop='' mapping_open=0
cleanup() {
  if ((verified_mounted)); then umount "$verified" || true; fi
  if ((mapping_open)); then veritysetup close "$mapping" || true; fi
  [[ -z $hash_loop ]] || losetup -d "$hash_loop" || true
  [[ -z $data_loop ]] || losetup -d "$data_loop" || true
  if ((store_mounted)); then umount "$store" || true; fi
  rmdir "$verified" "$store" 2>/dev/null || true
}
trap cleanup EXIT
mount -t btrfs -o ro,noatime,nosuid,nodev,noexec,subvolid=5 \
  /dev/mapper/cryptroot "$store" || fail 'cannot mount encrypted image store'
store_mounted=1
slot=$store/${expected_subvolume#subvolume=}
data=$slot/root.ext4
tree=$slot/root.hash
[[ -d $slot && ! -L $slot && $(stat -c '%u:%g:%a' "$slot") == 0:0:700 &&
   $(btrfs property get "$slot" ro) == ro=true ]] ||
  fail 'candidate is not the private read-only Btrfs subvolume'
[[ -f $data && ! -L $data && $(stat -c '%u:%g:%a:%s' "$data") == 0:0:600:34359738368 &&
   -f $tree && ! -L $tree && $(stat -c '%u:%g:%a:%s' "$tree") == "0:0:600:$hash_bytes" ]] ||
  fail 'image or tree is missing, linked or has unexpected metadata'
tree_sha=$(sha256sum "$tree")
[[ ${tree_sha%% *} == "$hash_sha" ]] || fail 'hash tree differs from signed manifest'

data_loop=$(losetup --read-only --find --show "$data") || fail 'cannot attach data loop'
hash_loop=$(losetup --read-only --find --show "$tree") || fail 'cannot attach hash loop'
[[ $(blockdev --getro "$data_loop") == 1 &&
   $(blockdev --getro "$hash_loop") == 1 &&
   $(blockdev --getsize64 "$data_loop") == 34359738368 &&
   $(blockdev --getsize64 "$hash_loop") == "$hash_bytes" ]] ||
  fail 'loop devices are writable or have unexpected sizes'
veritysetup --no-superblock --format=1 --hash=sha256 \
  --data-block-size=4096 --hash-block-size=4096 --data-blocks=8388608 \
  --salt="$salt" open "$data_loop" "$mapping" "$hash_loop" "$root_hash" ||
  fail 'dm-verity mapping failed'
mapping_open=1
mount -t ext4 -o ro,nosuid,nodev,noexec,noload \
  "/dev/mapper/$mapping" "$verified" || fail 'verified Gentoo image did not mount'
verified_mounted=1
[[ -f $verified/etc/os-release && -f $verified/etc/selinux/config &&
   -f $verified/etc/selinux/strict/contexts/files/file_contexts &&
   -e $verified/sbin/init && -d $verified/usr ]] ||
  fail 'verified image lacks a Gentoo root or strict SELinux policy'
[[ $(<"$verified/etc/selinux/config") == *'SELINUX=enforcing'* &&
   $(<"$verified/etc/selinux/config") == *'SELINUXTYPE=strict'* ]] ||
  fail 'verified root does not require enforcing strict SELinux'
verity_status=$(veritysetup status "$mapping") || fail 'mapping status unavailable'
status_count=0 mode_count=0 hash_count=0
while IFS= read -r line; do
  if [[ $line =~ ^[[:space:]]*status: ]]; then
    ((++status_count))
    [[ $line =~ ^[[:space:]]*status:[[:space:]]+verified[[:space:]]*$ ]] ||
      fail 'mapping reported corruption'
  elif [[ $line =~ ^[[:space:]]*mode: ]]; then
    ((++mode_count))
    [[ $line =~ ^[[:space:]]*mode:[[:space:]]+readonly[[:space:]]*$ ]] ||
      fail 'mapping is not read-only'
  elif [[ $line =~ ^[[:space:]]*root[[:space:]]+hash: ]]; then
    ((++hash_count))
    [[ $line =~ ^[[:space:]]*root[[:space:]]+hash:[[:space:]]+$root_hash[[:space:]]*$ ]] ||
      fail 'mapping root hash differs from signed manifest'
  fi
done <<< "$verity_status"
[[ $status_count -eq 1 && $mode_count -eq 1 && $hash_count -eq 1 ]] ||
  fail 'mapping status lacks one exact status, mode or root hash'
umount "$verified"
verified_mounted=0
rmdir "$verified"
trap - EXIT
printf 'Authenticated full Gentoo image: %s; dm-verity mapping %s is ready.\n' \
  "$root_hash" "/dev/mapper/$mapping"
