#!/usr/bin/env bash
# Verify every exported guest input before asking the host to sign a UKI.
set -euo pipefail
umask 077
REPO="$(cd "$(dirname "$0")/.." && pwd)"
usage() {
  echo "Usage: $0 --export-dir DIR --output IMAGE.efi [--root-fs ext4|btrfs] [--root-subvol @|@NAME] [--rescue-pre-mount|--verified-root-trial|--verified-root-service-trial|--verified-root-service-v2-trial]" >&2
  echo '       B trial: --root-audit-bundle DIR --audit-fuse2fs FILE --audit-fsverity FILE --audit-fsverity-library FILE' >&2
  echo '       Physical service B: --physical-audit-bundle DIR --audit-fuse2fs FILE --audit-fsverity FILE --audit-fsverity-library FILE' >&2
  echo '       Physical service A bootstrap: --physical-a-audit-bundle DIR --audit-fsverity FILE --audit-fsverity-library FILE' >&2
  echo "       Physical: add --physical-profile --storage nvme|ahci --input KIND --gpu KIND --network-driver CONFIG_NAME --only-net-vendor CONFIG_NAME --luks-uuid UUID --root-uuid UUID --db-cert-der-sha256 HASH --kernel-sha256 HASH --initrd-sha256 HASH [--module-allowlist PATH] [--watchdog-driver amd-sp5100|intel-itco|qemu-i6300esb]" >&2
  echo '       Physical verity probe: add --physical-verity-probe --verity-manifest FILE --verity-manifest-sha256 HASH --verity-slot A|B --verity-image-uuid UUID; --root-uuid is the Btrfs store UUID' >&2
  echo '       Physical service trial: use --physical-verity-service-trial for the original B, --physical-forceoff-b-trial for force-off B, or --physical-watchdog-b-trial for the fixed QEMU watchdog B' >&2
  echo '       Physical A bootstrap: use --physical-verity-service-a-bootstrap with the fixed A manifest and sealed identical-content audit' >&2
  echo '       Force-off A bootstrap: use --physical-forceoff-a-bootstrap with its distinct A manifest and matching-content host audit' >&2
}
EXPORT=''; OUTPUT=''; ROOT_FS=ext4 ROOT_SUBVOL=@ RESCUE_PRE_MOUNT=0
VERIFIED_ROOT_TRIAL=0 VERIFIED_ROOT_SERVICE_TRIAL=0 VERIFIED_ROOT_SERVICE_V2_TRIAL=0
PROFILE=vm STORAGE='' MODULE_ALLOWLIST='' HOST_KVM='' WATCHDOG_DRIVER='' DB_DER_PIN='' KERNEL_PIN='' INITRD_PIN=''
EXPECTED_LUKS_UUID='' EXPECTED_ROOT_UUID=''
PHYSICAL_VERITY_PROBE=0 PHYSICAL_VERITY_SERVICE_TRIAL=0 PHYSICAL_FORCEOFF_B_TRIAL=0 PHYSICAL_WATCHDOG_B_TRIAL=0 PHYSICAL_A_BOOTSTRAP=0 PHYSICAL_FORCEOFF_A_BOOTSTRAP=0
VERITY_MANIFEST='' VERITY_MANIFEST_PIN='' VERITY_SLOT='' VERITY_IMAGE_UUID=''
ROOT_AUDIT_BUNDLE='' PHYSICAL_AUDIT_BUNDLE='' PHYSICAL_A_AUDIT_BUNDLE=''
AUDIT_FUSE2FS='' AUDIT_FSVERITY='' AUDIT_FSVERITY_LIBRARY=''
REQUIRE_NFT_NAT=0 FIRMWARE_ZSTD_ONLY=0
INPUTS=() GPUS=() NETWORK=() NET_VENDORS=() DISABLED=()
while (($#)); do
  case "$1" in
    --export-dir) [[ $# -ge 2 ]] || { usage; exit 2; }; EXPORT="$2"; shift 2;;
    --output) [[ $# -ge 2 ]] || { usage; exit 2; }; OUTPUT="$2"; shift 2;;
    --root-fs) [[ $# -ge 2 ]] || { usage; exit 2; }; ROOT_FS="$2"; shift 2;;
    --root-subvol) [[ $# -ge 2 ]] || { usage; exit 2; }; ROOT_SUBVOL="$2"; shift 2;;
    --rescue-pre-mount) RESCUE_PRE_MOUNT=1; shift;;
    --verified-root-trial) VERIFIED_ROOT_TRIAL=1; shift;;
    --verified-root-service-trial) VERIFIED_ROOT_SERVICE_TRIAL=1; shift;;
    --verified-root-service-v2-trial) VERIFIED_ROOT_SERVICE_V2_TRIAL=1; shift;;
    --root-audit-bundle) [[ $# -ge 2 ]] || { usage; exit 2; }; ROOT_AUDIT_BUNDLE=$2; shift 2;;
    --physical-audit-bundle) [[ $# -ge 2 ]] || { usage; exit 2; }; PHYSICAL_AUDIT_BUNDLE=$2; shift 2;;
    --physical-a-audit-bundle) [[ $# -ge 2 ]] || { usage; exit 2; }; PHYSICAL_A_AUDIT_BUNDLE=$2; shift 2;;
    --audit-fuse2fs) [[ $# -ge 2 ]] || { usage; exit 2; }; AUDIT_FUSE2FS=$2; shift 2;;
    --audit-fsverity) [[ $# -ge 2 ]] || { usage; exit 2; }; AUDIT_FSVERITY=$2; shift 2;;
    --audit-fsverity-library) [[ $# -ge 2 ]] || { usage; exit 2; }; AUDIT_FSVERITY_LIBRARY=$2; shift 2;;
    --physical-profile) PROFILE=physical; shift;;
    --physical-verity-probe) PHYSICAL_VERITY_PROBE=1; shift;;
    --physical-verity-service-trial) PHYSICAL_VERITY_SERVICE_TRIAL=1; shift;;
    --physical-forceoff-b-trial) PHYSICAL_VERITY_SERVICE_TRIAL=1; PHYSICAL_FORCEOFF_B_TRIAL=1; shift;;
    --physical-watchdog-b-trial) PHYSICAL_VERITY_SERVICE_TRIAL=1; PHYSICAL_WATCHDOG_B_TRIAL=1; shift;;
    --physical-verity-service-a-bootstrap) PHYSICAL_A_BOOTSTRAP=1; shift;;
    --physical-forceoff-a-bootstrap) PHYSICAL_A_BOOTSTRAP=1; PHYSICAL_FORCEOFF_A_BOOTSTRAP=1; shift;;
    --verity-manifest) [[ $# -ge 2 ]] || { usage; exit 2; }; VERITY_MANIFEST=$2; shift 2;;
    --verity-manifest-sha256) [[ $# -ge 2 ]] || { usage; exit 2; }; VERITY_MANIFEST_PIN=$2; shift 2;;
    --verity-slot) [[ $# -ge 2 ]] || { usage; exit 2; }; VERITY_SLOT=$2; shift 2;;
    --verity-image-uuid) [[ $# -ge 2 ]] || { usage; exit 2; }; VERITY_IMAGE_UUID=$2; shift 2;;
    --storage) [[ $# -ge 2 ]] || { usage; exit 2; }; STORAGE=$2; shift 2;;
    --input) [[ $# -ge 2 ]] || { usage; exit 2; }; INPUTS+=("$2"); shift 2;;
    --gpu) [[ $# -ge 2 ]] || { usage; exit 2; }; GPUS+=("$2"); shift 2;;
    --network-driver) [[ $# -ge 2 ]] || { usage; exit 2; }; NETWORK+=("$2"); shift 2;;
    --only-net-vendor) [[ $# -ge 2 ]] || { usage; exit 2; }; NET_VENDORS+=("$2"); shift 2;;
    --require-disabled) [[ $# -ge 2 ]] || { usage; exit 2; }; DISABLED+=("$2"); shift 2;;
    --module-allowlist) [[ $# -ge 2 ]] || { usage; exit 2; }; MODULE_ALLOWLIST=$2; shift 2;;
    --host-kvm) [[ $# -ge 2 ]] || { usage; exit 2; }; HOST_KVM=$2; shift 2;;
    --watchdog-driver) [[ $# -ge 2 ]] || { usage; exit 2; }; WATCHDOG_DRIVER=$2; shift 2;;
    --require-nft-nat) REQUIRE_NFT_NAT=1; shift;;
    --firmware-zstd-only) FIRMWARE_ZSTD_ONLY=1; shift;;
    --db-cert-der-sha256) [[ $# -ge 2 ]] || { usage; exit 2; }; DB_DER_PIN=$2; shift 2;;
    --luks-uuid) [[ $# -ge 2 ]] || { usage; exit 2; }; EXPECTED_LUKS_UUID=$2; shift 2;;
    --root-uuid) [[ $# -ge 2 ]] || { usage; exit 2; }; EXPECTED_ROOT_UUID=$2; shift 2;;
    --kernel-sha256) [[ $# -ge 2 ]] || { usage; exit 2; }; KERNEL_PIN=$2; shift 2;;
    --initrd-sha256) [[ $# -ge 2 ]] || { usage; exit 2; }; INITRD_PIN=$2; shift 2;;
    *) usage; exit 2;;
  esac
done
[[ -n "$EXPORT" && -n "$OUTPUT" ]] || { usage; exit 2; }
[[ ! -e "$OUTPUT" && ! -L "$OUTPUT" ]] || {
  echo "Refusing to replace existing UKI: $OUTPUT" >&2; exit 1
}
[[ "$ROOT_FS" == ext4 || "$ROOT_FS" == btrfs ]] || { usage; exit 2; }
uuid_pattern='[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'
(( VERIFIED_ROOT_TRIAL + VERIFIED_ROOT_SERVICE_TRIAL + VERIFIED_ROOT_SERVICE_V2_TRIAL <= 1 )) || {
  echo 'Select exactly one verified-root trial profile' >&2; exit 2
}
(( PHYSICAL_VERITY_PROBE + PHYSICAL_VERITY_SERVICE_TRIAL + PHYSICAL_A_BOOTSTRAP <= 1 )) || {
  echo 'Select one physical verity trial profile' >&2; exit 2
}
(( PHYSICAL_FORCEOFF_B_TRIAL + PHYSICAL_WATCHDOG_B_TRIAL <= 1 )) || {
  echo 'Force-off and watchdog B trial profiles are exclusive' >&2; exit 2
}
if ((VERIFIED_ROOT_TRIAL || VERIFIED_ROOT_SERVICE_TRIAL || VERIFIED_ROOT_SERVICE_V2_TRIAL)); then
  [[ $ROOT_FS == btrfs && $ROOT_SUBVOL == @restored && $RESCUE_PRE_MOUNT == 0 ]] || {
    echo 'The verified-root trial requires the fixed Btrfs store and no rescue break' >&2; exit 2
  }
fi
if [[ $PROFILE == physical ]]; then
  [[ $RESCUE_PRE_MOUNT == 0 && $VERIFIED_ROOT_TRIAL == 0 &&
     $VERIFIED_ROOT_SERVICE_TRIAL == 0 && $VERIFIED_ROOT_SERVICE_V2_TRIAL == 0 &&
     -n $STORAGE && ${#INPUTS[@]} -gt 0 &&
     ${#GPUS[@]} -gt 0 && ${#NETWORK[@]} -gt 0 && ${#NET_VENDORS[@]} -gt 0 &&
     $DB_DER_PIN =~ ^[0-9a-f]{64}$ && $KERNEL_PIN =~ ^[0-9a-f]{64}$ &&
     $INITRD_PIN =~ ^[0-9a-f]{64}$ &&
     $EXPECTED_LUKS_UUID =~ ^$uuid_pattern$ && $EXPECTED_ROOT_UUID =~ ^$uuid_pattern$ &&
     $EXPECTED_LUKS_UUID != $EXPECTED_ROOT_UUID &&
     $EXPECTED_LUKS_UUID != 00000000-0000-0000-0000-000000000000 &&
     $EXPECTED_ROOT_UUID != 00000000-0000-0000-0000-000000000000 &&
     -n ${GENTOO_KEY_DIR:-} ]] || {
    echo 'Physical signing needs explicit hardware, independent LUKS/root UUIDs, db DER, kernel and initrd SHA-256 pins, and GENTOO_KEY_DIR; rescue mode is separate; verified-root trial is VM-only' >&2; exit 2
  }
  VM_KEY_DIR=${XDG_STATE_HOME:-$HOME/.local/state}/gentooshit-secureboot
  [[ -d $GENTOO_KEY_DIR && ! -L $GENTOO_KEY_DIR &&
     $(readlink -f -- "$GENTOO_KEY_DIR") != $(readlink -m -- "$VM_KEY_DIR") ]] || {
    echo 'Physical signing key directory is missing or points to the VM test identity' >&2; exit 2
  }
  [[ -s $GENTOO_KEY_DIR/db.crt && ! -L $GENTOO_KEY_DIR/db.crt ]] || {
    echo 'Physical db certificate is missing or linked' >&2; exit 2
  }
  db_subject=$(openssl x509 -in "$GENTOO_KEY_DIR/db.crt" -noout -subject -nameopt RFC2253)
  [[ $db_subject != *'CN=Hostile Gentoo VM '* ]] || {
    echo 'Physical profile refuses a copied VM test certificate' >&2; exit 2
  }
  actual_pin=$(openssl x509 -in "$GENTOO_KEY_DIR/db.crt" -outform DER | sha256sum | cut -d' ' -f1)
  [[ $actual_pin == "$DB_DER_PIN" ]] || {
    echo 'Physical db certificate differs from the independent DER SHA-256 pin' >&2; exit 1
  }
  if ((PHYSICAL_VERITY_PROBE || PHYSICAL_VERITY_SERVICE_TRIAL || PHYSICAL_A_BOOTSTRAP)); then
    [[ $ROOT_FS == ext4 && $ROOT_SUBVOL == @ && -n $VERITY_MANIFEST &&
       $VERITY_MANIFEST_PIN =~ ^[0-9a-f]{64}$ &&
       ( $VERITY_SLOT == A || $VERITY_SLOT == B ) &&
       $VERITY_IMAGE_UUID =~ ^$uuid_pattern$ &&
       $VERITY_IMAGE_UUID != "$EXPECTED_LUKS_UUID" &&
       $VERITY_IMAGE_UUID != "$EXPECTED_ROOT_UUID" ]] || {
      echo 'Physical verity trial needs ext4 image, independent manifest pin, slot and image UUID' >&2; exit 2
    }
    if ((PHYSICAL_VERITY_SERVICE_TRIAL)); then
      [[ $VERITY_SLOT == B ]] || {
        echo 'Physical service signing is fixed to the reviewed B slot' >&2; exit 2
      }
      if ((PHYSICAL_FORCEOFF_B_TRIAL)); then
        [[ $VERITY_MANIFEST_PIN == 586b20801493c61818184c535f21f03184feed33751051e0b0060d76d12ce240 ]] || {
          echo 'Force-off B signing requires the independently reviewed new manifest' >&2; exit 2
        }
      fi
      if ((PHYSICAL_WATCHDOG_B_TRIAL)); then
        [[ $VERITY_MANIFEST_PIN == 6b04036dc03379c5d4253fb820e78ca62ad030252178472d0877a2c012d71e34 &&
           $KERNEL_PIN == 84f6087f33bf11513c36f4a4bc4606f51dceee168d181b91c3f9f69239c24487 &&
           $INITRD_PIN == 3ee101dc46787d45e297414fd2eb30bb6b5866d08f211aa49ed0bcc0050286f9 &&
           $WATCHDOG_DRIVER == qemu-i6300esb ]] || {
          echo 'Watchdog B signing requires the reviewed QEMU driver, manifest, kernel and service initrd pins' >&2; exit 2
        }
      fi
    fi
    if ((PHYSICAL_A_BOOTSTRAP)); then
      physical_a_manifest_pin=ba5145e7b5d3a23897a998aabdae3fd21ac6969dac6a3715029bcb9e010912b3
      (( ! PHYSICAL_FORCEOFF_A_BOOTSTRAP )) || physical_a_manifest_pin=8bebe206b93fa50d011fb718daf29afc887dcf580fd31463aa8850b866941d28
      [[ $VERITY_SLOT == A && $VERITY_MANIFEST_PIN == "$physical_a_manifest_pin" ]] || {
        echo 'Physical A bootstrap requires the independently reviewed A manifest and slot' >&2; exit 2
      }
    fi
  else
    [[ -z $VERITY_MANIFEST && -z $VERITY_MANIFEST_PIN &&
       -z $VERITY_SLOT && -z $VERITY_IMAGE_UUID ]] || {
      echo 'Physical verity inputs require a physical verity profile' >&2; exit 2
    }
  fi
else
  [[ -z $STORAGE && ${#INPUTS[@]} -eq 0 && ${#GPUS[@]} -eq 0 &&
     ${#NETWORK[@]} -eq 0 && ${#NET_VENDORS[@]} -eq 0 && ${#DISABLED[@]} -eq 0 &&
     -z $MODULE_ALLOWLIST && -z $HOST_KVM && -z $WATCHDOG_DRIVER && -z $DB_DER_PIN &&
     -z $KERNEL_PIN && -z $INITRD_PIN &&
     -z $EXPECTED_LUKS_UUID && -z $EXPECTED_ROOT_UUID &&
     $REQUIRE_NFT_NAT == 0 && $FIRMWARE_ZSTD_ONLY == 0 &&
     $PHYSICAL_VERITY_PROBE == 0 && $PHYSICAL_VERITY_SERVICE_TRIAL == 0 &&
     $PHYSICAL_A_BOOTSTRAP == 0 &&
     -z $VERITY_MANIFEST &&
     -z $VERITY_MANIFEST_PIN && -z $VERITY_SLOT && -z $VERITY_IMAGE_UUID ]] || {
    echo 'Physical hardware options require --physical-profile' >&2; exit 2
  }
fi
if ((VERIFIED_ROOT_SERVICE_V2_TRIAL)); then
  [[ -n $ROOT_AUDIT_BUNDLE && -z $PHYSICAL_AUDIT_BUNDLE && -z $PHYSICAL_A_AUDIT_BUNDLE &&
     -n $AUDIT_FUSE2FS && -n $AUDIT_FSVERITY &&
     -n $AUDIT_FSVERITY_LIBRARY ]] || {
    echo 'B trial signing requires the complete sealed host root audit bundle and parser paths' >&2; exit 2
  }
elif ((PHYSICAL_VERITY_SERVICE_TRIAL)); then
  [[ -z $ROOT_AUDIT_BUNDLE && -n $PHYSICAL_AUDIT_BUNDLE && -z $PHYSICAL_A_AUDIT_BUNDLE &&
     -n $AUDIT_FUSE2FS && -n $AUDIT_FSVERITY &&
     -n $AUDIT_FSVERITY_LIBRARY ]] || {
    echo 'Physical service signing requires the complete sealed host root audit bundle and parser paths' >&2; exit 2
  }
elif ((PHYSICAL_A_BOOTSTRAP)); then
  [[ -z $ROOT_AUDIT_BUNDLE && -z $PHYSICAL_AUDIT_BUNDLE &&
     -n $PHYSICAL_A_AUDIT_BUNDLE && -z $AUDIT_FUSE2FS &&
     -n $AUDIT_FSVERITY && -n $AUDIT_FSVERITY_LIBRARY ]] || {
    echo 'Physical A signing requires the sealed identical-content host audit bundle and fs-verity paths' >&2; exit 2
  }
else
  [[ -z $ROOT_AUDIT_BUNDLE && -z $PHYSICAL_AUDIT_BUNDLE && -z $PHYSICAL_A_AUDIT_BUNDLE &&
     -z $AUDIT_FUSE2FS && -z $AUDIT_FSVERITY &&
     -z $AUDIT_FSVERITY_LIBRARY ]] || {
    echo 'Host root audit options belong only to a reviewed VM or physical service trial' >&2; exit 2
  }
fi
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
if ((VERIFIED_ROOT_TRIAL || VERIFIED_ROOT_SERVICE_TRIAL || VERIFIED_ROOT_SERVICE_V2_TRIAL || PHYSICAL_VERITY_PROBE || PHYSICAL_VERITY_SERVICE_TRIAL || PHYSICAL_A_BOOTSTRAP)); then
  CMDLINE_TEMPLATE="$REPO/config/verified-root/full-v1.cmdline.template"
fi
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
if [[ $PROFILE == physical ]]; then
  [[ $(sha256sum "$EXPORT/kernel" | cut -d' ' -f1) == "$KERNEL_PIN" ]] || {
    echo 'Physical kernel differs from the independently reviewed SHA-256 pin' >&2; exit 1
  }
fi
release="$(<"$EXPORT/uname")"
[[ "$release" =~ ^[A-Za-z0-9._+-]+-strict$ ]] || { echo 'Export is not a final strict kernel' >&2; exit 1; }
if ((PHYSICAL_WATCHDOG_B_TRIAL)); then
  [[ $release == 7.3.0-gentoo-u20261028PAMD4HVZCWDT-strict &&
     $(sha256sum "$EXPORT/os-release" | cut -d' ' -f1) == c20ce80a46f47bca85c0b4273c90a1a77c24cf629fbc1d30426d24375b839172 ]] || {
    echo 'Watchdog B export release or OS marker differs from the reviewed candidate' >&2; exit 1
  }
fi
for option in 'CONFIG_EFI_STUB=y' 'CONFIG_BLK_DEV_INITRD=y' \
              'CONFIG_KERNEL_GZIP=y' 'CONFIG_SECURITY_SELINUX=y' \
              'CONFIG_DM_CRYPT=y' 'CONFIG_CRYPTO_AES=y' 'CONFIG_CRYPTO_XTS=y' \
              'CONFIG_IKCONFIG_PROC=y' 'CONFIG_CMDLINE=""' \
              '# CONFIG_HIBERNATION is not set' \
              '# CONFIG_SECURITY_SELINUX_BOOTPARAM is not set' \
              '# CONFIG_SECURITY_SELINUX_DEVELOP is not set'; do
  grep -qx "$option" "$EXPORT/kernel.config" || { echo "Kernel config lacks $option" >&2; exit 1; }
done
if [[ $PROFILE == vm ]]; then
  for option in 'CONFIG_VIRTIO_BLK=y' 'CONFIG_HW_RANDOM_VIRTIO=y'; do
    grep -qx "$option" "$EXPORT/kernel.config" || { echo "VM kernel config lacks $option" >&2; exit 1; }
  done
else
  profile_args=(--config "$EXPORT/kernel.config" --storage "$STORAGE" --root-fs "$ROOT_FS" --physical-only)
  for kind in "${INPUTS[@]}"; do profile_args+=(--input "$kind"); done
  for kind in "${GPUS[@]}"; do profile_args+=(--gpu "$kind"); done
  for symbol in "${NETWORK[@]}"; do profile_args+=(--network-driver "$symbol"); done
  for symbol in "${NET_VENDORS[@]}"; do profile_args+=(--only-net-vendor "$symbol"); done
  for symbol in "${DISABLED[@]}"; do profile_args+=(--require-disabled "$symbol"); done
  [[ -z $MODULE_ALLOWLIST ]] || profile_args+=(--module-allowlist "$MODULE_ALLOWLIST")
  [[ -z $HOST_KVM ]] || profile_args+=(--host-kvm "$HOST_KVM")
  [[ -z $WATCHDOG_DRIVER ]] || profile_args+=(--watchdog-driver "$WATCHDOG_DRIVER")
  (( ! REQUIRE_NFT_NAT )) || profile_args+=(--require-nft-nat)
  (( ! FIRMWARE_ZSTD_ONLY )) || profile_args+=(--firmware-zstd-only)
  (( ! PHYSICAL_VERITY_PROBE && ! PHYSICAL_VERITY_SERVICE_TRIAL && ! PHYSICAL_A_BOOTSTRAP )) ||
    profile_args+=(--verified-root-backing files)
  python3 "$REPO/scripts/verify-physical-kernel-config.py" "${profile_args[@]}"
fi
if [[ "$ROOT_FS" == ext4 ]]; then
  grep -qx 'CONFIG_EXT4_FS=y' "$EXPORT/kernel.config" || { echo 'ext4 root needs a built-in ext4 driver' >&2; exit 1; }
else
  for option in 'CONFIG_BTRFS_FS=y' 'CONFIG_BTRFS_FS_POSIX_ACL=y'; do
    grep -qx "$option" "$EXPORT/kernel.config" || { echo "Btrfs root needs $option" >&2; exit 1; }
  done
fi
if ((VERIFIED_ROOT_TRIAL || VERIFIED_ROOT_SERVICE_TRIAL || VERIFIED_ROOT_SERVICE_V2_TRIAL || PHYSICAL_VERITY_PROBE || PHYSICAL_VERITY_SERVICE_TRIAL || PHYSICAL_A_BOOTSTRAP)); then
  for option in 'CONFIG_DM_VERITY=y' 'CONFIG_DM_BUFIO=y' 'CONFIG_EXT4_FS=y' \
                'CONFIG_BLK_DEV_LOOP=y'; do
    grep -qx "$option" "$EXPORT/kernel.config" || {
      echo "Verified-root trial kernel lacks $option" >&2; exit 1
    }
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
cmdline="$(<"$EXPORT/boot.cmdline")"
[[ "$cmdline" =~ (^|[[:space:]])rd\.luks\.uuid=($uuid_pattern)([[:space:]]|$) ]] || {
  echo 'Kernel command line lacks a canonical LUKS UUID' >&2; exit 1
}
luks_uuid="${BASH_REMATCH[2]}"
[[ "$cmdline" =~ (^|[[:space:]])root=UUID=($uuid_pattern)([[:space:]]|$) ]] || {
  echo 'Kernel command line lacks a canonical root UUID' >&2; exit 1
}
root_uuid="${BASH_REMATCH[2]}"
if [[ $PROFILE == physical ]]; then
  [[ $luks_uuid == "$EXPECTED_LUKS_UUID" && $root_uuid == "$EXPECTED_ROOT_UUID" ]] || {
    echo 'Kernel command line targets different LUKS or root UUIDs than the independent physical inventory' >&2; exit 1
  }
fi
cmp -s "$EXPORT/boot.cmdline" <(sed -e "s/__LUKS_UUID__/$luks_uuid/g" \
  -e "s/__ROOT_UUID__/$root_uuid/g" \
  -e "s/rootflags=subvol=@ ro/rootflags=subvol=$ROOT_SUBVOL ro/" "$CMDLINE_TEMPLATE") || {
  echo 'Kernel command line differs from the reviewed template' >&2; exit 1
}
python3 "$REPO/scripts/verify-bzimage-config.py" \
  --kernel "$EXPORT/kernel" --config "$EXPORT/kernel.config" --uname "$EXPORT/uname"
if ((VERIFIED_ROOT_TRIAL || VERIFIED_ROOT_SERVICE_TRIAL || VERIFIED_ROOT_SERVICE_V2_TRIAL)); then
  trial_profile=full-v1
  (( ! VERIFIED_ROOT_SERVICE_TRIAL )) || trial_profile=service-v1
  (( ! VERIFIED_ROOT_SERVICE_V2_TRIAL )) || trial_profile=service-v2
  python3 "$REPO/scripts/verify-verified-root-initrd.py" \
    --initrd "$EXPORT/initramfs.img" --profile "$trial_profile" \
    --luks-uuid "$luks_uuid" --filesystem-uuid "$root_uuid"
fi
if [[ $PROFILE == physical ]]; then
  initrd_args=(--initrd "$EXPORT/initramfs.img" --sha256 "$INITRD_PIN" --root-fs "$ROOT_FS")
  if ((PHYSICAL_VERITY_PROBE || PHYSICAL_VERITY_SERVICE_TRIAL || PHYSICAL_A_BOOTSTRAP)); then
    initrd_args=(--initrd "$EXPORT/initramfs.img" --sha256 "$INITRD_PIN" --root-fs btrfs
      --verity-manifest "$VERITY_MANIFEST" --manifest-sha256 "$VERITY_MANIFEST_PIN"
      --release "$release" --slot "$VERITY_SLOT" --luks-uuid "$EXPECTED_LUKS_UUID"
      --store-uuid "$EXPECTED_ROOT_UUID" --image-uuid "$VERITY_IMAGE_UUID")
    (( ! PHYSICAL_VERITY_SERVICE_TRIAL )) || initrd_args+=(--verity-service-trial)
    (( ! PHYSICAL_A_BOOTSTRAP )) || initrd_args+=(--verity-service-a-bootstrap)
  fi
  python3 "$REPO/scripts/verify-physical-initrd.py" "${initrd_args[@]}"
fi
if ((VERIFIED_ROOT_SERVICE_V2_TRIAL)); then
  python3 "$REPO/scripts/audit-verified-root-host-b-trial.py" \
    --bundle "$ROOT_AUDIT_BUNDLE" --fuse2fs "$AUDIT_FUSE2FS" \
    --fsverity "$AUDIT_FSVERITY" --fsverity-library "$AUDIT_FSVERITY_LIBRARY"
fi
if ((PHYSICAL_VERITY_SERVICE_TRIAL)); then
  if ((PHYSICAL_WATCHDOG_B_TRIAL)); then
    physical_presign=$REPO/scripts/audit-physical-watchdog-b-host-presign.py
  elif ((PHYSICAL_FORCEOFF_B_TRIAL)); then
    physical_presign=$REPO/scripts/audit-physical-forceoff-b-host-presign.py
  else
    physical_presign=$REPO/scripts/audit-physical-verity-host-presign.py
  fi
  python3 -I "$physical_presign" --bundle "$PHYSICAL_AUDIT_BUNDLE" \
    --manifest "$VERITY_MANIFEST" --manifest-sha256 "$VERITY_MANIFEST_PIN" \
    --fuse2fs "$AUDIT_FUSE2FS" --fsverity "$AUDIT_FSVERITY" \
    --fsverity-library "$AUDIT_FSVERITY_LIBRARY"
fi
if ((PHYSICAL_A_BOOTSTRAP)); then
  if ((PHYSICAL_FORCEOFF_A_BOOTSTRAP)); then
    physical_a_presign=$REPO/scripts/audit-physical-forceoff-a-bootstrap-presign.py
  else
    physical_a_presign=$REPO/scripts/audit-physical-a-bootstrap-presign.py
  fi
  python3 -I "$physical_a_presign" \
    --bundle "$PHYSICAL_A_AUDIT_BUNDLE" --manifest "$VERITY_MANIFEST" \
    --manifest-sha256 "$VERITY_MANIFEST_PIN" --fsverity "$AUDIT_FSVERITY" \
    --fsverity-library "$AUDIT_FSVERITY_LIBRARY"
fi
selected_cmdline="$EXPORT/boot.cmdline"
rescue_args=()
physical_payload_args=()
[[ $PROFILE != physical ]] || physical_payload_args=(--kernel-sha256 "$KERNEL_PIN" --initrd-sha256 "$INITRD_PIN")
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
  --uname "$release" --output "$OUTPUT" "${rescue_args[@]}" "${physical_payload_args[@]}"
