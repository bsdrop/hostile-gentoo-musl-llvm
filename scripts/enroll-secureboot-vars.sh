#!/usr/bin/env bash
# Create a new OVMF varstore containing only this VM's PK, KEK and db certs.
set -euo pipefail
umask 077
source "$(dirname "$0")/secure-tool-env.sh"
KEY_DIR="${GENTOO_KEY_DIR:-${XDG_STATE_HOME:-$HOME/.local/state}/gentooshit-secureboot}"
RUNTIME="${GENTOO_SECURE_RUNTIME_DIR:-$SECURE_REPO/qemu-run/secureboot}"
TEMPLATE="${GENTOO_UEFI_VARS_TEMPLATE:-/usr/share/edk2/x64/OVMF_VARS.4m.fd}"
OUTPUT="${GENTOO_SECURE_VARS:-$RUNTIME/OVMF_VARS.fd}"
command -v virt-fw-vars >/dev/null || { echo 'virt-fw-vars is required' >&2; exit 1; }
[[ -r "$TEMPLATE" ]] || { echo "Missing OVMF vars template: $TEMPLATE" >&2; exit 1; }
template_inspection="$(virt-fw-vars --input "$TEMPLATE" --print --verbose 2>&1)"
if grep -Eq '^name=(PK|KEK|db|dbx|MokList|MokListRT) ' <<<"$template_inspection"; then
  echo 'OVMF template already contains signature lists; use an empty template' >&2; exit 1
fi
[[ -d "$KEY_DIR" && -O "$KEY_DIR" ]] || { echo 'Private key directory is missing or not owned by you' >&2; exit 1; }
for name in PK KEK db; do
  [[ -s "$KEY_DIR/$name.crt" && -s "$KEY_DIR/$name.key" ]] || { echo "Missing $name key/cert" >&2; exit 1; }
done
[[ -s "$KEY_DIR/owner-guid" ]] || { echo 'Missing owner GUID' >&2; exit 1; }
[[ ! -e "$OUTPUT" ]] || { echo "Refusing to replace existing varstore: $OUTPUT" >&2; exit 1; }
mkdir -p "$RUNTIME"
[[ -O "$RUNTIME" ]] || { echo "Runtime is not owned by this user: $RUNTIME" >&2; exit 1; }
chmod 700 "$RUNTIME"
[[ "$(dirname "$OUTPUT")" == "$RUNTIME" ]] || { echo 'Varstore output must be directly in the private runtime' >&2; exit 1; }
guid="$(<"$KEY_DIR/owner-guid")"
[[ "$guid" =~ ^[0-9a-fA-F-]{36}$ ]] || { echo 'Malformed owner GUID' >&2; exit 1; }
tmp="$(mktemp "$OUTPUT.tmp.XXXXXX")"
extract_dir=''
trap 'rm -f "$tmp"; [[ -z "$extract_dir" ]] || rm -rf "$extract_dir"' EXIT
virt-fw-vars --input "$TEMPLATE" \
  --set-pk "$guid" "$KEY_DIR/PK.crt" \
  --add-kek "$guid" "$KEY_DIR/KEK.crt" \
  --add-db "$guid" "$KEY_DIR/db.crt" \
  --no-microsoft --microsoft-kek none --sb --output "$tmp"
inspection="$(virt-fw-vars --input "$tmp" --print --verbose 2>&1)"
for expected in 'name=PK ' 'name=KEK ' 'name=db ' 'name=SecureBootEnable ' \
                'subject CN=Hostile Gentoo VM PK ' 'subject CN=Hostile Gentoo VM KEK ' \
                'subject CN=Hostile Gentoo VM image signing '; do
  grep -Fq "$expected" <<<"$inspection" || { echo "Enrollment missing: $expected" >&2; exit 1; }
done
grep -Fq 'bool: ON' <<<"$inspection" || { echo 'SecureBootEnable is off' >&2; exit 1; }
if grep -Eiq 'Microsoft|Windows|Red Hat' <<<"$inspection"; then
  echo 'Unexpected third-party certificate in varstore' >&2; exit 1
fi
extract_dir="$(mktemp -d "$RUNTIME/cert-check.XXXXXX")"
tmp_abs="$(readlink -f "$tmp")"
(cd "$extract_dir" && virt-fw-vars --input "$tmp_abs" --extract-certs >/dev/null)
shopt -s nullglob
for name in PK KEK db; do
  certs=("$extract_dir/$name"-*.pem)
  [[ ${#certs[@]} -eq 1 ]] || { echo "Expected exactly one enrolled $name certificate" >&2; exit 1; }
  enrolled="$(openssl x509 -in "${certs[0]}" -noout -fingerprint -sha256)"
  local_cert="$(openssl x509 -in "$KEY_DIR/$name.crt" -noout -fingerprint -sha256)"
  [[ "$enrolled" == "$local_cert" ]] || { echo "Enrolled $name certificate differs from local key hierarchy" >&2; exit 1; }
done
shopt -u nullglob
chmod 600 "$tmp"
mv -- "$tmp" "$OUTPUT"
printf 'Enrolled private varstore: %s\n' "$OUTPUT"
printf '%s\n' "$inspection" | grep -E 'name=(PK|KEK|db|dbx|SecureBootEnable)|subject CN=|bool: ON'
