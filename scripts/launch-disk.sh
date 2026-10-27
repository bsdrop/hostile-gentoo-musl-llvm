#!/usr/bin/env bash
# Boot the installed system from its qcow2 disk through OVMF and GRUB.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
RUNTIME="${GENTOO_RUNTIME_DIR:-$REPO/qemu-run}"
DISK_IMAGE="${GENTOO_DISK_IMAGE:-$RUNTIME/gentoo-musl-llvm.qcow2}"
UEFI_CODE="${GENTOO_UEFI_CODE:-/usr/share/edk2/x64/OVMF_CODE.4m.fd}"
UEFI_VARS_TEMPLATE="${GENTOO_UEFI_VARS_TEMPLATE:-/usr/share/edk2/x64/OVMF_VARS.4m.fd}"
SSH_PORT="${GENTOO_SSH_PORT:-2224}"
CPUS="${GENTOO_CPUS:-2}"
MEMORY_MB="${GENTOO_MEMORY_MB:-16384}"
DISPLAY_BACKEND="${GENTOO_DISPLAY:-none}"
AUDIO_BACKEND="${GENTOO_AUDIO_BACKEND:-none}"

umask 077
mkdir -p "$RUNTIME"
[[ -O "$RUNTIME" ]] || { echo "Runtime directory is not owned by this user: $RUNTIME" >&2; exit 1; }
chmod 700 "$RUNTIME"
exec 9>"$RUNTIME/vm.lock"
flock -n 9 || { echo "Another VM is using $RUNTIME" >&2; exit 1; }
for file in "$DISK_IMAGE" "$UEFI_CODE"; do
  [[ -f "$file" ]] || { echo "Missing VM input: $file" >&2; exit 1; }
done
command -v fuser >/dev/null || { echo 'fuser is required to check for an already open VM disk' >&2; exit 1; }
if fuser -s "$DISK_IMAGE"; then
  echo 'VM disk is already in use; refusing a second boot' >&2; exit 1
fi
[[ -f "$RUNTIME/OVMF_VARS.fd" ]] || cp "$UEFI_VARS_TEMPLATE" "$RUNTIME/OVMF_VARS.fd"
for file in "$DISK_IMAGE" "$RUNTIME/OVMF_VARS.fd"; do
  [[ -f "$file" && ! -L "$file" && -O "$file" ]] || {
    echo "VM state must be a regular file owned by you, without a symlink: $file" >&2; exit 1
  }
  chmod 600 "$file"
done
[[ "$SSH_PORT" =~ ^[0-9]+$ && "$CPUS" =~ ^[0-9]+$ && "$MEMORY_MB" =~ ^[0-9]+$ ]] || {
  echo 'SSH port, CPU count, and memory must be integers' >&2; exit 2;
}
[[ "$CPUS" =~ ^[12]$ ]] || { echo 'GENTOO_CPUS must be 1 or 2' >&2; exit 2; }
[[ "$DISPLAY_BACKEND" =~ ^(none|gtk|sdl)$ ]] || { echo 'GENTOO_DISPLAY must be none, gtk, or sdl' >&2; exit 2; }
[[ "$AUDIO_BACKEND" =~ ^(none|pipewire|alsa)$ ]] || { echo 'GENTOO_AUDIO_BACKEND must be none, pipewire, or alsa' >&2; exit 2; }
exec "$REPO/scripts/run-limited-vm.py" --memory-mb "$MEMORY_MB" --vcpus "$CPUS" -- qemu-system-x86_64 \
  -name gentoo-musl-llvm-installed \
  -enable-kvm -cpu host -smp "$CPUS" -m "$MEMORY_MB" \
  -machine q35 \
  -drive "if=pflash,format=raw,readonly=on,file=$UEFI_CODE" \
  -drive "if=pflash,format=raw,file=$RUNTIME/OVMF_VARS.fd" \
  -drive "if=none,id=guestdisk,format=qcow2,file=$DISK_IMAGE,cache=writeback" \
  -device virtio-blk-pci,drive=guestdisk,disable-legacy=on,addr=0x7 \
  -netdev "user,id=net0,hostfwd=tcp:127.0.0.1:$SSH_PORT-:22" \
  -device virtio-net-pci,netdev=net0,disable-legacy=on \
  -object rng-random,id=rng0,filename=/dev/urandom -device virtio-rng-pci,rng=rng0,disable-legacy=on \
  -vga none -device virtio-vga \
  -device virtio-keyboard-pci -device virtio-tablet-pci \
  -audiodev "$AUDIO_BACKEND,id=audio0" \
  -device ich9-intel-hda,id=sound0 -device hda-duplex,bus=sound0.0,audiodev=audio0 \
  -display "$DISPLAY_BACKEND" \
  -serial "unix:$RUNTIME/serial.sock,server,nowait" \
  -qmp "unix:$RUNTIME/qmp.sock,server,nowait" \
  -rtc base=utc
