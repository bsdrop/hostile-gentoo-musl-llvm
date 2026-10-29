#!/usr/bin/env bash
# Install the reviewed runtime policy and label only WirePlumber .conf files.
# Works during strict/permissive bring-up and on a booted strict/enforcing VM.
set -euo pipefail
umask 077
[[ $# -eq 0 && $EUID -eq 0 ]] || { echo "Usage: $0 (as root)" >&2; exit 2; }
case "$(getenforce)" in
  Permissive|Enforcing) ;;
  *) echo 'Load strict SELinux before installing desktop runtime policy' >&2; exit 1 ;;
esac
sestatus | grep -Eq 'Loaded policy name:[[:space:]]+strict$' || {
  echo 'Expected the loaded strict SELinux policy' >&2; exit 1
}
policy_dir=$(cd "$(dirname "$0")" && pwd)
[[ -f "$policy_dir/desktop_runtime.te" && ! -L "$policy_dir/desktop_runtime.te" ]] || {
  echo 'Missing reviewed desktop_runtime.te' >&2; exit 1
}
[[ -d /etc/wireplumber && ! -L /etc/wireplumber ]] || {
  echo 'Installed /etc/wireplumber configuration directory is missing' >&2; exit 1
}
conf_count=$(find /etc/wireplumber -name '*.conf' -print | wc -l)
((conf_count > 0)) || { echo 'No WirePlumber .conf file was found' >&2; exit 1; }
pattern='/etc/wireplumber(/.*)?[.]conf'
existing=$(semanage fcontext -l -C | awk -v pattern="$pattern" '$1 == pattern { print }')
if [[ -n "$existing" &&
      ( $(printf '%s\n' "$existing" | wc -l) -ne 1 ||
        "$existing" != *:gentooshit_wireplumber_conf_t* ) ]]; then
  echo 'WirePlumber file-context rule differs from reviewed mapping' >&2
  exit 1
fi
work=$(mktemp -d /root/.gentooshit-desktop-policy.XXXXXXXX)
trap 'rm -rf -- "$work"' EXIT
checkmodule -M -m -o "$work/desktop_runtime.mod" "$policy_dir/desktop_runtime.te"
semodule_package -o "$work/desktop_runtime.pp" -m "$work/desktop_runtime.mod"
semodule -s strict -i "$work/desktop_runtime.pp"

if [[ -z "$existing" ]]; then
  semanage fcontext -a -t gentooshit_wireplumber_conf_t "$pattern"
fi
restorecon -RF /etc/wireplumber
find /etc/wireplumber -name '*.conf' -print0 |
  xargs -0 -r -n1 bash -c '
    label=$(stat -c %C -- "$1") || exit 1
    [[ -f $1 && ! -L $1 &&
       $label =~ ^[^:]+:[^:]+:gentooshit_wireplumber_conf_t(:.*)?$ ]] &&
      matchpathcon -V -- "$1" >/dev/null || {
        echo "WirePlumber configuration is not a real file with the reviewed SELinux type: $1" >&2
        exit 1
      }
  ' _
old_map=$(sesearch -A -s wireplumber_t -t etc_t -c file -p map)
new_map=$(sesearch -A -s wireplumber_t -t gentooshit_wireplumber_conf_t -c file -p map)
[[ -z "$old_map" && "$new_map" == *'allow wireplumber_t gentooshit_wireplumber_conf_t:file'* ]] || {
  echo 'WirePlumber mmap policy is broader or narrower than reviewed' >&2; exit 1
}
echo 'PASS  WirePlumber .conf files use a dedicated SELinux type; etc_t mmap is absent'
