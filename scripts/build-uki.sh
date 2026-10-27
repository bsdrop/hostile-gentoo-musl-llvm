#!/usr/bin/env bash
# Build a self-contained, db-signed UKI on the trusted host, outside the guest.
set -euo pipefail
umask 077
REPO="$(cd "$(dirname "$0")/.." && pwd)"
source "$(dirname "$0")/secure-tool-env.sh"
usage() { echo "Usage: $0 --kernel FILE --initrd FILE --cmdline FILE --os-release FILE --uname RELEASE --output FILE [--rescue-pre-mount] [--kernel-sha256 HASH] [--initrd-sha256 HASH]" >&2; }
kernel=''; initrd=''; cmdline=''; osrel=''; uname=''; output='' rescue_pre_mount=0 kernel_pin='' initrd_pin=''
while (($#)); do
  case "$1" in
    --kernel) kernel="$2"; shift 2;;
    --initrd) initrd="$2"; shift 2;;
    --cmdline) cmdline="$2"; shift 2;;
    --os-release) osrel="$2"; shift 2;;
    --uname) uname="$2"; shift 2;;
    --output) output="$2"; shift 2;;
    --rescue-pre-mount) rescue_pre_mount=1; shift;;
    --kernel-sha256) [[ $# -ge 2 ]] || { usage; exit 2; }; kernel_pin="$2"; shift 2;;
    --initrd-sha256) [[ $# -ge 2 ]] || { usage; exit 2; }; initrd_pin="$2"; shift 2;;
    *) usage; exit 2;;
  esac
done
[[ -n "$kernel" && -n "$initrd" && -n "$cmdline" && -n "$osrel" && -n "$uname" && -n "$output" ]] || { usage; exit 2; }
for file in "$kernel" "$initrd" "$cmdline" "$osrel"; do
  [[ -s "$file" ]] || { echo "Missing or empty UKI input: $file" >&2; exit 1; }
done
[[ ! -e "$output" && ! -L "$output" ]] || { echo "Refusing to replace existing UKI: $output" >&2; exit 1; }
[[ -d "$(dirname "$output")" && -O "$(dirname "$output")" ]] || { echo 'Output directory must exist and be owned by you' >&2; exit 1; }
[[ "$uname" =~ ^[A-Za-z0-9._+-]+$ ]] || { echo 'Malformed kernel release' >&2; exit 1; }
[[ -z $kernel_pin || $kernel_pin =~ ^[0-9a-f]{64}$ ]] || {
  echo 'Kernel SHA-256 pin must be 64 lowercase hex digits' >&2; exit 2
}
[[ -z $initrd_pin || $initrd_pin =~ ^[0-9a-f]{64}$ ]] || {
  echo 'Initrd SHA-256 pin must be 64 lowercase hex digits' >&2; exit 2
}
if grep -Eq '(^|[[:space:]])(selinux=0|enforcing=0|init=[^[:space:]]+)([[:space:]]|$)' "$cmdline"; then
  echo 'Refusing a UKI with an obvious SELinux/init bypass' >&2; exit 1
fi
if ((rescue_pre_mount)); then
  # A signed rescue shell is intentionally separate from the installed UKI.
  # Permit one reviewed Dracut stop point and no other rd.break variant.
  [[ $(grep -oE '(^|[[:space:]])rd\.break(=[^[:space:]]*)?([[:space:]]|$)' "$cmdline" | wc -l) -eq 1 &&
     $(<"$cmdline") == *' rd.break=pre-mount' ]] || {
    echo 'Rescue UKI requires exactly one trailing rd.break=pre-mount' >&2; exit 1
  }
else
  if grep -Eq '(^|[[:space:]])rd\.break(=[^[:space:]]*)?([[:space:]]|$)' "$cmdline"; then
    echo 'Normal UKIs must not contain rd.break' >&2; exit 1
  fi
fi
KEY_DIR="${GENTOO_KEY_DIR:-${XDG_STATE_HOME:-$HOME/.local/state}/gentooshit-secureboot}"
STUB="${GENTOO_UKI_STUB:-/usr/lib/systemd/boot/efi/linuxx64.efi.stub}"
case "$(readlink -m -- "$KEY_DIR")" in
  "$REPO"|"$REPO"/*) echo 'Refusing a Secure Boot signing key inside the repository' >&2; exit 1;;
esac
[[ -d "$KEY_DIR" && ! -L "$KEY_DIR" && -O "$KEY_DIR" &&
   "$(stat -c %a "$KEY_DIR")" == 700 &&
   -f "$KEY_DIR/db.key" && ! -L "$KEY_DIR/db.key" && -O "$KEY_DIR/db.key" &&
   "$(stat -c %a "$KEY_DIR/db.key")" == 600 &&
   -f "$KEY_DIR/db.crt" && ! -L "$KEY_DIR/db.crt" && -O "$KEY_DIR/db.crt" &&
   "$(stat -c %a "$KEY_DIR/db.crt")" == 600 && -s "$STUB" ]] || {
  echo 'Missing or unprotected db signing key, certificate, or EFI stub' >&2; exit 1
}
openssl x509 -in "$KEY_DIR/db.crt" -checkend 0 -noout >/dev/null || {
  echo 'db signing certificate expired' >&2; exit 1
}
key_public="$(openssl pkey -in "$KEY_DIR/db.key" -pubout -outform DER 2>/dev/null | sha256sum | cut -d' ' -f1)"
cert_public="$(openssl x509 -in "$KEY_DIR/db.crt" -pubkey -noout | openssl pkey -pubin -outform DER 2>/dev/null | sha256sum | cut -d' ' -f1)"
[[ -n "$key_public" && "$key_public" == "$cert_public" ]] || {
  echo 'db signing key and certificate do not match' >&2; exit 1
}
command -v ukify >/dev/null && command -v sbsign >/dev/null &&
command -v sbverify >/dev/null && command -v objcopy >/dev/null || {
  echo 'ukify, sbsign, sbverify and objcopy are required' >&2; exit 1
}
tmp="$(mktemp "$(dirname "$output")/.uki.XXXXXX")"
section_dir="$(mktemp -d "$(dirname "$output")/.uki-sections.XXXXXXXX")"
trap 'if [[ -e "$tmp" ]]; then unlink "$tmp"; fi; rm -rf -- "$section_dir"' EXIT
ukify build --linux "$kernel" --initrd "$initrd" \
  --cmdline "@$cmdline" --os-release "@$osrel" --uname "$uname" \
  --stub "$STUB" --signtool=sbsign \
  --secureboot-private-key "$KEY_DIR/db.key" \
  --secureboot-certificate "$KEY_DIR/db.crt" --output "$tmp"
sbverify --cert "$KEY_DIR/db.crt" "$tmp"
signed_sha="$(sha256sum "$tmp" | cut -d' ' -f1)"
# GNU objcopy rewrites its input in place when no output is named, even with
# --dump-section alone. That strips the Authenticode certificate table while
# leaving the PE file apparently well formed. Discard a separate inspection
# copy and keep the signed input byte-for-byte intact.
objcopy --dump-section ".linux=$section_dir/linux" \
  --dump-section ".initrd=$section_dir/initrd" \
  --dump-section ".cmdline=$section_dir/cmdline" \
  --dump-section ".osrel=$section_dir/osrel" \
  --dump-section ".uname=$section_dir/uname" "$tmp" "$section_dir/inspection.efi"
[[ "$(sha256sum "$tmp" | cut -d' ' -f1)" == "$signed_sha" ]] || {
  echo 'Signed UKI changed during section inspection' >&2; exit 1
}
sbverify --cert "$KEY_DIR/db.crt" "$tmp"
printf '%s' "$uname" > "$section_dir/expected-uname"
for pair in "linux:$kernel" "initrd:$initrd" "cmdline:$cmdline" \
            "osrel:$osrel" "uname:$section_dir/expected-uname"; do
  section=${pair%%:*}
  expected=${pair#*:}
  cmp -s "$section_dir/$section" "$expected" || {
    echo "Signed UKI .$section differs from its input" >&2; exit 1
  }
done
if [[ -n $kernel_pin ]]; then
  [[ $(sha256sum "$section_dir/linux" | cut -d' ' -f1) == "$kernel_pin" ]] || {
    echo 'Signed UKI .linux differs from the independently reviewed SHA-256 pin' >&2; exit 1
  }
fi
if [[ -n $initrd_pin ]]; then
  [[ $(sha256sum "$section_dir/initrd" | cut -d' ' -f1) == "$initrd_pin" ]] || {
    echo 'Signed UKI .initrd differs from the independently reviewed SHA-256 pin' >&2; exit 1
  }
fi
ukify inspect "$tmp" --all
chmod 600 "$tmp"
ln -- "$tmp" "$output"
unlink "$tmp"
rm -rf -- "$section_dir"
trap - EXIT
sha256sum "$output"
