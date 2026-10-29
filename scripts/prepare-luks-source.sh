#!/usr/bin/env bash
# Run as root in the booted and verified strict/enforcing source guest.
# Rebuild the kernel for LUKS2 and signed modules before making a read-only copy.
set -euo pipefail
HELPER_DIR="$(cd "$(dirname "$0")" && pwd)"
usage() { echo "Usage: $0 [--update-id 4_TO_20_ALPHANUMERIC_CHARS [--external-module-trust] [--vm-minimal-modules|--vm-no-modules] | --finalize-installed]" >&2; exit 2; }
finalize_only=0 update_id='' external_trust=0 vm_minimal=0 vm_no_modules=0
if [[ $# -eq 1 && $1 == --finalize-installed ]]; then
  finalize_only=1
elif [[ $# -gt 0 ]]; then
  [[ $# -ge 2 && $1 == --update-id && $2 =~ ^[A-Za-z0-9]{4,20}$ ]] || usage
  update_id=$2
  shift 2
  for flag in "$@"; do
    case $flag in
      --external-module-trust) (( external_trust == 0 )) || usage; external_trust=1 ;;
      --vm-minimal-modules) (( vm_minimal == 0 )) || usage; vm_minimal=1 ;;
      --vm-no-modules) (( vm_no_modules == 0 )) || usage; vm_no_modules=1; vm_minimal=1 ;;
      *) usage ;;
    esac
  done
fi
(( ! vm_no_modules || ! external_trust )) || {
  echo 'A module-free VM kernel cannot include external module trust' >&2; exit 2
}
[[ $EUID -eq 0 ]] || { echo 'Run as root in the Gentoo guest' >&2; exit 1; }
if (( vm_minimal )); then
  [[ -r /sys/class/dmi/id/sys_vendor ]] &&
    grep -qi QEMU /sys/class/dmi/id/sys_vendor || {
    echo 'VM module-minimization profiles require a QEMU guest' >&2; exit 1
  }
fi
[[ -d /usr/src/linux ]] || { echo 'Missing kernel source' >&2; exit 1; }
[[ -f "$HELPER_DIR/verify-module-signatures.py" ]] || {
  echo 'Copy verify-module-signatures.py beside this helper' >&2; exit 1
}
[[ -f "$HELPER_DIR/reconcile-installed-selinux-labels.sh" &&
   ! -L "$HELPER_DIR/reconcile-installed-selinux-labels.sh" ]] || {
  echo 'Copy reconcile-installed-selinux-labels.sh beside this helper' >&2; exit 1
}
mountpoint -q /boot || { echo '/boot ESP must be mounted' >&2; exit 1; }
[[ -r /etc/portage/make.conf ]] || { echo 'This is not the configured Gentoo root' >&2; exit 1; }
grep -qx 'SELINUX=enforcing' /etc/selinux/config &&
grep -qx 'SELINUXTYPE=strict' /etc/selinux/config &&
[[ "$(getenforce)" == Enforcing ]] || {
  echo 'Boot and verify strict/enforcing SELinux before building the final kernel' >&2; exit 1
}
cd /usr/src/linux
if [[ -n $update_id ]]; then
  old_release=$(uname -r)
  old_cert="/lib/modules/$old_release/gentooshit-build.x509"
  if [[ -z $(find "/lib/modules/$old_release" -type f -name '*.ko*' -print -quit 2>/dev/null) ]]; then
    [[ -s "/lib/modules/$old_release/build/.config" && -r /proc/config.gz ]] &&
      cmp -s "/lib/modules/$old_release/build/.config" <(zcat /proc/config.gz) || {
      echo 'Cannot bind the module-free current build tree to the running kernel' >&2; exit 1
    }
  elif [[ -s $old_cert ]]; then
    python3 "$HELPER_DIR/verify-module-signatures.py" "$old_release" "$old_cert"
  else
    [[ -s certs/signing_key.x509 && -r /proc/config.gz ]] &&
      cmp -s .config <(zcat /proc/config.gz) || {
      echo 'Cannot bind the current build certificate to the running kernel' >&2; exit 1
    }
    python3 "$HELPER_DIR/verify-module-signatures.py" "$old_release" certs/signing_key.x509
    install -m 644 certs/signing_key.x509 "$old_cert"
    restorecon "$old_cert"
  fi
fi
if (( ! finalize_only )); then
  for fragment in kernel-base kernel-hardened kernel-crypt kernel-enforcing; do
    [[ -f "/root/$fragment.fragment" ]] || { echo "Missing /root/$fragment.fragment" >&2; exit 1; }
  done
  fragments=(/root/kernel-base.fragment /root/kernel-hardened.fragment
             /root/kernel-crypt.fragment /root/kernel-enforcing.fragment)
  if (( external_trust )); then
    [[ -s /root/external-module-trust.fragment &&
       -s certs/gentooshit_external_modules.pem ]] || {
      echo 'External trust fragment or public certificate is missing' >&2; exit 1
    }
    openssl x509 -in certs/gentooshit_external_modules.pem -checkend 0 -noout >/dev/null || {
      echo 'External module trust certificate is invalid or expired' >&2; exit 1
    }
    fragments+=(/root/external-module-trust.fragment)
  fi
  if (( vm_minimal )); then
    [[ -s /root/virtio-minimal-modules.fragment ]] || {
      echo 'VM minimal-module fragment is missing' >&2; exit 1
    }
    fragments+=(/root/virtio-minimal-modules.fragment)
  fi
  if (( vm_no_modules )); then
    [[ -s /root/virtio-no-modules.fragment ]] || {
      echo 'VM no-modules fragment is missing' >&2; exit 1
    }
    fragments+=(/root/virtio-no-modules.fragment)
  fi
  # An update build should not silently advance unrelated packages on the
  # shared root. Refresh the system in a separate, reviewed transaction.
  FEATURES=-test emerge --noreplace sys-fs/cryptsetup sys-kernel/dracut
  make LLVM=1 defconfig
  ./scripts/kconfig/merge_config.sh -m .config "${fragments[@]}"
  make LLVM=1 olddefconfig
  if [[ -n $update_id ]]; then
    ./scripts/config --set-str LOCALVERSION "-u${update_id}-strict"
    make LLVM=1 olddefconfig
  fi
  # An existing source tree can retain include/config/kernel.release from a
  # previous build even after .config changes. Refresh it before the release
  # collision check; otherwise make -s kernelrelease reports the stale name.
  make LLVM=1 prepare
fi
release="$(make -s kernelrelease)"
[[ "$release" == *-strict ]] || { echo "Unexpected kernel release: $release" >&2; exit 1; }
if [[ -n $update_id && $release != *-u"$update_id"-strict ]]; then
  echo "Update release does not contain requested ID: $release" >&2; exit 1
fi
if (( external_trust )); then
  grep -qx 'CONFIG_SYSTEM_TRUSTED_KEYS="certs/gentooshit_external_modules.pem"' .config || {
    echo 'External module certificate was not embedded in the kernel config' >&2; exit 1
  }
  grep -qx 'CONFIG_MODVERSIONS=y' .config || {
    echo 'External module symbol version checking is disabled' >&2; exit 1
  }
fi
if (( vm_minimal )); then
  ! grep -Eq '^CONFIG_[A-Za-z0-9_]+=m$' .config || {
    echo 'VM minimal profile still has loadable modules' >&2; exit 1
  }
fi
if (( vm_no_modules )); then
  grep -qx '# CONFIG_MODULES is not set' .config || {
    echo 'VM kernel still supports loadable modules' >&2; exit 1
  }
  grep -qx 'CONFIG_SYSTEM_TRUSTED_KEYS=""' .config || {
    echo 'VM static kernel still trusts an external module certificate' >&2; exit 1
  }
fi
if (( ! finalize_only )); then
  [[ "$release" != "$(uname -r)" ]] || { echo 'Refusing to overwrite the running kernel release' >&2; exit 1; }
  for installed in "/lib/modules/$release" "/boot/vmlinuz-$release" "/boot/config-$release" "/boot/System.map-$release"; do
    [[ ! -e "$installed" && ! -L "$installed" ]] || {
      echo "Refusing to overwrite an installed release: $installed" >&2; exit 1
    }
  done
  if [[ -n $update_id ]]; then
    old_release=$(uname -r)
    [[ -d "/lib/modules/$old_release" && -s "/boot/vmlinuz-$old_release" ]] || {
      echo 'Running kernel and module tree must remain available as fallback' >&2; exit 1
    }
  fi
fi
for option in CONFIG_VIRTIO_BLK=y CONFIG_HW_RANDOM_VIRTIO=y CONFIG_EXT4_FS=y CONFIG_DRM_VIRTIO_GPU=y \
              CONFIG_SND_HDA_GENERIC=y CONFIG_SECURITY_SELINUX=y CONFIG_CFI=y CONFIG_LTO_CLANG_THIN=y \
              CONFIG_NF_TABLES=y CONFIG_NF_TABLES_INET=y CONFIG_NFT_CT=y \
              CONFIG_IKCONFIG=y CONFIG_IKCONFIG_PROC=y \
              CONFIG_DM_CRYPT=y CONFIG_CRYPTO_XTS=y CONFIG_CRYPTO_AES=y \
              'CONFIG_CMDLINE=""'; do
  grep -qx "$option" .config || { echo "Missing kernel option: $option" >&2; exit 1; }
done
for symbol in PCMCIA CARDBUS YENTA AGP X86_IOPL_IOPERM; do
  grep -qx "# CONFIG_$symbol is not set" .config || {
    echo "Legacy kernel option remained enabled: CONFIG_$symbol" >&2; exit 1
  }
done
grep -qx 'CONFIG_EXPERT=y' .config || {
  echo 'Cannot verify expert-only legacy interfaces are compiled out' >&2; exit 1
}
for symbol in MODIFY_LDT_SYSCALL X86_16BIT X86_VSYSCALL_EMULATION DEVPORT VIRTIO_PCI_LEGACY; do
  ! grep -Eq "^CONFIG_$symbol=[ym]$" .config || {
    echo "Legacy kernel option remained enabled: CONFIG_$symbol" >&2; exit 1
  }
done
if (( ! vm_no_modules )); then
  for option in CONFIG_MODULE_SIG=y CONFIG_MODULE_SIG_ALL=y CONFIG_MODULE_SIG_FORCE=y; do
    grep -qx "$option" .config || { echo "Missing kernel option: $option" >&2; exit 1; }
  done
fi
grep -qx '# CONFIG_HIBERNATION is not set' .config || { echo 'Hibernation remains enabled' >&2; exit 1; }
for option in '# CONFIG_SECURITY_SELINUX_BOOTPARAM is not set' \
              '# CONFIG_SECURITY_SELINUX_DEVELOP is not set'; do
  grep -qx "$option" .config || { echo "Missing final strict kernel option: $option" >&2; exit 1; }
done
if (( ! finalize_only )); then
  jobs="${GENTOO_KERNEL_JOBS:-2}"
  [[ "$jobs" =~ ^[12]$ ]] || { echo 'GENTOO_KERNEL_JOBS must be 1 or 2 for this run' >&2; exit 2; }
  rm -f certs/signing_key.pem certs/signing_key.x509
  # A prior module-capable build can leave this ABI inventory behind. A
  # CONFIG_MODULES=n release must not advertise stale module symbols.
  if (( vm_no_modules )); then rm -f Module.symvers; fi
  make LLVM=1 -j"$jobs"
  if (( vm_no_modules )); then
    install -d -m 755 "/lib/modules/$release"
    for metadata in modules.builtin modules.builtin.modinfo; do
      [[ ! -f $metadata ]] || install -m 644 "$metadata" "/lib/modules/$release/$metadata"
    done
    ln -s /usr/src/linux "/lib/modules/$release/build"
    ln -s /usr/src/linux "/lib/modules/$release/source"
    restorecon -R "/lib/modules/$release"
  else
    make LLVM=1 modules_install
  fi
  make LLVM=1 install
fi
[[ -s "/boot/vmlinuz-$release" && -d "/lib/modules/$release" ]] || {
  echo 'Kernel or its modules were not installed' >&2; exit 1
}
if [[ -n $update_id ]]; then
  [[ -s "/boot/vmlinuz-$old_release" && -d "/lib/modules/$old_release" ]] || {
    echo 'Previous kernel release disappeared during update' >&2; exit 1
  }
fi
cmp -s .config "/boot/config-$release" || {
  echo 'Installed kernel config differs from the current build config' >&2; exit 1
}
if (( vm_minimal )); then
  [[ -z $(find "/lib/modules/$release" -type f -name '*.ko*' -print -quit) ]] || {
    echo 'VM minimal build installed a loadable module' >&2; exit 1
  }
else
  [[ -s certs/signing_key.x509 ]] || { echo 'Kernel build certificate is missing' >&2; exit 1; }
  python3 "$HELPER_DIR/verify-module-signatures.py" "$release" certs/signing_key.x509
fi
if [[ -s certs/signing_key.x509 ]]; then
  install -m 644 certs/signing_key.x509 "/lib/modules/$release/gentooshit-build.x509"
  restorecon "/lib/modules/$release/gentooshit-build.x509"
fi
grub-mkconfig -o /boot/grub/grub.cfg
rm -f certs/signing_key.pem
# Package merges, env-update and kernel installation can create files after
# the last whole-system relabel. Reconcile and verify before source handoff.
bash "$HELPER_DIR/reconcile-installed-selinux-labels.sh" --apply
printf 'LUKS-ready kernel installed: %s\n' "$release"
printf 'Leave the source VM powered off before starting scripts/launch-migration.sh.\n'
