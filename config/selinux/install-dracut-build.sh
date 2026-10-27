#!/usr/bin/env bash
# Permit an enforcing sysadm to build a UKI initramfs in one private tree.
set -euo pipefail
umask 077
[[ $EUID -eq 0 && $(getenforce) == Enforcing &&
   $(sestatus | awk -F'name:[[:space:]]*' '/Loaded policy name/{print $2}') == strict &&
   $(id -Z) == *:sysadm_t ]] || {
  echo 'Run as confined root in a strict/enforcing Gentoo guest' >&2; exit 1
}
policy_dir=$(cd "$(dirname "$0")" && pwd)
[[ -f $policy_dir/dracut_build.te ]] || { echo 'Missing reviewed policy' >&2; exit 1; }
work_dir=$(mktemp -d /root/.gentooshit-dracut-policy.XXXXXXXX)
trap 'rm -rf -- "$work_dir"' EXIT
checkmodule -M -m -o "$work_dir/dracut_build.mod" "$policy_dir/dracut_build.te"
semodule_package -o "$work_dir/dracut_build.pp" -m "$work_dir/dracut_build.mod"
semodule -s strict -i "$work_dir/dracut_build.pp"
if ! semanage fcontext -l -C | grep -Fq '/var/tmp/gentooshit-dracut(/.*)?'; then
  semanage fcontext -a -t gentooshit_dracut_tmp_t '/var/tmp/gentooshit-dracut(/.*)?'
fi
install -d -m 700 /var/tmp/gentooshit-dracut
restorecon -RF /var/tmp/gentooshit-dracut
[[ $(stat -c %u /var/tmp/gentooshit-dracut) == 0 &&
   $(stat -c %a /var/tmp/gentooshit-dracut) == 700 &&
   $(stat -c %C /var/tmp/gentooshit-dracut) == *:gentooshit_dracut_tmp_t &&
   $(semodule -s strict -l | grep -cx dracut_build) == 1 ]] || {
  echo 'Dracut build policy installation did not verify' >&2; exit 1
}
echo 'Private dracut build policy installed and labeled.'
