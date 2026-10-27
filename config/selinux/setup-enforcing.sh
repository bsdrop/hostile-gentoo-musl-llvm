#!/usr/bin/env bash
# Switch the refreshed strict-policy Gentoo image from permissive to enforcing,
# with root confined to sysadm_t. Run inside the strict/permissive guest.
#
# See docs/04-selinux.md for the narrative. The most common blocker is
# a mislabeled /root, which stops sshd_t from setting up the login session.
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo 'Run as root inside the guest' >&2; exit 1; }
case "${1:-}" in
  "") LOAD_LOCAL_POLICY=0 ;;
  --load-reviewed-local-policy) LOAD_LOCAL_POLICY=1 ;;
  *) echo "Usage: $0 [--load-reviewed-local-policy]" >&2; exit 2 ;;
esac
[[ $# -le 1 ]] || { echo "Usage: $0 [--load-reviewed-local-policy]" >&2; exit 2; }
[[ "$(getenforce)" == Permissive ]] || { echo 'Expected SELinux permissive mode before transition' >&2; exit 1; }

POLICY="$(sestatus | awk -F'name:[[:space:]]*' '/Loaded policy name/{print $2}')"
[[ "$POLICY" == strict ]] || { echo 'Load and review the strict policy before enforcing' >&2; exit 1; }
grep -qx "SELINUXTYPE=$POLICY" /etc/selinux/config || {
  echo "Configured policy does not match loaded policy: $POLICY" >&2; exit 1
}
grep -qx 'SELINUX=permissive' /etc/selinux/config || {
  echo 'Configured SELinux mode is not permissive' >&2; exit 1
}
for pattern in \
  '^session[[:space:]]+required[[:space:]]+pam_selinux\.so[[:space:]]+close$' \
  '^session[[:space:]]+required[[:space:]]+pam_selinux\.so[[:space:]]+multiple[[:space:]]+open$'; do
  grep -Eq "$pattern" /etc/pam.d/system-login || {
    echo 'Active PAM stack lacks SELinux session transitions' >&2; exit 1
  }
done
if compgen -G '/etc/pam.d/._cfg*_system-login' >/dev/null; then
  echo 'Apply and review the pending system-login PAM update before enforcing' >&2; exit 1
fi
sshd -t || { echo 'SSH configuration is invalid' >&2; exit 1; }
sshd_effective="$(sshd -T)"
grep -iqx 'usepam yes' <<<"$sshd_effective" || {
  echo 'SSH must use the reviewed PAM session stack before enforcing' >&2; exit 1
}
FCTX="/etc/selinux/${POLICY}/contexts/files/file_contexts"
[[ -f "$FCTX" ]] || { echo "Missing file contexts: $FCTX" >&2; exit 1; }
current_logins="$(semanage login -l)"
grep -Eq '^__default__[[:space:]]+user_u' <<<"$current_logins" || {
  echo 'Ordinary logins must map to confined user_u before enforcing' >&2; exit 1
}
desktop_uid="$(id -u desktop)"
runtime_conf=/etc/tmpfiles.d/gentooshit-user-runtime.conf
[[ -f "$runtime_conf" ]] &&
grep -Fxq 'd /run/user 0755 root root -' "$runtime_conf" &&
grep -Fxq "d /run/user/$desktop_uid 0700 desktop desktop -" "$runtime_conf" &&
grep -Fxq "z /run/user/$desktop_uid 0700 desktop desktop -" "$runtime_conf" || {
  echo 'The confined desktop runtime tmpfiles rule is missing or inconsistent' >&2; exit 1
}
modules="$(semodule -s strict -l)"
for module in pipewire seatd xserver wayland; do
  grep -qx "$module" <<< "$modules" || {
    echo "Strict policy is missing the $module service module" >&2; exit 1
  }
done

echo "[1/6] full filesystem relabel (policy: ${POLICY})"
setfiles -F -e /proc -e /sys -e /dev -e /run -e /mnt -e /var/tmp/portage "$FCTX" /

echo "[2/6] relabel /root explicitly (it is often left default_t and then sshd_t"
echo "      cannot search it, which silently blocks every login)"
restorecon -RF /root

echo "[3/6] allow SSH logins to reach the sysadm role (anti-lockout; set BEFORE enforcing)"
setsebool -P ssh_sysadm_login on

echo "[4/6] map root to the confined sysadm_u user"
if grep -Eq '^root[[:space:]]' <<<"$current_logins"; then
  semanage login -m -s sysadm_u root
else
  semanage login -a -s sysadm_u root
fi

echo "[5/6] install reviewed runtime/build policy and handle optional historical policy"
cd "$(dirname "$0")"
RUNTIME_POLICY_BUILD_DIR="$(mktemp -d /tmp/desktop-runtime.XXXXXXXX)"
trap 'rm -rf "$RUNTIME_POLICY_BUILD_DIR"' EXIT
for module in desktop_runtime portage_sandbox dracut_build; do
  [[ -f "$module.te" ]] || { echo "Missing reviewed $module.te" >&2; exit 1; }
  checkmodule -M -m -o "$RUNTIME_POLICY_BUILD_DIR/$module.mod" "$module.te"
  semodule_package -o "$RUNTIME_POLICY_BUILD_DIR/$module.pp" -m "$RUNTIME_POLICY_BUILD_DIR/$module.mod"
  semodule -s strict -i "$RUNTIME_POLICY_BUILD_DIR/$module.pp"
done
if ! semanage fcontext -l -C | grep -Fq '/var/tmp/gentooshit-dracut(/.*)?'; then
  semanage fcontext -a -t gentooshit_dracut_tmp_t '/var/tmp/gentooshit-dracut(/.*)?'
fi
install -d -m 700 /var/tmp/gentooshit-dracut
restorecon -RF /var/tmp/gentooshit-dracut
if ((LOAD_LOCAL_POLICY)); then
  [[ -f qa_local.te ]] || { echo 'Missing reviewed qa_local.te' >&2; exit 1; }
  POLICY_BUILD_DIR="$(mktemp -d /tmp/qa-local.XXXXXXXX)"
  trap 'rm -rf "$RUNTIME_POLICY_BUILD_DIR" "$POLICY_BUILD_DIR"' EXIT
  checkmodule -M -m -o "$POLICY_BUILD_DIR/qa_local.mod" qa_local.te
  semodule_package -o "$POLICY_BUILD_DIR/qa_local.pp" -m "$POLICY_BUILD_DIR/qa_local.mod"
  semodule -i "$POLICY_BUILD_DIR/qa_local.pp"
else
  echo 'Skipping historical qa_local.te; review current AVC denials before granting permissions.'
fi

echo "[6/6] require running auditd, set enforcing, and reboot to verify"
default_services="$(rc-update show default)"
grep -Eq '^[[:space:]]*auditd[[:space:]]*\|[[:space:]]*default$' <<<"$default_services" || {
  echo 'auditd must be enabled in the default runlevel before enforcing' >&2; exit 1
}
pgrep -x auditd >/dev/null || {
  echo 'auditd must already be running; service management from sysadm_t requires authenticated run_init' >&2; exit 1
}
sed -i 's/^SELINUX=permissive/SELINUX=enforcing/' /etc/selinux/config
grep -qx 'SELINUX=enforcing' /etc/selinux/config
echo "Done. Reboot, then check: getenforce -> Enforcing ; id -Z -> sysadm_u:sysadm_r:sysadm_t ;"
echo "Review raw /var/log/audit/audit.log for AVCs after reboot; ausearch may miss them."
