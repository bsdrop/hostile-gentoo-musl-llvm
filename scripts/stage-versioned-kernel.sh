#!/usr/bin/env bash
# In the migration live ISO, add a distinct kernel build to an encrypted clone.
# The source disk must be read-only; this script does not touch the ESP UKIs.
set -euo pipefail
umask 077
[[ ( $# -eq 2 || ( $# -eq 4 && $3 == --module-allowlist ) ) &&
   $1 =~ ^[A-Za-z0-9._+-]+-strict$ &&
   $2 =~ ^[A-Za-z0-9._+-]+-strict$ && $1 != "$2" ]] || {
  echo "Usage: $0 KNOWN_STRICT_RELEASE NEW_STRICT_RELEASE [--module-allowlist PATH]" >&2; exit 2
}
known_release=$1 release=$2
module_allowlist=''
if [[ $# -eq 4 ]]; then
  module_allowlist=$4
  [[ -f $module_allowlist && ! -L $module_allowlist && -s $module_allowlist ]] || {
    echo 'Module path allowlist must be a nonempty regular file' >&2; exit 1
  }
fi
[[ $EUID -eq 0 ]] && grep -qi QEMU /sys/class/dmi/id/sys_vendor || {
  echo 'Run as root in the QEMU migration live ISO' >&2; exit 1
}
source_root=/mnt/plain source_esp=/mnt/plain-esp target=/mnt/secure-gentoo
target_source="$(findmnt -no SOURCE "$target")"
[[ $(findmnt -no SOURCE "$source_root") == /dev/vda3 &&
   $(findmnt -no FSTYPE "$source_root") == ext4 &&
   $(findmnt -no OPTIONS "$source_root") == ro,* &&
   $(findmnt -no SOURCE "$source_esp") == /dev/vda1 &&
   $(findmnt -no OPTIONS "$source_esp") == ro,* &&
   ${target_source%%\[*} == /dev/mapper/cryptroot &&
   $(findmnt -no SOURCE "$target/boot") == /dev/vdb1 ]] || {
  echo 'Expected read-only source and unlocked encrypted clone mounts' >&2; exit 1
}
[[ $(lsblk -dnro RO /dev/vda) == 1 && $(lsblk -dnro RO /dev/vdb) == 0 ]] || {
  echo 'Source/destination disk protection changed' >&2; exit 1
}
if [[ -d $source_root/usr/src/linux-$release ]]; then
  source_tree=$(readlink -f "$source_root/usr/src/linux-$release")
else
  source_tree=$(readlink -f "$source_root/usr/src/linux")
fi
case $source_tree in "$source_root"/*) ;; *) echo 'Source kernel tree escapes the source root' >&2; exit 1;; esac
new_tree="$target/usr/src/linux-$release"
source_modules="$source_root/lib/modules/$release"
new_modules="$target/lib/modules/$release"
source_kernel="$source_esp/vmlinuz-$release"
source_config="$source_esp/config-$release"
new_kernel="$target/root/secure-boot/vmlinuz-$release"
new_config="$target/root/secure-boot/config-$release"
digest() { sha256sum "$1" | awk '{print $1}'; }
for path in "$new_tree" "$new_modules" "$new_kernel" "$new_config" \
            "$target/root/secure-boot/initramfs-$release.img"; do
  [[ ! -e $path && ! -L $path ]] || { echo "Refusing existing versioned target: $path" >&2; exit 1; }
done
[[ -s $source_kernel && -s $source_config && -d $source_modules &&
   -s $source_tree/.config &&
   -x $source_tree/scripts/extract-ikconfig ]] || {
  echo 'Source kernel build is incomplete' >&2; exit 1
}
if grep -qx '# CONFIG_MODULES is not set' "$source_config"; then
  # A clean static build need not produce Module.symvers. An older build in
  # the same tree may leave one behind, but it carries no module ABI promise.
  :
else
  [[ -s $source_tree/Module.symvers ]] || {
    echo 'Module-capable source lacks Module.symvers' >&2; exit 1
  }
fi
[[ -s $source_modules/modules.builtin &&
   -s $source_modules/modules.builtin.modinfo ]] || {
  echo 'Source built-in module metadata is incomplete' >&2; exit 1
}
[[ ! -e $source_tree/certs/signing_key.pem ]] || {
  echo 'Source kernel build still contains its private signing key' >&2; exit 1
}
[[ $(digest "$source_tree/.config") == "$(digest "$source_config")" ]] || {
  echo 'Source config differs from installed config' >&2; exit 1
}
[[ $(digest "$source_config") == \
   $("$source_tree/scripts/extract-ikconfig" "$source_kernel" | sha256sum | awk '{print $1}') ]] || {
  echo 'Source kernel embedded config differs from installed config' >&2; exit 1
}
grep -Eq '^(CONFIG_MODULE_SIG_FORCE=y|# CONFIG_MODULES is not set)$' "$source_config" || {
  echo 'Unsigned module extension is allowed' >&2; exit 1
}
modular=0
if grep -qx 'CONFIG_MODULES=y' "$source_config" &&
   grep -Eq '^CONFIG_[A-Za-z0-9_]+=m$' "$source_config"; then
  modular=1
  [[ -n $module_allowlist ]] || {
    echo 'Module-capable release needs --module-allowlist' >&2; exit 1
  }
  for option in CONFIG_MODULE_SIG_ALL=y CONFIG_MODULE_SIG_SHA256=y; do
    grep -qx "$option" "$source_config" || {
      echo "Missing signed-module requirement: $option" >&2; exit 1
    }
  done
  source_cert="$source_modules/gentooshit-build.x509"
  [[ -s $source_cert && -s $source_tree/certs/signing_key.x509 &&
     $(digest "$source_cert") == "$(digest "$source_tree/certs/signing_key.x509")" ]] || {
    echo 'Installed module certificate differs from the build certificate' >&2; exit 1
  }
  command -v python3 >/dev/null && command -v modinfo >/dev/null &&
  command -v openssl >/dev/null &&
  [[ -f $(dirname "$0")/verify-module-signatures.py ]] || {
    echo 'python3, modinfo, openssl and verify-module-signatures.py are required' >&2; exit 1
  }
  python3 "$(dirname "$0")/verify-module-signatures.py" "$release" "$source_cert" \
    --root "$source_root" --allowlist "$module_allowlist"
else
  [[ -z $module_allowlist ]] || { echo 'Release without modular drivers cannot use a module allowlist' >&2; exit 1; }
  ! grep -Eq '^CONFIG_[A-Za-z0-9_]+=m$' "$source_config" || {
    echo 'Module-free config still selects loadable modules' >&2; exit 1
  }
  [[ -z $(find "$source_modules" -type f -name '*.ko*' -print -quit) ]] || {
    echo 'Source release unexpectedly contains loadable modules' >&2; exit 1
  }
  if grep -qx '# CONFIG_MODULES is not set' "$source_config"; then
    grep -qx 'CONFIG_SYSTEM_TRUSTED_KEYS=""' "$source_config" || {
      echo 'Static kernel still embeds an external trust anchor' >&2; exit 1
    }
  fi
fi
if grep -qx 'CONFIG_SYSTEM_TRUSTED_KEYS="certs/gentooshit_external_modules.pem"' "$source_config"; then
  [[ -s $source_tree/certs/gentooshit_external_modules.pem &&
     -s $target/usr/src/linux/certs/gentooshit_external_modules.pem &&
     $(digest "$source_tree/certs/gentooshit_external_modules.pem") == \
     "$(digest "$target/usr/src/linux/certs/gentooshit_external_modules.pem")" ]] || {
    echo 'External-module trust anchor differs from the encrypted root' >&2; exit 1
  }
elif ! grep -qx 'CONFIG_SYSTEM_TRUSTED_KEYS=""' "$source_config"; then
  echo 'Unexpected system trust anchor in kernel config' >&2; exit 1
fi
[[ -d $target/lib/modules/$known_release &&
   -s $target/boot/EFI/Gentoo/A.efi && -s $target/boot/EFI/Gentoo/B.efi ]] || {
  echo 'Existing encrypted A/B fallback is incomplete' >&2; exit 1
}

install -d -m 755 "$new_tree" "$new_modules"
rsync -aHAXS --numeric-ids --one-file-system --exclude='/certs/signing_key.pem' \
  "$source_tree/" "$new_tree/"
if grep -qx '# CONFIG_MODULES is not set' "$source_config"; then
  rm -f "$new_tree/Module.symvers"
fi
rsync -aHAXS --numeric-ids --one-file-system "$source_modules/" "$new_modules/"
rm -f "$new_modules/build" "$new_modules/source"
ln -s "/usr/src/linux-$release" "$new_modules/build"
ln -s "/usr/src/linux-$release" "$new_modules/source"
install -m 600 "$source_kernel" "$new_kernel"
install -m 600 "$source_config" "$new_config"
[[ $(digest "$new_kernel") == "$(digest "$source_kernel")" &&
   $(digest "$new_tree/.config") == "$(digest "$new_config")" &&
   $(digest "$new_modules/modules.builtin") == "$(digest "$source_modules/modules.builtin")" &&
   $(digest "$new_modules/modules.builtin.modinfo") == "$(digest "$source_modules/modules.builtin.modinfo")" ]] &&
  { if grep -qx '# CONFIG_MODULES is not set' "$source_config"; then
      [[ ! -e $new_tree/Module.symvers ]];
    else
      [[ -s $new_tree/Module.symvers &&
         $(digest "$new_tree/Module.symvers") == "$(digest "$source_tree/Module.symvers")" ]];
    fi; } &&
  [[ ! -e $new_tree/certs/signing_key.pem ]] || {
  echo 'Versioned kernel copy failed validation' >&2; exit 1
}
if (( modular )); then
  [[ $(digest "$new_modules/gentooshit-build.x509") == "$(digest "$source_cert")" ]] || {
    echo 'Copied module certificate differs from source' >&2; exit 1
  }
  python3 "$(dirname "$0")/verify-module-signatures.py" "$release" \
    "$new_modules/gentooshit-build.x509" --root "$target" --allowlist "$module_allowlist"
else
  [[ -z $(find "$new_modules" -type f -name '*.ko*' -print -quit) ]] || {
    echo 'Module-free copy contains loadable modules' >&2; exit 1
  }
fi
echo "Staged $release beside the existing encrypted A/B kernel. Build its initramfs next."
