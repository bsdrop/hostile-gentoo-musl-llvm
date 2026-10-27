#!/usr/bin/env bash
# Generate a separate external-module signing identity on the trusted host.
# The private key never belongs in the guest, ESP, UKI, or repository.
set -euo pipefail
umask 077
REPO="$(cd "$(dirname "$0")/.." && pwd)"
KEY_DIR="${GENTOO_MODULE_KEY_DIR:-${XDG_STATE_HOME:-$HOME/.local/state}/gentooshit-module-signing}"
case "$(readlink -m -- "$KEY_DIR")" in
  "$REPO"|"$REPO"/*) echo 'Refusing to place a signing key inside the repository' >&2; exit 1;;
esac
[[ ! -L "$KEY_DIR" ]] || { echo 'Refusing a linked key directory' >&2; exit 1; }
mkdir -p -m 700 "$KEY_DIR"
[[ -d "$KEY_DIR" && -O "$KEY_DIR" ]] || { echo 'Key directory must be owned by you' >&2; exit 1; }
chmod 700 "$KEY_DIR"
KEY="$KEY_DIR/external-module.key"
CERT="$KEY_DIR/external-module.crt"
[[ ! -e "$KEY" && ! -e "$CERT" && ! -L "$KEY" && ! -L "$CERT" ]] || {
  echo 'Refusing to replace external module signing material' >&2; exit 1
}
command -v openssl >/dev/null || { echo 'OpenSSL is required' >&2; exit 1; }
openssl req -new -x509 -newkey rsa:4096 -sha256 -noenc -days 3650 \
  -subj '/CN=Hostile Gentoo external module test signing/' \
  -addext 'basicConstraints=critical,CA:FALSE' \
  -addext 'keyUsage=critical,digitalSignature' \
  -addext 'extendedKeyUsage=codeSigning' \
  -keyout "$KEY" -out "$CERT" 2>"$KEY_DIR/keygen.log"
chmod 600 "$KEY" "$CERT" "$KEY_DIR/keygen.log"
openssl x509 -in "$CERT" -noout -fingerprint -sha256
printf 'External-module public certificate: %s\n' "$CERT"
