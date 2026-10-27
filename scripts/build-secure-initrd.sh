#!/usr/bin/env bash
# In the migration live ISO, build the copied Gentoo root's OpenRC dracut image
# and export only public UKI inputs to live tmpfs for host-side signing.
set -euo pipefail
umask 077
[[ $EUID -eq 0 ]] || { echo 'Run as root in the migration live ISO' >&2; exit 1; }
[[ $# -eq 0 || ( $# -eq 2 && $1 == --release && $2 =~ ^[A-Za-z0-9._+-]+-strict$ ) ]] || {
  echo "Usage: $0 [--release VERSIONED_STRICT_RELEASE]" >&2; exit 2
}
explicit_release=''
[[ $# -eq 0 ]] || explicit_release=$2
G="${TARGET_ROOT:-/mnt/secure-gentoo}"
root_source="$(findmnt -no SOURCE "$G")"
root_device="${root_source%%\[*}"
[[ "$(readlink -f "$root_device")" == "$(readlink -f /dev/mapper/cryptroot)" ]] || {
  echo "Encrypted root is not mounted at $G" >&2; exit 1
}
root_fs="$(findmnt -no FSTYPE "$G")"
[[ "$root_fs" == ext4 || "$root_fs" == btrfs ]] || { echo "Unsupported root filesystem: $root_fs" >&2; exit 1; }
if [[ "$root_fs" == btrfs ]]; then
  [[ "$(findmnt -no FSROOT "$G")" == /@ &&
     "$(findmnt -no SOURCE "$G/var/lib/gentooshit-swap")" == *'[/@swap]' &&
     -s "$G/var/lib/gentooshit-swap/swapfile" ]] || {
    echo 'Btrfs root or isolated swap subvolume is not mounted as reviewed' >&2; exit 1
  }
  if [[ -e "$G/etc/gentooshit-home-layout" ]]; then
    [[ $(findmnt -no FSROOT "$G/home") == /@home &&
       $(findmnt -no SOURCE "$G/home") == *'[/@home]' ]] || {
      echo 'The separate @home is not mounted as reviewed' >&2; exit 1
    }
  fi
fi
[[ "$(findmnt -no FSTYPE "$G/boot")" == vfat ]] || { echo 'ESP is not mounted at /boot' >&2; exit 1; }
grep -qx 'SELINUX=enforcing' "$G/etc/selinux/config" &&
grep -qx 'SELINUXTYPE=strict' "$G/etc/selinux/config" || {
  echo 'Refusing a secure UKI from a non-enforcing or non-strict root' >&2; exit 1
}
for dir in proc sys dev run; do mkdir -p "$G/$dir"; done
mountpoint -q "$G/proc" || mount -t proc proc "$G/proc"
if ! mountpoint -q "$G/sys"; then mount --rbind /sys "$G/sys"; mount --make-rslave "$G/sys"; fi
if ! mountpoint -q "$G/dev"; then mount --rbind /dev "$G/dev"; mount --make-rslave "$G/dev"; fi
if ! mountpoint -q "$G/run"; then mount --bind /run "$G/run"; mount --make-slave "$G/run"; fi
release=$explicit_release
[[ -n $release ]] || release="$(chroot "$G" /bin/bash -lc 'cd /usr/src/linux && make -s kernelrelease')"
[[ "$release" =~ ^[A-Za-z0-9._+-]+$ && -s "$G/root/secure-boot/vmlinuz-$release" &&
   -s "$G/root/secure-boot/config-$release" && -d "$G/lib/modules/$release" ]] || {
  echo "Missing installed kernel or modules for $release" >&2; exit 1
}
for option in 'CONFIG_DM_CRYPT=y' 'CONFIG_CMDLINE=""' \
              '# CONFIG_SECURITY_SELINUX_BOOTPARAM is not set' \
              '# CONFIG_SECURITY_SELINUX_DEVELOP is not set'; do
  grep -qx "$option" "$G/root/secure-boot/config-$release" || {
    echo "Source kernel config lacks secure option: $option" >&2; exit 1
  }
done
grep -Eq '^(CONFIG_MODULE_SIG_FORCE=y|# CONFIG_MODULES is not set)$' \
  "$G/root/secure-boot/config-$release" || {
  echo 'Kernel permits unsigned module extension' >&2; exit 1
}
[[ -x "$G/usr/src/linux/scripts/extract-ikconfig" ]] &&
  [[ $(sha256sum "$G/root/secure-boot/config-$release" | awk '{print $1}') == \
     $(chroot "$G" /usr/src/linux/scripts/extract-ikconfig "/root/secure-boot/vmlinuz-$release" | sha256sum | awk '{print $1}') ]] || {
  echo 'Installed kernel does not embed the supplied kernel config' >&2; exit 1
}
[[ -x "$G/usr/bin/dracut" || -x "$G/usr/sbin/dracut" ]] || { echo 'dracut is not installed in the copied root' >&2; exit 1; }
[[ -x "$G/usr/bin/cryptsetup" || -x "$G/usr/sbin/cryptsetup" ]] || { echo 'cryptsetup is not installed in the copied root' >&2; exit 1; }
if [[ "$root_fs" == btrfs ]]; then
  [[ -x "$G/usr/bin/btrfs" || -x "$G/usr/sbin/btrfs" ]] || {
    echo 'Btrfs root needs btrfs-progs in the copied root' >&2; exit 1
  }
  grep -qx 'CONFIG_BTRFS_FS=y' "$G/root/secure-boot/config-$release" || {
    echo 'Btrfs root needs a built-in Btrfs driver' >&2; exit 1
  }
fi
initrd=/root/secure-boot/initramfs.img
export_dir=/run/secure-migrate/export
dracut_args=(--force)
if [[ -n $explicit_release ]]; then
  initrd="/root/secure-boot/initramfs-$release.img"
  export_dir="/run/secure-migrate/export-$release"
  dracut_args=()
  [[ ! -e "$G$initrd" && ! -L "$G$initrd" ]] || {
    echo "Refusing to replace existing initramfs: $initrd" >&2; exit 1
  }
fi
dracut_add='crypt selinux'
[[ "$root_fs" == ext4 ]] || dracut_add+=' btrfs'
chroot "$G" dracut "${dracut_args[@]}" --no-hostonly --add "$dracut_add" --omit 'systemd resume' \
  "$initrd" "$release"
modules="$(chroot "$G" lsinitrd -m "$initrd")"
grep -Eq '(^|[[:space:]])crypt([[:space:]]|$)' <<<"$modules" || { echo 'Dracut crypt module missing' >&2; exit 1; }
grep -Eq '(^|[[:space:]])selinux([[:space:]]|$)' <<<"$modules" || { echo 'Dracut SELinux policy loader missing' >&2; exit 1; }
if [[ "$root_fs" == btrfs ]]; then
  grep -Eq '(^|[[:space:]])btrfs([[:space:]]|$)' <<<"$modules" || { echo 'Dracut Btrfs module missing' >&2; exit 1; }
fi
if grep -Eq '(^|[[:space:]])(systemd([[:alnum:]_-]*)?|resume)([[:space:]]|$)' <<<"$modules"; then
  echo 'Unexpected systemd or resume initramfs module' >&2; exit 1
fi
inventory="$(chroot "$G" lsinitrd "$initrd")"
for node in console null kmsg random urandom; do
  grep -Eq "^c.*[[:space:]]dev/$node$" <<<"$inventory" || {
    echo "Essential device node dev/$node missing from initramfs" >&2; exit 1
  }
done
grep '/cryptsetup$' <<<"$inventory" >/dev/null || {
  echo 'cryptsetup binary missing from initramfs' >&2; exit 1
}
if [[ "$root_fs" == btrfs ]]; then
  grep -Eq '/btrfs$' <<<"$inventory" || { echo 'Btrfs tool missing from initramfs' >&2; exit 1; }
fi
grep -Eq '/pre-pivot/[0-9]+-selinux-loadpolicy\.sh$' <<<"$inventory" || {
  echo 'SELinux pre-pivot policy-load hook missing from initramfs' >&2; exit 1
}
if grep -Eq '(secure-migrate/|home-migrate/|full-restore/|luks-key|luks-test-key|gentooshit-home-key|signing_key\.pem|authorized_keys|ssh_host_[^/[:space:]]*_key(\.pub)?|/(PK|KEK|db)\.key)' <<<"$inventory"; then
  echo 'A sensitive key or login file appeared in the initramfs inventory' >&2; exit 1
fi
policy="$(sed -n 's/^SELINUXTYPE=//p' "$G/etc/selinux/config" | head -n1)"
[[ "$policy" =~ ^[A-Za-z0-9_-]+$ ]] || { echo 'Invalid SELinux policy selection' >&2; exit 1; }
chroot "$G" setfiles -F -e /proc -e /sys -e /dev -e /run -e /mnt -e /var/tmp/portage \
  "/etc/selinux/$policy/contexts/files/file_contexts" /
if [[ "$root_fs" == btrfs ]]; then
  if [[ -e "$G/etc/gentooshit-home-layout" ]]; then
    chroot "$G" setfiles -F "/etc/selinux/$policy/contexts/files/file_contexts" /home
    chroot "$G" matchpathcon -V /home /home/desktop /home/desktop/.ssh
  fi
  # setfiles' root traversal does not descend into the separately mounted
  # @swap subvolume. Label that mount and its swapfile explicitly.
  chroot "$G" setfiles -F "/etc/selinux/$policy/contexts/files/file_contexts" \
    /var/lib/gentooshit-swap
  chroot "$G" matchpathcon -V /var/lib/gentooshit-swap \
    /var/lib/gentooshit-swap/swapfile
  install -d -m 700 "$G/mnt/btrfs-top"
  mount -t btrfs -o subvolid=5 /dev/mapper/cryptroot "$G/mnt/btrfs-top"
  if ! chroot "$G" setfiles -F "/etc/selinux/$policy/contexts/files/file_contexts" \
       /mnt/btrfs-top/@snapshots ||
     ! chroot "$G" matchpathcon -V /mnt/btrfs-top/@snapshots; then
    umount "$G/mnt/btrfs-top"
    echo 'Top-level snapshot holder lacks its reviewed SELinux label' >&2
    exit 1
  fi
  umount "$G/mnt/btrfs-top"
fi
[[ ! -e "$export_dir" ]] || { echo "Refusing to replace existing export: $export_dir" >&2; exit 1; }
install -d -m 700 "$export_dir"
install -m 600 "$G/root/secure-boot/vmlinuz-$release" "$export_dir/kernel"
install -m 600 "$G/root/secure-boot/config-$release" "$export_dir/kernel.config"
install -m 600 "$G$initrd" "$export_dir/initramfs.img"
install -m 600 "$G/root/secure-boot/boot.cmdline" "$export_dir/boot.cmdline"
install -m 600 "$G/etc/os-release" "$export_dir/os-release"
printf '%s\n' "$release" > "$export_dir/uname"
(cd "$export_dir" && sha256sum kernel kernel.config initramfs.img boot.cmdline os-release uname > SHA256SUMS)
printf 'Exported UKI inputs to %s for signing on the host (kernel %s).\n' "$export_dir" "$release"
