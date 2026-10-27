#!/usr/bin/env bash
# In the migration live ISO, copy the host-signed UKI from tmpfs to the ESP.
set -euo pipefail
umask 077
[[ $EUID -eq 0 ]] || { echo 'Run as root in the migration live ISO' >&2; exit 1; }
G="${TARGET_ROOT:-/mnt/secure-gentoo}"
UKI="${GENTOO_SIGNED_UKI:-/run/secure-migrate/BOOTX64.EFI}"
root_source="$(findmnt -no SOURCE "$G")"
[[ "$(readlink -f "${root_source%%\[*}")" == "$(readlink -f /dev/mapper/cryptroot)" ]] || { echo 'Encrypted root is not mounted' >&2; exit 1; }
[[ "$(findmnt -no FSTYPE "$G/boot")" == vfat ]] || { echo 'ESP is not mounted' >&2; exit 1; }
[[ -s "$UKI" && "$(findmnt -T "$UKI" -no FSTYPE)" == tmpfs ]] || {
  echo 'Signed UKI must be a nonempty file on live tmpfs' >&2; exit 1
}
[[ ! -e "$G/boot/EFI/BOOT/BOOTX64.EFI" ]] || { echo 'Refusing to overwrite existing EFI loader' >&2; exit 1; }
install -d -m 700 "$G/boot/EFI/BOOT"
install -m 600 "$UKI" "$G/boot/EFI/BOOT/BOOTX64.EFI"
sync
[[ "$(find "$G/boot" -type f | wc -l)" -eq 1 ]] || { echo 'ESP contains unexpected files' >&2; exit 1; }
sha256sum "$G/boot/EFI/BOOT/BOOTX64.EFI"
echo 'Signed UKI installed. Power off the live VM cleanly before Secure Boot.'
