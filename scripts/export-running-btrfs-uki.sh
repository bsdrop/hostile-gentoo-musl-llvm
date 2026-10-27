#!/usr/bin/env bash
# Build a new-release initramfs in a booted, enforcing Btrfs root slot, then
# export only public UKI inputs to /run for signing on the trusted host.
set -euo pipefail
umask 077

usage() {
  echo "Usage: $0 --release VERSIONED_STRICT_RELEASE --root-subvol @NAME --module-allowlist PATH" >&2
  exit 2
}
release='' root_subvol='' allowlist=''
while (($#)); do
  case "$1" in
    --release) [[ $# -ge 2 ]] || usage; release=$2; shift 2 ;;
    --root-subvol) [[ $# -ge 2 ]] || usage; root_subvol=$2; shift 2 ;;
    --module-allowlist) [[ $# -ge 2 ]] || usage; allowlist=$2; shift 2 ;;
    *) usage ;;
  esac
done
[[ $EUID -eq 0 && $release =~ ^[A-Za-z0-9._+-]+-strict$ &&
   $root_subvol =~ ^@[A-Za-z0-9][A-Za-z0-9._-]{0,63}$ &&
   $root_subvol != @home && $root_subvol != @swap &&
   $root_subvol != @snapshots &&
   -f $allowlist && ! -L $allowlist && -s $allowlist ]] || usage
helper_dir=$(cd "$(dirname "$0")" && pwd)
[[ -f $helper_dir/verify-module-signatures.py ]] || {
  echo 'Copy verify-module-signatures.py beside this helper' >&2; exit 1
}
for tool in findmnt blkid cryptsetup getenforce efibootmgr dracut lsinitrd openssl modinfo; do
  command -v "$tool" >/dev/null || { echo "Missing $tool" >&2; exit 1; }
done

efi_flag() {
  local file
  file=$(find /sys/firmware/efi/efivars -maxdepth 1 -name "$1-*" -print -quit)
  [[ -n $file && $(od -An -tu1 -j4 -N1 "$file" | tr -d '[:space:]') == "$2" ]]
}
efi_flag SecureBoot 1 && efi_flag SetupMode 0 || {
  echo 'UEFI Secure Boot is not enforcing' >&2; exit 1
}
[[ $(getenforce) == Enforcing ]] &&
grep -qx 'SELINUX=enforcing' /etc/selinux/config &&
grep -qx 'SELINUXTYPE=strict' /etc/selinux/config || {
  echo 'Strict SELinux is not enforcing' >&2; exit 1
}
root_source=$(findmnt -no SOURCE /)
[[ $(readlink -f "${root_source%%\[*}") == $(readlink -f /dev/mapper/cryptroot) &&
   $(findmnt -no FSTYPE /) == btrfs &&
   $(findmnt -no FSROOT /) == "/$root_subvol" &&
   $(findmnt -no FSTYPE /boot) == vfat &&
   $(findmnt -no FSROOT /var/lib/gentooshit-swap) == /@swap &&
   $(findmnt -no FSTYPE /run) == tmpfs ]] &&
cryptsetup status cryptroot >/dev/null || {
  echo 'Expected encrypted Btrfs root slot, isolated swap and tmpfs /run' >&2; exit 1
}
fstab_opts=$(awk '$2 == "/" && $3 == "btrfs" {print $4}' /etc/fstab)
[[ ",$fstab_opts," == *",subvol=$root_subvol,"* &&
   " $(</proc/cmdline) " == *" rootflags=subvol=$root_subvol "* ]] || {
  echo 'fstab or signed boot command line selects a different root' >&2; exit 1
}
luks_device=$(cryptsetup status cryptroot | awk '$1 == "device:" {print $2}')
[[ -b $luks_device ]] || { echo 'LUKS backing device is unavailable' >&2; exit 1; }
luks_uuid=$(cryptsetup luksUUID "$luks_device")
root_uuid=$(blkid -s UUID -o value /dev/mapper/cryptroot)
cmdline=" $(</proc/cmdline) "
for token in "rd.luks.uuid=$luks_uuid" "rd.luks.name=$luks_uuid=cryptroot" \
             "root=UUID=$root_uuid" rootfstype=btrfs noresume; do
  [[ $cmdline == *" $token "* ]] || {
    echo "Signed boot command line does not match the unlocked root: $token" >&2; exit 1
  }
done

tree="/usr/src/linux-$release"
modules="/lib/modules/$release"
kernel="/root/secure-boot/vmlinuz-$release"
config="/root/secure-boot/config-$release"
initrd="/root/secure-boot/initramfs-$release.img"
export_dir="/run/gentooshit-uki-export-$release"
[[ -d $tree && -d $modules && -s $kernel && -s $config &&
   ! -e $tree/certs/signing_key.pem && ! -e $initrd && ! -L $initrd &&
   ! -e $export_dir && ! -L $export_dir ]] || {
  echo 'Incomplete release, private module key, or existing initramfs/export' >&2; exit 1
}
[[ $(make -s -C "$tree" kernelrelease) == "$release" &&
   -x $tree/scripts/extract-ikconfig &&
   -s $tree/Module.symvers &&
   -s $tree/certs/signing_key.x509 &&
   -s $modules/gentooshit-build.x509 ]] || {
  echo 'Versioned build tree or public module certificate is incomplete' >&2; exit 1
}
cmp -s "$config" "$tree/.config" &&
cmp -s "$config" <("$tree/scripts/extract-ikconfig" "$kernel") &&
cmp -s "$tree/certs/signing_key.x509" "$modules/gentooshit-build.x509" || {
  echo 'Installed image, config, build tree or module certificate differ' >&2; exit 1
}
for option in CONFIG_BTRFS_FS=y CONFIG_BTRFS_FS_POSIX_ACL=y \
              CONFIG_DM_CRYPT=y CONFIG_MODULE_SIG_FORCE=y CONFIG_MODULE_SIG_ALL=y \
              'CONFIG_CMDLINE=""' '# CONFIG_SECURITY_SELINUX_BOOTPARAM is not set' \
              '# CONFIG_SECURITY_SELINUX_DEVELOP is not set'; do
  grep -qx "$option" "$config" || { echo "Missing kernel option: $option" >&2; exit 1; }
done
python3 "$helper_dir/verify-module-signatures.py" "$release" \
  "$modules/gentooshit-build.x509" --allowlist "$allowlist"

temp_base=/var/tmp/gentooshit-dracut
[[ -d $temp_base && ! -L $temp_base && $(stat -c '%a' "$temp_base") == 700 &&
   $(stat -c '%u' "$temp_base") == 0 &&
   $(stat -c '%C' "$temp_base") == *:gentooshit_dracut_tmp_t ]] || {
  echo 'Private, labeled dracut build directory is missing' >&2; exit 1
}
work_dir=$(mktemp -d "$temp_base/$release.XXXXXXXX")
working_initrd="$work_dir/initramfs.img"
trap 'rm -rf -- "$work_dir"' EXIT
dracut --tmpdir "$work_dir" --no-hostonly --add 'crypt selinux btrfs' --omit 'systemd resume' \
  "$working_initrd" "$release"
dracut_modules=$(lsinitrd -m "$working_initrd")
for module in crypt selinux btrfs; do
  grep -Eq "(^|[[:space:]])$module([[:space:]]|$)" <<< "$dracut_modules" || {
    echo "Dracut $module module missing" >&2; exit 1
  }
done
if grep -Eq '(^|[[:space:]])(systemd([[:alnum:]_-]*)?|resume)([[:space:]]|$)' <<< "$dracut_modules"; then
  echo 'Unexpected systemd or resume initramfs module' >&2; exit 1
fi
inventory=$(lsinitrd "$working_initrd")
for node in console null kmsg random urandom; do
  grep -Eq "^c.*[[:space:]]dev/$node$" <<< "$inventory" || {
    echo "Initramfs lacks essential dev/$node" >&2; exit 1
  }
done
for program in cryptsetup btrfs; do
  grep -Eq "/$program$" <<< "$inventory" || {
    echo "Initramfs lacks $program" >&2; exit 1
  }
done
grep -Eq '/pre-pivot/[0-9]+-selinux-loadpolicy\.sh$' <<< "$inventory" || {
  echo 'Initramfs lacks the pre-pivot SELinux loader' >&2; exit 1
}
if grep -Eq '(secure-migrate/|luks-key|luks-test-key|signing_key\.pem|authorized_keys|ssh_host_[^/[:space:]]*_key(\.pub)?|/(PK|KEK|db)\.key)' <<< "$inventory"; then
  echo 'Initramfs inventory contains key or login material' >&2; exit 1
fi

install -m 600 "$working_initrd" "$initrd"
[[ $(sha256sum "$working_initrd" | cut -d' ' -f1) == \
   $(sha256sum "$initrd" | cut -d' ' -f1) ]] || {
  echo 'Verified initramfs changed during installation' >&2; exit 1
}
install -d -m 700 "$export_dir"
install -m 600 "$kernel" "$export_dir/kernel"
install -m 600 "$config" "$export_dir/kernel.config"
install -m 600 "$initrd" "$export_dir/initramfs.img"
install -m 600 /proc/cmdline "$export_dir/boot.cmdline"
install -m 600 /etc/os-release "$export_dir/os-release"
printf '%s\n' "$release" > "$export_dir/uname"
chmod 600 "$export_dir/uname"
(cd "$export_dir" && sha256sum kernel kernel.config initramfs.img boot.cmdline os-release uname > SHA256SUMS)
rm -rf -- "$work_dir"
trap - EXIT
printf 'Exported public UKI inputs to %s. Transfer them over pinned SSH and sign on the host.\n' "$export_dir"
