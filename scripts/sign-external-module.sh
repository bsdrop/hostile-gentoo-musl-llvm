#!/usr/bin/env bash
# Sign an exported, uncompressed module with a host-held external-module key.
set -euo pipefail
umask 077
REPO="$(cd "$(dirname "$0")/.." && pwd)"
KEY_DIR="${GENTOO_MODULE_KEY_DIR:-${XDG_STATE_HOME:-$HOME/.local/state}/gentooshit-module-signing}"
case "$(readlink -m -- "$KEY_DIR")" in
  "$REPO"|"$REPO"/*) echo 'Refusing a signing key inside the repository' >&2; exit 1;;
esac
KEY="$KEY_DIR/external-module.key"
CERT="$KEY_DIR/external-module.crt"
usage() { echo "Usage: $0 --release KERNEL_RELEASE --reference TRUSTED_BUILD.ko --module UNSIGNED.ko --output SIGNED.ko --sign-file PATH" >&2; }
release=''; reference=''; module=''; output=''; sign_file=''
while (($#)); do
  case "$1" in
    --release) [[ $# -ge 2 ]] || { usage; exit 2; }; release="$2"; shift 2;;
    --reference) [[ $# -ge 2 ]] || { usage; exit 2; }; reference="$2"; shift 2;;
    --module) [[ $# -ge 2 ]] || { usage; exit 2; }; module="$2"; shift 2;;
    --output) [[ $# -ge 2 ]] || { usage; exit 2; }; output="$2"; shift 2;;
    --sign-file) [[ $# -ge 2 ]] || { usage; exit 2; }; sign_file="$2"; shift 2;;
    *) usage; exit 2;;
  esac
done
[[ "$release" =~ ^[A-Za-z0-9._+-]+$ && -n "$reference" && -n "$module" && -n "$output" && -n "$sign_file" ]] || {
  usage; exit 2
}
[[ "$module" == *.ko && "$output" == *.ko ]] || { echo 'Sign an uncompressed .ko module' >&2; exit 1; }
[[ -f "$module" && ! -L "$module" && -O "$module" && -s "$module" ]] || {
  echo 'Module input must be a nonempty regular file owned by you, without a symlink' >&2; exit 1
}
[[ "$reference" == *.ko && -f "$reference" && ! -L "$reference" && -O "$reference" && -s "$reference" ]] || {
  echo 'Reference must be a nonempty .ko from the trusted target build, owned by you' >&2; exit 1
}
[[ ! -e "$output" && ! -L "$output" ]] || { echo 'Refusing to replace a signed module' >&2; exit 1; }
[[ "$(readlink -f "$module")" != "$(readlink -m "$output")" ]] || {
  echo 'Input and output resolve to the same file' >&2; exit 1
}
[[ -d "$(dirname "$output")" && -O "$(dirname "$output")" ]] || {
  echo 'Output directory must exist and be owned by you' >&2; exit 1
}
[[ -f "$sign_file" && -x "$sign_file" && ! -L "$sign_file" ]] || {
  echo 'Pass an explicit, executable kernel scripts/sign-file binary' >&2; exit 1
}
[[ -d "$KEY_DIR" && ! -L "$KEY_DIR" && -O "$KEY_DIR" && "$(stat -c %a "$KEY_DIR")" == 700 ]] &&
[[ -f "$KEY" && ! -L "$KEY" && -O "$KEY" && "$(stat -c %a "$KEY")" == 600 ]] &&
[[ -f "$CERT" && ! -L "$CERT" && -O "$CERT" && "$(stat -c %a "$CERT")" == 600 ]] || {
  echo 'The module key and certificate must be private and owned by you' >&2; exit 1
}
for tool in openssl modinfo sha256sum; do command -v "$tool" >/dev/null || { echo "Missing $tool" >&2; exit 1; }; done
openssl x509 -in "$CERT" -checkend 0 -noout >/dev/null || { echo 'Module signing certificate expired' >&2; exit 1; }
key_public="$(openssl pkey -in "$KEY" -pubout -outform DER 2>/dev/null | sha256sum | cut -d' ' -f1)"
cert_public="$(openssl x509 -in "$CERT" -pubkey -noout | openssl pkey -pubin -outform DER 2>/dev/null | sha256sum | cut -d' ' -f1)"
[[ -n "$key_public" && "$key_public" == "$cert_public" ]] || {
  echo 'Module key and certificate do not match' >&2; exit 1
}
reference_vermagic="$(modinfo -F vermagic "$reference")"
[[ "${reference_vermagic%% *}" == "$release" ]] || {
  echo 'Trusted reference does not target the requested release' >&2; exit 1
}
vermagic="$(modinfo -F vermagic "$module")"
[[ "$vermagic" == "$reference_vermagic" ]] || {
  echo "Module vermagic differs from the trusted target build: '$vermagic' vs '$reference_vermagic'" >&2; exit 1
}
if tail -c 28 "$module" | cmp -s - <(printf '%s\n' '~Module signature appended~'); then
  echo 'Input module is already signed' >&2; exit 1
fi
temp="$(mktemp --suffix=.ko "$(dirname "$output")/.module-sign.XXXXXX")"
trap 'if [[ -e "$temp" ]]; then unlink "$temp"; fi' EXIT
install -m 600 "$module" "$temp"
"$sign_file" sha256 "$KEY" "$CERT" "$temp"
python3 "$REPO/scripts/verify-module-signatures.py" "$release" "$CERT" --file "$temp"
[[ "$(modinfo -F vermagic "$temp")" == "$reference_vermagic" ]] || {
  echo 'Signed module vermagic changed' >&2; exit 1
}
# A hard link publishes only the fully checked file and fails if a concurrent
# writer created the destination after our initial existence check.
ln -- "$temp" "$output"
unlink "$temp"
trap - EXIT
sha256sum "$output"
