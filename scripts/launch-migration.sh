#!/usr/bin/env bash
# Boot live Gentoo ISO with the finished baseline disk read-only as vda and a
# new encrypted destination disk as vdb. Do not run alongside the baseline VM.
set -euo pipefail
umask 077
REPO="$(cd "$(dirname "$0")/.." && pwd)"
RUNTIME="${GENTOO_MIGRATE_RUNTIME_DIR:-$REPO/qemu-run/migration}"
BASE_RUNTIME="${GENTOO_BASE_RUNTIME_DIR:-$REPO/qemu-run/validation-20261025}"
SOURCE="${GENTOO_MIGRATE_SOURCE:-$BASE_RUNTIME/gentoo-musl-llvm.qcow2}"
DEST="${GENTOO_SECURE_DISK_IMAGE:-$REPO/qemu-run/secureboot/gentoo-encrypted.qcow2}"
ISO="${GENTOO_ISO:-$REPO/install-amd64-minimal-20260531T160106Z.iso}"
KERNEL="${GENTOO_LIVE_KERNEL:-$BASE_RUNTIME/gentoo-kernel}"
INITRD="${GENTOO_LIVE_INITRD:-$BASE_RUNTIME/gentoo-initrd.igz}"
UEFI_CODE="${GENTOO_UEFI_CODE:-/usr/share/edk2/x64/OVMF_CODE.4m.fd}"
UEFI_VARS_TEMPLATE="${GENTOO_UEFI_VARS_TEMPLATE:-/usr/share/edk2/x64/OVMF_VARS.4m.fd}"
SSH_PORT="${GENTOO_SSH_PORT:-2226}"
CPUS="${GENTOO_CPUS:-2}"; MEMORY_MB="${GENTOO_MEMORY_MB:-16384}"
for file in "$SOURCE" "$DEST" "$ISO" "$KERNEL" "$INITRD" "$UEFI_CODE"; do
  [[ -s "$file" ]] || { echo "Missing migration VM input: $file" >&2; exit 1; }
done
[[ "$(readlink -f "$SOURCE")" != "$(readlink -f "$DEST")" ]] || { echo 'Source and destination images are identical' >&2; exit 1; }
[[ "$SSH_PORT" =~ ^[0-9]+$ && "$CPUS" =~ ^[0-9]+$ && "$MEMORY_MB" =~ ^[0-9]+$ ]] || {
  echo 'SSH port, CPU count, and memory must be integers' >&2; exit 2
}
[[ "$CPUS" =~ ^[12]$ ]] || { echo 'GENTOO_CPUS must be 1 or 2' >&2; exit 2; }
expected="${GENTOO_ISO_SHA256:-$(awk -v name="$(basename "$ISO")" '$2 == name {print $1}' "$REPO/config/inputs.sha256")}"
[[ "$expected" =~ ^[0-9a-f]{64}$ ]] && printf '%s  %s\n' "$expected" "$ISO" | sha256sum -c --status - || {
  echo 'Live ISO SHA-256 mismatch or missing pinned digest' >&2; exit 1
}
[[ -d "$BASE_RUNTIME" && -O "$BASE_RUNTIME" ]] || { echo 'Baseline runtime is missing or not owned by you' >&2; exit 1; }
chmod 700 "$BASE_RUNTIME"
exec 8>"$BASE_RUNTIME/vm.lock"
flock -n 8 || { echo 'The baseline VM runtime is locked' >&2; exit 1; }
mkdir -p "$RUNTIME"
[[ -O "$RUNTIME" ]] || { echo "Migration runtime is not owned by this user: $RUNTIME" >&2; exit 1; }
chmod 700 "$RUNTIME"
exec 9>"$RUNTIME/vm.lock"
flock -n 9 || { echo "Another migration VM is using $RUNTIME" >&2; exit 1; }
command -v fuser >/dev/null || { echo 'fuser is required to check for an already open VM disk' >&2; exit 1; }
if fuser -s "$SOURCE" || fuser -s "$DEST"; then
  echo 'Source or destination image is in use by another process' >&2; exit 1
fi
[[ -s "$RUNTIME/OVMF_VARS.fd" ]] || cp "$UEFI_VARS_TEMPLATE" "$RUNTIME/OVMF_VARS.fd"
for file in "$SOURCE" "$DEST" "$RUNTIME/OVMF_VARS.fd"; do
  [[ -f "$file" && ! -L "$file" && -O "$file" ]] || {
    echo "Migration VM state must be a regular file owned by you, without a symlink: $file" >&2; exit 1
  }
  chmod 600 "$file"
done
SHARE="$(mktemp -d "$RUNTIME/hostshare.XXXXXXXX")"
qemu_pid=''
cleanup_share() {
  if [[ -n "$qemu_pid" ]] && kill -0 "$qemu_pid" 2>/dev/null; then
    wait "$qemu_pid" || true
  fi
  rm -rf -- "$SHARE"
}
trap cleanup_share EXIT
mkdir -p "$SHARE/scripts" "$SHARE/config/hardware" "$SHARE/config/openrc" "$SHARE/config/etc-portage"
cp "$REPO/scripts/migrate-to-luks.sh" "$SHARE/scripts/"
cp "$REPO/scripts/audit-source-selinux-labels.py" "$SHARE/scripts/"
cp "$REPO/scripts/verify-bzimage-config.py" "$SHARE/scripts/"
cp "$REPO/scripts/enable-live-ssh.sh" "$SHARE/scripts/"
cp "$REPO/scripts/build-secure-initrd.sh" "$REPO/scripts/install-signed-uki.sh" "$SHARE/scripts/"
cp "$REPO/scripts/stage-versioned-kernel.sh" "$SHARE/scripts/"
cp "$REPO/scripts/verify-module-signatures.py" "$SHARE/scripts/"
cp "$REPO/config/hardware/physical-amd-r8169-modules.paths" "$SHARE/config/hardware/"
cp "$REPO/config/openrc/gentooshit-btrfs-swap" "$SHARE/config/openrc/"
cp "$REPO/config/etc-portage/bashrc" "$SHARE/config/etc-portage/"
cp "$REPO/scripts/verify-secure-guest.sh" "$SHARE/scripts/"
cp "$REPO/scripts/verify-home-boundary.sh" "$SHARE/scripts/"
cp "$REPO/scripts/emerge-without-home.sh" "$SHARE/scripts/"
cp "$REPO/config/secure-boot.cmdline.template" "$SHARE/config/"
cp "$REPO/config/secure-boot-btrfs.cmdline.template" "$SHARE/config/"
[[ -s "$BASE_RUNTIME/authorized_keys" ]] || { echo 'Missing baseline public key for live SSH' >&2; exit 1; }
cp "$BASE_RUNTIME/authorized_keys" "$SHARE/authorized_keys"
if [[ "$ISO" =~ ([0-9]{8})T[0-9]{6}Z\.iso$ ]]; then
  LIVE_LABEL="${GENTOO_LIVE_LABEL:-Gentoo-amd64-${BASH_REMATCH[1]}}"
else
  [[ -n "${GENTOO_LIVE_LABEL:-}" ]] || { echo 'Set GENTOO_LIVE_LABEL for this ISO' >&2; exit 2; }
  LIVE_LABEL="$GENTOO_LIVE_LABEL"
fi
LIVE_CMDLINE="dokeymap root=live:CDLABEL=$LIVE_LABEL rd.live.dir=/ rd.live.squashimg=image.squashfs cdroot console=ttyS0,115200"
"$REPO/scripts/run-limited-vm.py" --memory-mb "$MEMORY_MB" --vcpus "$CPUS" -- qemu-system-x86_64 \
  -name gentoo-luks-migration -enable-kvm -cpu host -smp "$CPUS" -m "$MEMORY_MB" \
  -machine q35 -drive "if=pflash,format=raw,readonly=on,file=$UEFI_CODE" \
  -drive "if=pflash,format=raw,file=$RUNTIME/OVMF_VARS.fd" \
  -drive "if=none,id=sourcedisk,format=qcow2,readonly=on,file=$SOURCE" \
  -device virtio-blk-pci,drive=sourcedisk,disable-legacy=on \
  -drive "if=none,id=targetdisk,format=qcow2,file=$DEST,cache=writeback" \
  -device virtio-blk-pci,drive=targetdisk,disable-legacy=on \
  -cdrom "$ISO" -kernel "$KERNEL" -initrd "$INITRD" -append "$LIVE_CMDLINE" \
  -netdev "user,id=net0,hostfwd=tcp:127.0.0.1:$SSH_PORT-:22" \
  -device virtio-net-pci,netdev=net0,disable-legacy=on \
  -object rng-random,id=rng0,filename=/dev/urandom -device virtio-rng-pci,rng=rng0,disable-legacy=on \
  -vga none -device virtio-vga \
  -virtfs "local,path=$SHARE,mount_tag=hostshare,security_model=mapped-xattr,readonly=on" \
  -display none -serial "unix:$RUNTIME/serial.sock,server,nowait" \
  -qmp "unix:$RUNTIME/qmp.sock,server,nowait" -rtc base=utc &
qemu_pid=$!
wait "$qemu_pid"
