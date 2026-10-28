#!/usr/bin/env bash
# Create a new OVMF varstore containing only this VM's PK, KEK and db certs.
set -euo pipefail
umask 077
source "$(dirname "$0")/secure-tool-env.sh"
KEY_DIR="${GENTOO_KEY_DIR:-${XDG_STATE_HOME:-$HOME/.local/state}/gentooshit-secureboot}"
RUNTIME="${GENTOO_SECURE_RUNTIME_DIR:-$SECURE_REPO/qemu-run/secureboot}"
TEMPLATE="${GENTOO_UEFI_VARS_TEMPLATE:-/usr/share/edk2/x64/OVMF_VARS.4m.fd}"
OUTPUT="${GENTOO_SECURE_VARS:-$RUNTIME/OVMF_VARS.fd}"
case "$(readlink -m -- "$KEY_DIR")" in
  "$SECURE_REPO"|"$SECURE_REPO"/*)
    echo 'Refusing Secure Boot private keys inside the repository' >&2; exit 1;;
esac
command -v virt-fw-vars >/dev/null || { echo 'virt-fw-vars is required' >&2; exit 1; }
[[ -r "$TEMPLATE" ]] || { echo "Missing OVMF vars template: $TEMPLATE" >&2; exit 1; }
template_inspection="$(virt-fw-vars --input "$TEMPLATE" --print --verbose 2>&1)"
if grep -Eq '^name=(PK|KEK|db|dbx|MokList|MokListRT) ' <<<"$template_inspection"; then
  echo 'OVMF template already contains signature lists; use an empty template' >&2; exit 1
fi
[[ -d "$KEY_DIR" && ! -L "$KEY_DIR" && -O "$KEY_DIR" &&
   $(stat -c %a "$KEY_DIR") == 700 ]] || {
  echo 'Private key directory must be an owner-only real directory' >&2; exit 1
}
for name in PK KEK db; do
  for suffix in crt key; do
    file="$KEY_DIR/$name.$suffix"
    [[ -f "$file" && ! -L "$file" && -s "$file" && -O "$file" &&
       $(stat -c %a "$file") == 600 ]] || {
      echo "Unsafe or missing $name.$suffix" >&2; exit 1
    }
  done
done
[[ -f "$KEY_DIR/owner-guid" && ! -L "$KEY_DIR/owner-guid" &&
   -s "$KEY_DIR/owner-guid" && -O "$KEY_DIR/owner-guid" &&
   $(stat -c %a "$KEY_DIR/owner-guid") == 600 ]] || {
  echo 'Unsafe or missing owner GUID' >&2; exit 1
}
[[ ! -e "$OUTPUT" && ! -L "$OUTPUT" ]] || {
  echo "Refusing to replace existing varstore: $OUTPUT" >&2; exit 1
}
mkdir -p "$RUNTIME"
[[ -d "$RUNTIME" && ! -L "$RUNTIME" && -O "$RUNTIME" ]] || {
  echo "Runtime is not a real directory owned by this user: $RUNTIME" >&2; exit 1
}
chmod 700 "$RUNTIME"
[[ "$(dirname "$OUTPUT")" == "$RUNTIME" ]] || { echo 'Varstore output must be directly in the private runtime' >&2; exit 1; }
guid="$(<"$KEY_DIR/owner-guid")"
[[ "$guid" =~ ^[0-9a-fA-F-]{36}$ ]] || { echo 'Malformed owner GUID' >&2; exit 1; }
tmp="$(mktemp "$OUTPUT.tmp.XXXXXX")"
trap 'rm -f "$tmp"' EXIT
virt-fw-vars --input "$TEMPLATE" \
  --set-pk "$guid" "$KEY_DIR/PK.crt" \
  --add-kek "$guid" "$KEY_DIR/KEK.crt" \
  --add-db "$guid" "$KEY_DIR/db.crt" \
  --no-microsoft --microsoft-kek none --sb --output "$tmp"
inspection="$(virt-fw-vars --input "$tmp" --print --verbose 2>&1)"
chmod 600 "$tmp"
GENTOO_KEY_DIR="$KEY_DIR" "$SECURE_REPO/scripts/verify-secureboot-vars.sh" "$tmp" >/dev/null
sync -f "$tmp"
ln -T -- "$tmp" "$OUTPUT"
sync -f "$RUNTIME"
printf 'Enrolled private varstore: %s\n' "$OUTPUT"
printf '%s\n' "$inspection" | grep -E 'name=(PK|KEK|db|dbx|SecureBootEnable)|subject CN=|bool: ON'
