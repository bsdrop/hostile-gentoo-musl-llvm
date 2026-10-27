#!/usr/bin/env bash
# Reflink an authenticated bundle into a new read-only Btrfs subvolume.
set -euo pipefail
umask 077

repo=$(cd "$(dirname "$0")/.." && pwd)
source_dir=''
destination=''
profile=''
trusted_key=$repo/config/backup/recovery-ed25519.pub.pem
trusted_sha256=4ebb3e37dc5ec1a0e506116825faf1cd0e938532cde940df21b528227c3d876c
resume_empty=0
usage() {
  echo 'Usage: seal-recovery-bundle-btrfs.sh --source DIR --destination NEW_SUBVOL --profile TRUSTED_FILES [--trusted-key PUB --trusted-key-sha256 SHA256] [--resume-empty]' >&2
  exit 2
}
while (($#)); do
  case $1 in
    --source) [[ $# -ge 2 ]] || usage; source_dir=$2; shift 2 ;;
    --destination) [[ $# -ge 2 ]] || usage; destination=$2; shift 2 ;;
    --profile) [[ $# -ge 2 ]] || usage; profile=$2; shift 2 ;;
    --trusted-key) [[ $# -ge 2 ]] || usage; trusted_key=$2; shift 2 ;;
    --trusted-key-sha256) [[ $# -ge 2 ]] || usage; trusted_sha256=$2; shift 2 ;;
    --resume-empty) resume_empty=1; shift ;;
    *) usage ;;
  esac
done
[[ -n $source_dir && -n $destination && -n $profile ]] || usage
[[ -d $source_dir && ! -L $source_dir && -f $profile && ! -L $profile ]] || {
  echo 'Missing source directory or trusted profile' >&2; exit 1
}
[[ $(stat -c '%a %u' "$source_dir") == "700 $(id -u)" &&
   $(findmnt -no FSTYPE --target "$source_dir") == btrfs ]] || {
  echo 'Source bundle must be owner-only on Btrfs' >&2; exit 1
}
source_abs=$(readlink -f -- "$source_dir")
destination_abs=$(readlink -m -- "$destination")
parent=$(dirname -- "$destination_abs")
[[ $destination_abs != "$source_abs" && $destination_abs != "$source_abs/"* &&
   -d $parent && ! -L $parent &&
   $(findmnt -no FSTYPE --target "$parent") == btrfs ]] || {
  echo 'Destination needs a separate existing Btrfs parent' >&2; exit 1
}
source_fsid=$(findmnt -no UUID --target "$source_abs")
destination_fsid=$(findmnt -no UUID --target "$parent")
[[ -n $source_fsid && $source_fsid == "$destination_fsid" ]] || {
  echo 'Reflink source and destination must be on the same Btrfs filesystem' >&2
  exit 1
}
verify() {
  python3 "$repo/scripts/verify-recovery-bundle.py" "$1" \
    --trusted-key "$trusted_key" --trusted-key-sha256 "$trusted_sha256" \
    --profile "$profile" --exact-directory --json >/dev/null
}

# Do all expensive authentication before creating or changing the destination.
verify "$source_dir"
if ((resume_empty)); then
  [[ -d $destination && ! -L $destination &&
     $(stat -c %u "$destination") == "$(id -u)" &&
     $(btrfs property get -ts "$destination" ro) == ro=false &&
     -z $(find "$destination" -mindepth 1 -print -quit) ]] || {
    echo 'Resume requires an owned, empty, writable Btrfs subvolume' >&2; exit 1
  }
else
  [[ ! -e $destination && ! -L $destination ]] || {
    echo 'Destination already exists; use --resume-empty only for an empty subvolume' >&2; exit 1
  }
  btrfs subvolume create "$destination"
fi
chmod 700 "$destination"
[[ $(btrfs property get -ts "$destination" ro) == ro=false ]] || {
  echo 'Destination is not a writable Btrfs subvolume' >&2; exit 1
}
created_files=()
sealed=0
cleanup_partial() {
  local status=$?
  trap - EXIT
  if ((status != 0 && sealed == 0)); then
    for name in "${created_files[@]}"; do
      rm -f -- "$destination/$name" || true
    done
    echo 'Incomplete writable destination retained; inspect before --resume-empty' >&2
  fi
  exit "$status"
}
trap cleanup_partial EXIT
while IFS= read -r name; do
  created_files+=("$name")
  cp --reflink=always --preserve=mode,timestamps \
    "$source_dir/$name" "$destination/$name"
done < "$profile"
for name in SHA256SUMS SHA256SUMS.ed25519; do
  created_files+=("$name")
  cp --reflink=always --preserve=mode,timestamps \
    "$source_dir/$name" "$destination/$name"
done
verify "$destination"
sync -f "$destination/SHA256SUMS"
btrfs property set -ts "$destination" ro true
sealed=1
[[ $(btrfs property get -ts "$destination" ro) == ro=true ]] || {
  echo 'Destination did not become a read-only Btrfs subvolume' >&2; exit 1
}
if touch "$destination/.seal-write-probe" 2>/dev/null; then
  unlink "$destination/.seal-write-probe"
  echo 'A write succeeded against the sealed bundle' >&2
  exit 1
fi
verify "$destination"
printf 'Sealed and authenticated Btrfs recovery bundle: %s\n' "$destination_abs"
