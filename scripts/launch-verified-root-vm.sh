#!/usr/bin/env bash
# Boot an isolated raw A/B VM with the project's own Secure Boot keys.
set -euo pipefail
umask 077
REPO="$(cd "$(dirname "$0")/.." && pwd)"
RUNTIME=${GENTOO_VERIFIED_VM_RUNTIME_DIR:-}
DISK_IMAGE=${GENTOO_VERIFIED_VM_ROOT_IMAGE:-}
ESP_IMAGE=${GENTOO_VERIFIED_VM_ESP_IMAGE:-}
ESP_SHA256=${GENTOO_VERIFIED_VM_ESP_SHA256:-}
LUKS_UUID=${GENTOO_VERIFIED_VM_LUKS_UUID:-}
OVMF_CODE=${GENTOO_SECURE_UEFI_CODE:-/usr/share/edk2/x64/OVMF_CODE.secboot.4m.fd}
OVMF_SHA256=${GENTOO_VERIFIED_VM_OVMF_SHA256:-}
SSH_PORT=${GENTOO_SSH_PORT:-2250}
CPUS=${GENTOO_CPUS:-1}
MEMORY_MB=${GENTOO_MEMORY_MB:-4096}

[[ -n $RUNTIME && -n $DISK_IMAGE && -n $ESP_IMAGE &&
   $ESP_SHA256 =~ ^[0-9a-f]{64}$ && $OVMF_SHA256 =~ ^[0-9a-f]{64}$ &&
   $LUKS_UUID =~ ^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$ ]] || {
  echo 'Set private runtime, raw root/ESP, independent ESP/OVMF SHA-256 pins and LUKS UUID' >&2; exit 2
}
[[ $SSH_PORT =~ ^[0-9]+$ && $MEMORY_MB =~ ^[0-9]+$ ]] &&
  ((10#$SSH_PORT >= 1024 && 10#$SSH_PORT <= 65535)) || {
  echo 'SSH port or guest memory is invalid' >&2; exit 2
}
[[ "$CPUS" =~ ^[12]$ ]] || { echo 'Guest vCPU count must be one or two' >&2; exit 2; }
for path in "$RUNTIME" "$DISK_IMAGE" "$ESP_IMAGE" "$OVMF_CODE"; do
  [[ $path != *,* && $path != *$'\n'* ]] || {
    echo 'VM input paths cannot contain QEMU option delimiters' >&2; exit 2
  }
done
[[ -d $RUNTIME && ! -L $RUNTIME && -O $RUNTIME &&
   $(stat -c %a "$RUNTIME") == 700 ]] || {
  echo 'VM runtime must be an owned private 0700 directory' >&2; exit 1
}
RUNTIME=$(readlink -f -- "$RUNTIME")
VARS=$RUNTIME/OVMF_VARS.fd
for path in "$DISK_IMAGE" "$ESP_IMAGE" "$VARS"; do
  [[ -f $path && ! -L $path && -O $path &&
     $(stat -c %a "$path") == 600 && $(stat -c %h "$path") == 1 ]] || {
    echo "VM input must be an unlinked, owned 0600 regular file: $path" >&2; exit 1
  }
  if fuser -s "$path"; then
    echo "VM input is already open: $path" >&2; exit 1
  fi
done
[[ $(stat -c %s "$DISK_IMAGE") == 68719476736 &&
   $(stat -c %s "$ESP_IMAGE") == 268435456 &&
   $(stat -c '%d:%i' "$DISK_IMAGE") != $(stat -c '%d:%i' "$ESP_IMAGE") ]] || {
  echo 'This VM trial requires a distinct 64 GiB LUKS disk and 256 MiB GPT ESP' >&2; exit 1
}
for path in "$RUNTIME" "$DISK_IMAGE" "$ESP_IMAGE"; do
  read -r source filesystem < <(findmnt -nr -T "$path" -o SOURCE,FSTYPE)
  source=${source%%\[*}
  [[ $filesystem == btrfs && $source == /dev/mapper/* &&
     $(lsblk -dno TYPE -- "$source") == crypt ]] || {
    echo "VM runtime and raw images must be on encrypted host Btrfs: $path" >&2; exit 1
  }
done
[[ -f $OVMF_CODE && ! -L $OVMF_CODE && -s $OVMF_CODE ]] || {
  echo 'Secure Boot OVMF code must be a nonempty regular file' >&2; exit 1
}
actual_ovmf=$(sha256sum "$OVMF_CODE" | cut -d' ' -f1)
[[ $actual_ovmf == "$OVMF_SHA256" ]] || {
  echo "OVMF code SHA-256 differs from its independent pin: $actual_ovmf" >&2; exit 1
}
actual_esp=$(sha256sum "$ESP_IMAGE" | cut -d' ' -f1)
[[ $actual_esp == "$ESP_SHA256" ]] || {
  echo "ESP image SHA-256 differs from its independent pin: $actual_esp" >&2; exit 1
}
actual_luks=$(cryptsetup luksUUID "$DISK_IMAGE")
[[ $actual_luks == "$LUKS_UUID" ]] || {
  echo "LUKS UUID differs from its independent pin: $actual_luks" >&2; exit 1
}
[[ ! -e $RUNTIME/serial.sock && ! -L $RUNTIME/serial.sock &&
   ! -e $RUNTIME/qmp.sock && ! -L $RUNTIME/qmp.sock ]] || {
  echo 'VM runtime has existing serial or QMP sockets' >&2; exit 1
}
command -v qemu-system-x86_64 >/dev/null && command -v fuser >/dev/null || {
  echo 'QEMU and fuser are required' >&2; exit 1
}
exec 9>"$RUNTIME/vm.lock"
flock -n 9 || { echo 'Another VM is using this runtime' >&2; exit 1; }
"$REPO/scripts/verify-secureboot-vars.sh" "$VARS"
DISK_IMAGE=$(readlink -f -- "$DISK_IMAGE")
ESP_IMAGE=$(readlink -f -- "$ESP_IMAGE")
OVMF_CODE=$(readlink -f -- "$OVMF_CODE")
exec "$REPO/scripts/run-limited-vm.py" --memory-mb "$MEMORY_MB" --vcpus "$CPUS" -- qemu-system-x86_64 \
  -name gentoo-verified-ab-trial -enable-kvm -cpu host -smp "$CPUS" -m "$MEMORY_MB" \
  -machine q35,smm=on -global driver=cfi.pflash01,property=secure,value=on \
  -drive "if=pflash,format=raw,readonly=on,file=$OVMF_CODE" \
  -drive "if=pflash,format=raw,file=$VARS" \
  -drive "if=none,id=guestdisk,format=raw,file=$DISK_IMAGE,cache=writeback" \
  -device virtio-blk-pci,drive=guestdisk,disable-legacy=on,addr=0x7 \
  -drive "if=none,id=esp,format=raw,file=$ESP_IMAGE,cache=writeback" \
  -device virtio-blk-pci,drive=esp,disable-legacy=on,addr=0x8 \
  -netdev "user,id=net0,hostfwd=tcp:127.0.0.1:$SSH_PORT-:22" \
  -device virtio-net-pci,netdev=net0,disable-legacy=on \
  -object rng-random,id=rng0,filename=/dev/urandom \
  -device virtio-rng-pci,rng=rng0,disable-legacy=on \
  -vga none -device virtio-vga -device virtio-keyboard-pci \
  -display none -serial "unix:$RUNTIME/serial.sock,server,nowait" \
  -qmp "unix:$RUNTIME/qmp.sock,server,nowait" -rtc base=utc
