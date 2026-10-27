#!/usr/bin/env bash
# Verify every exported guest input before asking the host to sign a UKI.
set -euo pipefail
umask 077
REPO="$(cd "$(dirname "$0")/.." && pwd)"
usage() { echo "Usage: $0 --export-dir DIR --output BOOTX64.EFI [--root-fs ext4|btrfs] [--root-subvol @|@NAME] [--rescue-pre-mount]" >&2; }
EXPORT=''; OUTPUT=''; ROOT_FS=ext4 ROOT_SUBVOL=@ RESCUE_PRE_MOUNT=0
while (($#)); do
  case "$1" in
    --export-dir) [[ $# -ge 2 ]] || { usage; exit 2; }; EXPORT="$2"; shift 2;;
    --output) [[ $# -ge 2 ]] || { usage; exit 2; }; OUTPUT="$2"; shift 2;;
    --root-fs) [[ $# -ge 2 ]] || { usage; exit 2; }; ROOT_FS="$2"; shift 2;;
    --root-subvol) [[ $# -ge 2 ]] || { usage; exit 2; }; ROOT_SUBVOL="$2"; shift 2;;
    --rescue-pre-mount) RESCUE_PRE_MOUNT=1; shift;;
    *) usage; exit 2;;
  esac
done
[[ -n "$EXPORT" && -n "$OUTPUT" ]] || { usage; exit 2; }
[[ "$ROOT_FS" == ext4 || "$ROOT_FS" == btrfs ]] || { usage; exit 2; }
if [[ "$ROOT_FS" == ext4 ]]; then
  [[ "$ROOT_SUBVOL" == @ ]] || { echo 'ext4 does not have a root subvolume' >&2; exit 2; }
else
  [[ ( "$ROOT_SUBVOL" == @ || "$ROOT_SUBVOL" =~ ^@[A-Za-z0-9][A-Za-z0-9._-]{0,63}$ ) &&
     "$ROOT_SUBVOL" != @home && "$ROOT_SUBVOL" != @swap &&
     "$ROOT_SUBVOL" != @snapshots ]] || {
    echo 'Btrfs root subvolume must be @ or a non-reserved direct top-level @NAME' >&2; exit 2
  }
fi
CMDLINE_TEMPLATE="$REPO/config/secure-boot.cmdline.template"
[[ "$ROOT_FS" == ext4 ]] || CMDLINE_TEMPLATE="$REPO/config/secure-boot-btrfs.cmdline.template"
[[ -s "$CMDLINE_TEMPLATE" ]] || { echo "Missing reviewed command-line template: $CMDLINE_TEMPLATE" >&2; exit 1; }
[[ -d "$EXPORT" && ! -L "$EXPORT" && -O "$EXPORT" &&
   "$(stat -c %a "$EXPORT")" == 700 &&
   -f "$EXPORT/SHA256SUMS" && ! -L "$EXPORT/SHA256SUMS" &&
   -O "$EXPORT/SHA256SUMS" && "$(stat -c %a "$EXPORT/SHA256SUMS")" == 600 ]] || {
  echo 'Export directory must be private (0700), owned by you, with a private SHA256SUMS (0600)' >&2; exit 1
}
EXPORT="$(readlink -f "$EXPORT")"
expected=(kernel kernel.config initramfs.img boot.cmdline os-release uname)
mapfile -t lines < "$EXPORT/SHA256SUMS"
[[ ${#lines[@]} -eq ${#expected[@]} ]] || { echo 'Export manifest must contain six inputs' >&2; exit 1; }
for name in "${expected[@]}"; do
  [[ -s "$EXPORT/$name" && -f "$EXPORT/$name" && ! -L "$EXPORT/$name" &&
     -O "$EXPORT/$name" && "$(stat -c %a "$EXPORT/$name")" == 600 ]] || {
    echo "Missing, linked, unowned or non-private export input: $name (require 0600)" >&2; exit 1
  }
  [[ "$(grep -Ec "^[0-9a-f]{64}  $name$" "$EXPORT/SHA256SUMS")" -eq 1 ]] || {
    echo "Manifest must contain exactly one digest for $name" >&2; exit 1
  }
done
for line in "${lines[@]}"; do
  [[ "$line" =~ ^[0-9a-f]{64}\ \ (kernel|kernel\.config|initramfs\.img|boot\.cmdline|os-release|uname)$ ]] || {
    echo 'Unexpected export manifest entry' >&2; exit 1
  }
done
(cd "$EXPORT" && sha256sum --check --strict --status SHA256SUMS) || {
  echo 'UKI export hash mismatch' >&2; exit 1
}
release="$(<"$EXPORT/uname")"
[[ "$release" =~ ^[A-Za-z0-9._+-]+-strict$ ]] || { echo 'Export is not a final strict kernel' >&2; exit 1; }
for option in 'CONFIG_EFI_STUB=y' 'CONFIG_BLK_DEV_INITRD=y' \
              'CONFIG_KERNEL_GZIP=y' \
              'CONFIG_VIRTIO_BLK=y' 'CONFIG_SECURITY_SELINUX=y' \
              'CONFIG_DM_CRYPT=y' 'CONFIG_CRYPTO_AES=y' 'CONFIG_CRYPTO_XTS=y' \
              'CONFIG_HW_RANDOM_VIRTIO=y' \
              'CONFIG_IKCONFIG_PROC=y' 'CONFIG_CMDLINE=""' \
              '# CONFIG_HIBERNATION is not set' \
              '# CONFIG_SECURITY_SELINUX_BOOTPARAM is not set' \
              '# CONFIG_SECURITY_SELINUX_DEVELOP is not set'; do
  grep -qx "$option" "$EXPORT/kernel.config" || { echo "Kernel config lacks $option" >&2; exit 1; }
done
if [[ "$ROOT_FS" == ext4 ]]; then
  grep -qx 'CONFIG_EXT4_FS=y' "$EXPORT/kernel.config" || { echo 'ext4 root needs a built-in ext4 driver' >&2; exit 1; }
else
  for option in 'CONFIG_BTRFS_FS=y' 'CONFIG_BTRFS_FS_POSIX_ACL=y'; do
    grep -qx "$option" "$EXPORT/kernel.config" || { echo "Btrfs root needs $option" >&2; exit 1; }
  done
fi
grep -Eq '^(CONFIG_MODULE_SIG_FORCE=y|# CONFIG_MODULES is not set)$' \
  "$EXPORT/kernel.config" || { echo 'Kernel permits unsigned module extension' >&2; exit 1; }
if grep -qx 'CONFIG_MODULES=y' "$EXPORT/kernel.config"; then
  grep -qx 'CONFIG_MODULE_SIG_ALL=y' "$EXPORT/kernel.config" || {
    echo 'Build does not sign all installed modules' >&2; exit 1
  }
else
  grep -qx 'CONFIG_SYSTEM_TRUSTED_KEYS=""' "$EXPORT/kernel.config" || {
    echo 'Module-free kernel still embeds an external trust anchor' >&2; exit 1
  }
fi
python3 "$REPO/scripts/verify-bzimage-config.py" \
  --kernel "$EXPORT/kernel" --config "$EXPORT/kernel.config" --uname "$EXPORT/uname"
cmdline="$(<"$EXPORT/boot.cmdline")"
uuid_pattern='[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'
[[ "$cmdline" =~ (^|[[:space:]])rd\.luks\.uuid=($uuid_pattern)([[:space:]]|$) ]] || {
  echo 'Kernel command line lacks a canonical LUKS UUID' >&2; exit 1
}
luks_uuid="${BASH_REMATCH[2]}"
[[ "$cmdline" =~ (^|[[:space:]])root=UUID=($uuid_pattern)([[:space:]]|$) ]] || {
  echo 'Kernel command line lacks a canonical root UUID' >&2; exit 1
}
root_uuid="${BASH_REMATCH[2]}"
cmp -s "$EXPORT/boot.cmdline" <(sed -e "s/__LUKS_UUID__/$luks_uuid/g" \
  -e "s/__ROOT_UUID__/$root_uuid/g" \
  -e "s/rootflags=subvol=@ ro/rootflags=subvol=$ROOT_SUBVOL ro/" "$CMDLINE_TEMPLATE") || {
  echo 'Kernel command line differs from the reviewed template' >&2; exit 1
}
selected_cmdline="$EXPORT/boot.cmdline"
rescue_args=()
if ((RESCUE_PRE_MOUNT)); then
  [[ -d $(dirname "$OUTPUT") && -O $(dirname "$OUTPUT") &&
     ! -e $OUTPUT && ! -L $OUTPUT ]] || {
    echo 'Rescue output parent must exist and be owned by you; output must be new' >&2; exit 1
  }
  selected_cmdline=$(mktemp "$(dirname "$OUTPUT")/.rescue-cmdline.XXXXXXXX")
  trap 'unlink "$selected_cmdline"' EXIT
  printf '%s rd.break=pre-mount\n' "$cmdline" > "$selected_cmdline"
  rescue_args=(--rescue-pre-mount)
fi
"$REPO/scripts/build-uki.sh" --kernel "$EXPORT/kernel" --initrd "$EXPORT/initramfs.img" \
  --cmdline "$selected_cmdline" --os-release "$EXPORT/os-release" \
  --uname "$release" --output "$OUTPUT" "${rescue_args[@]}"
