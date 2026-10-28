#!/usr/bin/env bash
# Verify the mutable OVMF varstore still trusts only our exact PK, KEK, db certs.
set -euo pipefail
umask 077
source "$(dirname "$0")/secure-tool-env.sh"
VARS="${1:-${GENTOO_SECURE_VARS:-$SECURE_REPO/qemu-run/secureboot/OVMF_VARS.fd}}"
KEY_DIR="${GENTOO_KEY_DIR:-${XDG_STATE_HOME:-$HOME/.local/state}/gentooshit-secureboot}"
[[ -s "$VARS" && -d "$KEY_DIR" ]] || { echo 'Missing varstore or key directory' >&2; exit 1; }
command -v virt-fw-vars >/dev/null && command -v openssl >/dev/null || {
  echo 'virt-fw-vars and openssl are required' >&2; exit 1
}
inspection="$(virt-fw-vars --input "$VARS" --print --verbose --hashes 2>&1)"
inspection_block() {
  local name=$1 guid=$2 raw=$3 header
  [[ $(grep -Ec "^name=$name " <<<"$raw") -eq 1 ]] || return 1
  header=$(grep -E "^name=$name " <<<"$raw")
  [[ $header == "name=$name guid=$guid "* ]] || return 1
  awk -v target="$name" '
    $0 ~ "^name=" target " " {inside=1; next}
    inside && /^$/ {exit}
    inside {print}
  ' <<<"$raw"
}
for name in PK KEK db; do
  guid=guid:EfiGlobalVariable
  [[ $name != db ]] || guid=guid:EfiImageSecurityDatabase
  block=$(inspection_block "$name" "$guid" "$inspection") || {
    echo "Varstore has a missing, duplicated or wrong-GUID $name" >&2; exit 1
  }
  [[ "$(grep -c 'siglist type=' <<<"$block")" == 1 ]] &&
  grep -Eq '^[[:space:]]*siglist type=guid:EfiCertX509 count=1[[:space:]]*$' <<<"$block" || {
    echo "Unexpected additional $name trust entry" >&2; exit 1
  }
done
dbx_block=$(inspection_block dbx guid:EfiImageSecurityDatabase "$inspection") || {
  echo 'Varstore has a missing, duplicated or wrong-GUID dbx' >&2; exit 1
}
[[ "$(grep -c 'siglist type=' <<<"$dbx_block")" == 1 ]] &&
grep -Eq '^[[:space:]]*siglist type=guid:EfiCertSha256 count=1[[:space:]]*$' <<<"$dbx_block" &&
grep -Eq '^[[:space:]]*e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855[[:space:]]*$' <<<"$dbx_block" || {
  echo 'Unexpected dbx revocation data; inspect before booting' >&2; exit 1
}
secure_boot_block=$(inspection_block SecureBootEnable guid:EfiSecureBootEnableDisable "$inspection") || {
  echo 'SecureBootEnable has a missing, duplicated or wrong-GUID variable' >&2; exit 1
}
[[ $(grep -Ec '^[[:space:]]*bool:' <<<"$secure_boot_block") -eq 1 ]] &&
grep -Eq '^[[:space:]]*bool: ON[[:space:]]*$' <<<"$secure_boot_block" || {
  echo 'Secure Boot is not enabled in varstore' >&2; exit 1
}
custom_mode_block=$(inspection_block CustomMode guid:EfiCustomModeEnable "$inspection") || {
  echo 'CustomMode has a missing, duplicated or wrong-GUID variable' >&2; exit 1
}
[[ $(grep -Ec '^[[:space:]]*bool:' <<<"$custom_mode_block") -eq 1 ]] &&
grep -Eq '^[[:space:]]*bool: off[[:space:]]*$' <<<"$custom_mode_block" || {
  echo 'OVMF CustomMode is not disabled' >&2; exit 1
}
if grep -Eiq 'Microsoft|Windows|Red Hat|name=MokList' <<<"$inspection"; then
  echo 'Unexpected third-party trust anchor in varstore' >&2; exit 1
fi
extract_dir="$(mktemp -d)"
trap 'rm -rf "$extract_dir"' EXIT
vars_abs="$(readlink -f "$VARS")"
(cd "$extract_dir" && virt-fw-vars --input "$vars_abs" --extract-certs >/dev/null)
shopt -s nullglob
for name in PK KEK db; do
  certs=("$extract_dir/$name"-*.pem)
  [[ ${#certs[@]} -eq 1 && -s "$KEY_DIR/$name.crt" ]] || {
    echo "Expected one enrolled $name certificate and a local reference" >&2; exit 1
  }
  enrolled="$(openssl x509 -in "${certs[0]}" -noout -fingerprint -sha256)"
  reference="$(openssl x509 -in "$KEY_DIR/$name.crt" -noout -fingerprint -sha256)"
  [[ "$enrolled" == "$reference" ]] || { echo "$name trust anchor differs from local cert" >&2; exit 1; }
done
shopt -u nullglob
printf 'Verified own-key Secure Boot varstore: %s\n' "$VARS"
