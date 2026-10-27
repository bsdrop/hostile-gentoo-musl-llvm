#!/usr/bin/env bash
# Boot the encrypted UKI disk with OVMF Secure Boot and only our enrolled keys.
set -euo pipefail
umask 077
REPO="$(cd "$(dirname "$0")/.." && pwd)"
RUNTIME="${GENTOO_SECURE_RUNTIME_DIR:-$REPO/qemu-run/secureboot}"
DISK_IMAGE="${GENTOO_SECURE_DISK_IMAGE:-$RUNTIME/gentoo-encrypted.qcow2}"
BASE_RUNTIME="${GENTOO_BASE_RUNTIME_DIR:-$REPO/qemu-run/validation-20261025}"
BASE_DISK="${GENTOO_BASE_DISK_IMAGE:-$BASE_RUNTIME/gentoo-musl-llvm.qcow2}"
UEFI_CODE="${GENTOO_SECURE_UEFI_CODE:-/usr/share/edk2/x64/OVMF_CODE.secboot.4m.fd}"
UEFI_VARS="${GENTOO_SECURE_VARS:-$RUNTIME/OVMF_VARS.fd}"
SSH_PORT="${GENTOO_SSH_PORT:-2227}"
CPUS="${GENTOO_CPUS:-2}"
MEMORY_MB="${GENTOO_MEMORY_MB:-16384}"
DISPLAY_BACKEND="${GENTOO_DISPLAY:-none}"
AUDIO_BACKEND="${GENTOO_AUDIO_BACKEND:-none}"
[[ -d "$RUNTIME" && -O "$RUNTIME" ]] || { echo "Private runtime is missing: $RUNTIME" >&2; exit 1; }
if [[ -e "$BASE_DISK" && "$(readlink -f "$BASE_DISK")" == "$(readlink -f "$DISK_IMAGE")" ]]; then
  echo 'Encrypted and plaintext image paths resolve to the same file' >&2; exit 1
fi
chmod 700 "$RUNTIME"
exec 9>"$RUNTIME/vm.lock"
flock -n 9 || { echo "Another VM is using $RUNTIME" >&2; exit 1; }
command -v fuser >/dev/null || { echo 'fuser is required to check for an already open VM disk' >&2; exit 1; }
if [[ -f "$BASE_DISK" ]] && fuser -s "$BASE_DISK"; then
  echo 'The plaintext source disk is in use; shut it down before secure boot' >&2; exit 1
fi
if [[ -d "$BASE_RUNTIME" ]]; then
  [[ -O "$BASE_RUNTIME" && "$BASE_RUNTIME" != "$RUNTIME" ]] || {
    echo 'Baseline runtime must be separately owned by you' >&2; exit 1
  }
  chmod 700 "$BASE_RUNTIME"
  exec 8>"$BASE_RUNTIME/vm.lock"
  flock -n 8 || { echo 'The plaintext source VM is locked' >&2; exit 1; }
fi
for file in "$DISK_IMAGE" "$UEFI_CODE" "$UEFI_VARS"; do
  [[ -s "$file" ]] || { echo "Missing secure VM input: $file" >&2; exit 1; }
done
if fuser -s "$DISK_IMAGE"; then
  echo 'Encrypted VM disk is already in use; refusing a second boot' >&2; exit 1
fi
for file in "$DISK_IMAGE" "$UEFI_VARS"; do
  [[ -f "$file" && ! -L "$file" && -O "$file" ]] || {
    echo "Secure VM state must be a regular file owned by you, without a symlink: $file" >&2; exit 1
  }
  chmod 600 "$file"
done
"$REPO/scripts/verify-secureboot-vars.sh" "$UEFI_VARS"
[[ "$SSH_PORT" =~ ^[0-9]+$ && "$CPUS" =~ ^[0-9]+$ && "$MEMORY_MB" =~ ^[0-9]+$ ]] || {
  echo 'SSH port, CPU count, and memory must be integers' >&2; exit 2
}
[[ "$CPUS" =~ ^[12]$ ]] || { echo 'GENTOO_CPUS must be 1 or 2' >&2; exit 2; }
[[ "$DISPLAY_BACKEND" =~ ^(none|gtk|sdl)$ ]] || { echo 'GENTOO_DISPLAY must be none, gtk, or sdl' >&2; exit 2; }
[[ "$AUDIO_BACKEND" =~ ^(none|pipewire|alsa)$ ]] || { echo 'GENTOO_AUDIO_BACKEND must be none, pipewire, or alsa' >&2; exit 2; }
exec "$REPO/scripts/run-limited-vm.py" --memory-mb "$MEMORY_MB" --vcpus "$CPUS" -- qemu-system-x86_64 \
  -name gentoo-musl-llvm-encrypted -enable-kvm -cpu host -smp "$CPUS" -m "$MEMORY_MB" \
  -machine q35,smm=on -global driver=cfi.pflash01,property=secure,value=on \
  -drive "if=pflash,format=raw,readonly=on,file=$UEFI_CODE" \
  -drive "if=pflash,format=raw,file=$UEFI_VARS" \
  -drive "if=none,id=guestdisk,format=qcow2,file=$DISK_IMAGE,cache=writeback" \
  -device virtio-blk-pci,drive=guestdisk,disable-legacy=on,addr=0x7 \
  -netdev "user,id=net0,hostfwd=tcp:127.0.0.1:$SSH_PORT-:22" \
  -device virtio-net-pci,netdev=net0,disable-legacy=on \
  -object rng-random,id=rng0,filename=/dev/urandom -device virtio-rng-pci,rng=rng0,disable-legacy=on \
  -vga none -device virtio-vga -device virtio-keyboard-pci -device virtio-tablet-pci \
  -audiodev "$AUDIO_BACKEND,id=audio0" \
  -device ich9-intel-hda,id=sound0 -device hda-duplex,bus=sound0.0,audiodev=audio0 \
  -display "$DISPLAY_BACKEND" \
  -serial "unix:$RUNTIME/serial.sock,server,nowait" \
  -qmp "unix:$RUNTIME/qmp.sock,server,nowait" -rtc base=utc
