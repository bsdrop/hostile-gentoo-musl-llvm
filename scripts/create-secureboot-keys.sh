#!/usr/bin/env bash
# Generate VM-owned UEFI PK, KEK, and image-signing db keys outside the repo.
# These are test keys; move production PK/KEK private keys to offline custody.
set -euo pipefail
umask 077
REPO="$(cd "$(dirname "$0")/.." && pwd)"
for tool in openssl uuidgen; do
  command -v "$tool" >/dev/null || { echo "Missing key-generation tool: $tool" >&2; exit 1; }
done

KEY_DIR="${GENTOO_KEY_DIR:-${XDG_STATE_HOME:-$HOME/.local/state}/gentooshit-secureboot}"
if [[ -n ${GENTOO_SECURE_CN_PREFIX+x} ]]; then
  cn_prefix=$GENTOO_SECURE_CN_PREFIX cn_suffix=''
else
  cn_prefix='Hostile Gentoo VM' cn_suffix=' 2026'
fi
cn_pattern='^[A-Za-z0-9][A-Za-z0-9 ._-]{0,62}$'
[[ $cn_prefix =~ $cn_pattern && $cn_prefix != *' ' ]] || {
  echo 'Secure Boot certificate name must be 1–63 safe ASCII characters' >&2; exit 2
}
case "$(readlink -m -- "$KEY_DIR")" in
  "$REPO"|"$REPO"/*) echo 'Refusing to place Secure Boot keys inside the repository' >&2; exit 1;;
esac
[[ ! -L "$KEY_DIR" ]] || { echo 'Refusing a linked key directory' >&2; exit 1; }
mkdir -p -m 700 "$KEY_DIR"
[[ -O "$KEY_DIR" ]] || { echo "Key directory is not owned by this user: $KEY_DIR" >&2; exit 1; }
chmod 700 "$KEY_DIR"
for name in PK KEK db; do
  [[ ! -e "$KEY_DIR/$name.key" && ! -L "$KEY_DIR/$name.key" &&
     ! -e "$KEY_DIR/$name.crt" && ! -L "$KEY_DIR/$name.crt" ]] || {
    echo "Refusing to replace existing $name material in $KEY_DIR" >&2; exit 1
  }
done
[[ ! -e "$KEY_DIR/owner-guid" && ! -L "$KEY_DIR/owner-guid" &&
   ! -e "$KEY_DIR/keygen.log" && ! -L "$KEY_DIR/keygen.log" ]] || {
  echo 'Owner GUID or keygen log already exists' >&2; exit 1
}

for name in PK KEK; do
  openssl req -new -x509 -newkey rsa:4096 -sha256 -noenc -days 3650 \
    -subj "/CN=$cn_prefix $name$cn_suffix/" \
    -addext 'basicConstraints=critical,CA:TRUE' \
    -addext 'keyUsage=critical,keyCertSign,digitalSignature' \
    -keyout "$KEY_DIR/$name.key" -out "$KEY_DIR/$name.crt" \
    2>>"$KEY_DIR/keygen.log"
done
openssl req -new -x509 -newkey rsa:4096 -sha256 -noenc -days 3650 \
  -subj "/CN=$cn_prefix image signing$cn_suffix/" \
  -addext 'basicConstraints=critical,CA:FALSE' \
  -addext 'keyUsage=critical,digitalSignature' \
  -addext 'extendedKeyUsage=codeSigning' \
  -keyout "$KEY_DIR/db.key" -out "$KEY_DIR/db.crt" \
  2>>"$KEY_DIR/keygen.log"
uuidgen > "$KEY_DIR/owner-guid"
chmod 600 "$KEY_DIR"/*.key "$KEY_DIR"/*.crt "$KEY_DIR/owner-guid" "$KEY_DIR/keygen.log"

printf 'Key directory: %s\n' "$KEY_DIR"
for name in PK KEK db; do
  printf '%s: ' "$name"
  openssl x509 -in "$KEY_DIR/$name.crt" -noout -fingerprint -sha256
done
