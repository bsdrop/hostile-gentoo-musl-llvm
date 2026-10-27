#!/usr/bin/env bash
# Copy one exact signed bundle between different Btrfs filesystems, then seal it.
set -euo pipefail
umask 077

repo=$(cd "$(dirname "$0")/.." && pwd)
source_dir=''
destination=''
profile=''
usage() {
  echo 'Usage: copy-recovery-bundle-crossfs.sh --source SIGNED_DIR --destination NEW_SUBVOL --profile TRUSTED_FILES' >&2
  exit 2
}
while (($#)); do
  case $1 in
    --source) [[ $# -ge 2 ]] || usage; source_dir=$2; shift 2 ;;
    --destination) [[ $# -ge 2 ]] || usage; destination=$2; shift 2 ;;
    --profile) [[ $# -ge 2 ]] || usage; profile=$2; shift 2 ;;
    *) usage ;;
  esac
done
[[ -n $source_dir && -n $destination && -n $profile ]] || usage
[[ -d $source_dir && ! -L $source_dir && -f $profile && ! -L $profile ]] || {
  echo 'Missing or linked source directory or trusted profile' >&2; exit 1
}
source_abs=$(readlink -f -- "$source_dir")
destination_abs=$(readlink -m -- "$destination")
parent=$(dirname -- "$destination_abs")
[[ $source_abs != "$destination_abs" && $destination_abs != "$source_abs/"* &&
   -d $parent && ! -L $parent && ! -e $destination && ! -L $destination &&
   $(stat -c '%a %u' "$source_abs") == "700 $(id -u)" &&
   $(stat -c '%a %u' "$parent") == "700 $(id -u)" &&
   $(findmnt -no FSTYPE --target "$source_abs") == btrfs &&
   $(findmnt -no FSTYPE --target "$parent") == btrfs &&
   $(btrfs property get -ts "$source_abs" ro) == ro=true ]] || {
  echo 'Require a private read-only Btrfs source and a new path under a private Btrfs parent' >&2
  exit 1
}
source_fsid=$(findmnt -no UUID --target "$source_abs")
destination_fsid=$(findmnt -no UUID --target "$parent")
[[ -n $source_fsid && -n $destination_fsid && $source_fsid != "$destination_fsid" ]] || {
  echo 'Source and destination must have different Btrfs filesystem UUIDs' >&2
  exit 1
}
verify() {
  python3 "$repo/scripts/verify-recovery-bundle.py" "$1" \
    --profile "$profile" --exact-directory --json >/dev/null
}

# Authenticate before creating the destination. A failure leaves no new path.
verify "$source_abs"
mapfile -t names < "$profile"
btrfs subvolume create "$destination_abs"
chmod 700 "$destination_abs"
sealed=0
report_partial() {
  local result=$?
  if ((result != 0 && sealed == 0)); then
    echo "Incomplete writable copy retained for inspection: $destination_abs" >&2
  fi
}
trap report_partial EXIT
for name in "${names[@]}" SHA256SUMS SHA256SUMS.ed25519; do
  file="$source_abs/$name"
  [[ -f $file && ! -L $file &&
     $(stat -c '%a %u %h' "$file") == "600 $(id -u) 1" ]] || {
    echo "Source payload changed type, owner, mode or link count: $name" >&2
    exit 1
  }
  cp --reflink=never --preserve=mode,timestamps -- "$file" "$destination_abs/$name"
done
sync -f "$destination_abs"
verify "$destination_abs"
btrfs property set -ts "$destination_abs" ro true
sealed=1
[[ $(btrfs property get -ts "$destination_abs" ro) == ro=true ]] || {
  echo 'Destination did not seal read-only' >&2; exit 1
}
if touch "$destination_abs/.write-probe" 2>/dev/null; then
  unlink "$destination_abs/.write-probe"
  echo 'Ordinary write succeeded against sealed destination' >&2
  exit 1
fi
verify "$destination_abs"
printf 'Copied, sealed and authenticated %s (%s -> %s).\n' \
  "$destination_abs" "$source_fsid" "$destination_fsid"
