#!/usr/bin/env bash
# Boot the live ISO with a serial console and a minimal read-only 9p input share.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
RUNTIME="${GENTOO_RUNTIME_DIR:-$REPO/qemu-run}"
ISO="${GENTOO_ISO:-$REPO/install-amd64-minimal-20260531T160106Z.iso}"
STAGE3_HOST="${GENTOO_STAGE3:-$REPO/stage3-amd64-musl-llvm-openrc-20260614T170130Z.tar.xz}"
DISK_IMAGE="${GENTOO_DISK_IMAGE:-$RUNTIME/gentoo-musl-llvm.qcow2}"
UEFI_CODE="${GENTOO_UEFI_CODE:-/usr/share/edk2/x64/OVMF_CODE.4m.fd}"
UEFI_VARS_TEMPLATE="${GENTOO_UEFI_VARS_TEMPLATE:-/usr/share/edk2/x64/OVMF_VARS.4m.fd}"
SSH_PORT="${GENTOO_SSH_PORT:-2224}"
CPUS="${GENTOO_CPUS:-2}"
MEMORY_MB="${GENTOO_MEMORY_MB:-16384}"
DISPLAY_BACKEND="${GENTOO_DISPLAY:-none}"

umask 077
mkdir -p "$RUNTIME"
[[ -O "$RUNTIME" ]] || { echo "Runtime directory is not owned by this user: $RUNTIME" >&2; exit 1; }
chmod 700 "$RUNTIME"
exec 9>"$RUNTIME/vm.lock"
flock -n 9 || { echo "Another VM is using $RUNTIME" >&2; exit 1; }
for file in "$ISO" "$STAGE3_HOST" "$DISK_IMAGE" "$UEFI_CODE" "$RUNTIME/gentoo-kernel" "$RUNTIME/gentoo-initrd.igz"; do
  [[ -f "$file" ]] || { echo "Missing VM input: $file" >&2; exit 1; }
done
command -v fuser >/dev/null || { echo 'fuser is required to check for an already open VM disk' >&2; exit 1; }
if fuser -s "$DISK_IMAGE"; then
  echo 'VM disk is already in use; refusing a second boot' >&2; exit 1
fi
verify_media() {
  local file="$1" override="$2" expected
  expected="${override:-$(awk -v name="$(basename "$file")" '$2 == name {print $1}' "$REPO/config/inputs.sha256")}"
  [[ "$expected" =~ ^[0-9a-fA-F]{64}$ ]] || {
    echo "No pinned SHA-256 for $file; set GENTOO_ISO_SHA256 or GENTOO_STAGE3_SHA256" >&2; exit 1
  }
  printf '%s  %s\n' "$expected" "$file" | sha256sum -c --status - || {
    echo "SHA-256 mismatch: $file" >&2; exit 1
  }
}
verify_media "$ISO" "${GENTOO_ISO_SHA256:-}"
verify_media "$STAGE3_HOST" "${GENTOO_STAGE3_SHA256:-}"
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
if [[ "$ISO" =~ ([0-9]{8})T[0-9]{6}Z\.iso$ ]]; then
  LIVE_LABEL="${GENTOO_LIVE_LABEL:-Gentoo-amd64-${BASH_REMATCH[1]}}"
else
  [[ -n "${GENTOO_LIVE_LABEL:-}" ]] || { echo 'Set GENTOO_LIVE_LABEL for this ISO' >&2; exit 2; }
  LIVE_LABEL="$GENTOO_LIVE_LABEL"
fi
LIVE_CMDLINE="dokeymap root=live:CDLABEL=$LIVE_LABEL rd.live.dir=/ rd.live.squashimg=image.squashfs cdroot console=ttyS0,115200"

# Only these inputs are visible inside the guest. Never export the repository or
# runtime directory: they may contain host credentials or unrelated files.
SHARE_DIR="$(mktemp -d "$RUNTIME/hostshare.XXXXXXXX")"
qemu_pid=''
cleanup_share() {
  # If the launcher shell is interrupted but QEMU survives, keep its 9p root
  # alive until QEMU exits. Removing it early strands the running installer.
  if [[ -n "$qemu_pid" ]] && kill -0 "$qemu_pid" 2>/dev/null; then
    wait "$qemu_pid" || true
  fi
  rm -rf -- "$SHARE_DIR"
}
trap cleanup_share EXIT
mkdir -p "$SHARE_DIR/config" "$SHARE_DIR/scripts"
cp -a "$REPO/config/etc-portage" "$REPO/config/selinux" \
   "$REPO/config/firewall" "$REPO/config/modprobe.d" "$SHARE_DIR/config/"
cp "$REPO/config/make.conf" "$REPO/config/kernel-base.fragment" \
   "$REPO/config/kernel-hardened.fragment" "$REPO/config/kernel-enforcing.fragment" \
   "$REPO/config/kernel-crypt.fragment" \
   "$REPO/config/sysctl-hardening.conf" \
   "$REPO/config/tmpfiles-home.conf" \
   "$REPO/config/tmpfiles-user-runtime.conf.in" "$REPO/config/sway.conf" \
   "$REPO/config/security-sweep.sh" "$REPO/config/inputs.sha256" "$SHARE_DIR/config/"
cp "$REPO/scripts/install.sh" "$REPO/scripts/check-install-resume-selinux.sh" \
   "$REPO/scripts/verify-guest.sh" \
   "$REPO/scripts/verify-home-boundary.sh" \
   "$REPO/scripts/verify-vm-firewall.sh" "$REPO/scripts/prune-openrc-surface.sh" \
   "$REPO/scripts/start-desktop.sh" "$REPO/scripts/prepare-luks-source.sh" \
   "$REPO/scripts/verify-module-signatures.py" \
   "$REPO/scripts/reconcile-installed-selinux-labels.sh" \
   "$REPO/scripts/reconcile-pam.sh" "$SHARE_DIR/scripts/"
cp --reflink=auto "$STAGE3_HOST" "$SHARE_DIR/$(basename "$STAGE3_HOST")"
if [[ -f "$RUNTIME/authorized_keys" ]]; then
  cp "$RUNTIME/authorized_keys" "$SHARE_DIR/authorized_keys"
fi

"$REPO/scripts/run-limited-vm.py" --memory-mb "$MEMORY_MB" --vcpus "$CPUS" -- qemu-system-x86_64 \
  -name gentoo-musl-llvm-live \
  -enable-kvm -cpu host -smp "$CPUS" -m "$MEMORY_MB" \
  -machine q35 \
  -drive "if=pflash,format=raw,readonly=on,file=$UEFI_CODE" \
  -drive "if=pflash,format=raw,file=$RUNTIME/OVMF_VARS.fd" \
  -drive "if=none,id=guestdisk,format=qcow2,file=$DISK_IMAGE,cache=writeback" \
  -device virtio-blk-pci,drive=guestdisk,disable-legacy=on,addr=0x7 \
  -cdrom "$ISO" \
  -kernel "$RUNTIME/gentoo-kernel" \
  -initrd "$RUNTIME/gentoo-initrd.igz" \
  -append "$LIVE_CMDLINE" \
  -netdev "user,id=net0,hostfwd=tcp:127.0.0.1:$SSH_PORT-:22" \
  -device virtio-net-pci,netdev=net0,disable-legacy=on \
  -object rng-random,id=rng0,filename=/dev/urandom -device virtio-rng-pci,rng=rng0,disable-legacy=on \
  -vga none -device virtio-vga \
  -device virtio-keyboard-pci -device virtio-tablet-pci \
  -virtfs "local,path=$SHARE_DIR,mount_tag=hostshare,security_model=mapped-xattr,readonly=on" \
  -display "$DISPLAY_BACKEND" \
  -serial "unix:$RUNTIME/serial.sock,server,nowait" \
  -qmp "unix:$RUNTIME/qmp.sock,server,nowait" \
  -rtc base=utc &
qemu_pid=$!
wait "$qemu_pid"
