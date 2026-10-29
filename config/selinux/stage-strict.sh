#!/usr/bin/env bash
# Stage Gentoo's strict policy from a booted targeted/permissive guest.
# Reboot after this script; review AVCs under strict/permissive before enforcing.
set -euo pipefail

[[ $EUID -eq 0 ]] || { echo 'Run as root inside the guest' >&2; exit 1; }
[[ "$(getenforce)" == Permissive ]] || { echo 'SELinux must be permissive' >&2; exit 1; }
loaded="$(sestatus | awk -F'name:[[:space:]]*' '/Loaded policy name/{print $2}')"
[[ "$loaded" == targeted ]] || { echo "Expected loaded targeted policy, got: $loaded" >&2; exit 1; }
grep -qx 'SELINUXTYPE=targeted' /etc/selinux/config || {
  echo 'Configured SELinux policy does not match the loaded targeted policy' >&2; exit 1
}
grep -qx 'SELINUX=permissive' /etc/selinux/config || {
  echo 'Configured SELinux mode must be permissive' >&2; exit 1
}
for pattern in \
  '^session[[:space:]]+required[[:space:]]+pam_selinux\.so[[:space:]]+close$' \
  '^session[[:space:]]+required[[:space:]]+pam_selinux\.so[[:space:]]+multiple[[:space:]]+open$'; do
  grep -Eq "$pattern" /etc/pam.d/system-login || {
    echo 'Active PAM stack lacks SELinux session transitions' >&2; exit 1
  }
done
if compgen -G '/etc/pam.d/._cfg*_system-login' >/dev/null; then
  echo 'Apply and review the pending system-login PAM update before staging strict' >&2; exit 1
fi
sshd -t || { echo 'SSH configuration is invalid' >&2; exit 1; }
sshd_effective="$(sshd -T)"
grep -iqx 'usepam yes' <<<"$sshd_effective" || {
  echo 'SSH must use the reviewed PAM session stack before staging strict' >&2; exit 1
}

strict_contexts=/etc/selinux/strict/contexts/files/file_contexts
[[ -f "$strict_contexts" ]] && compgen -G '/etc/selinux/strict/policy/policy.*' >/dev/null || {
  echo 'Gentoo strict policy is not installed' >&2; exit 1
}
strict_logins="$(semanage login -S strict -l)"
grep -Eq '^__default__[[:space:]]+user_u' <<<"$strict_logins" || {
  echo 'Strict policy must map ordinary users to user_u' >&2; exit 1
}
modules="$(semodule -s strict -l)"
if grep -qx qa_local <<<"$modules"; then
  echo 'Historical qa_local is still in the strict policy store; remove and review it before staging strict' >&2
  exit 1
fi
for module in pipewire seatd xserver wayland; do
  grep -qx "$module" <<< "$modules" || {
    echo "Strict policy is missing the $module service module" >&2; exit 1
  }
done
desktop_uid="$(id -u desktop)"
runtime_conf=/etc/tmpfiles.d/gentooshit-user-runtime.conf
[[ -f "$runtime_conf" && ! -L "$runtime_conf" && -O "$runtime_conf" ]] &&
! find "$runtime_conf" -maxdepth 0 -perm /022 -print -quit | grep -q . &&
grep -Fxq 'd /run/user 0755 root root -' "$runtime_conf" &&
grep -Fxq 'z /run/user 0755 root root -' "$runtime_conf" &&
grep -Fxq "d /run/user/$desktop_uid 0700 desktop desktop -" "$runtime_conf" &&
grep -Fxq "z /run/user/$desktop_uid 0700 desktop desktop -" "$runtime_conf" || {
  echo 'The confined desktop runtime tmpfiles rule is missing or inconsistent' >&2; exit 1
}

echo '[1/3] relabel for strict policy while enforcement is off'
setfiles -F -e /proc -e /sys -e /dev -e /run -e /mnt -e /var/tmp/portage "$strict_contexts" /
echo '[2/3] keep permissive mode and select strict at the next boot'
sed -i -E 's/^SELINUX=.*/SELINUX=permissive/; s/^SELINUXTYPE=.*/SELINUXTYPE=strict/' /etc/selinux/config
grep -qx 'SELINUX=permissive' /etc/selinux/config
grep -qx 'SELINUXTYPE=strict' /etc/selinux/config
echo '[3/3] reboot, inspect strict-policy AVCs and desktop behavior, then run setup-enforcing.sh'
