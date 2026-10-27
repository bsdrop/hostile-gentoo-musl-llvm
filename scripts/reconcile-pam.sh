#!/usr/bin/env bash
# Apply pambase's SELinux-aware system-login update and retain a private copy
# of the previous file. Run after @world, before the final relabel and reboot.
set -euo pipefail
umask 077

usage() { echo "Usage: $0 [--root TARGET_ROOT]" >&2; }
ROOT=/
case $# in
  0) ;;
  2) [[ "$1" == --root ]] || { usage; exit 2; }; ROOT="$2" ;;
  *) usage; exit 2 ;;
esac
[[ $EUID -eq 0 ]] || { echo 'Run as root' >&2; exit 1; }
if [[ ! -r /sys/class/dmi/id/sys_vendor ]] || ! grep -qi QEMU /sys/class/dmi/id/sys_vendor; then
  echo 'Refusing to modify PAM outside the QEMU validation guest' >&2; exit 1
fi
ROOT="$(readlink -f "$ROOT")"
[[ -d "$ROOT/etc/pam.d" && -f "$ROOT/etc/pam.d/system-login" ]] || {
  echo "Missing system-login PAM stack under $ROOT" >&2; exit 1
}
PAM="$ROOT/etc/pam.d/system-login"
mapfile -t updates < <(find "$ROOT/etc/pam.d" -maxdepth 1 -type f \
  -name '._cfg????_system-login' -print | sort)
((${#updates[@]} <= 1)) || {
  echo 'Multiple pending system-login updates require manual review' >&2; exit 1
}

candidate="$PAM"
if ((${#updates[@]} == 1)); then candidate="${updates[0]}"; fi
# Never replace an active PAM stack with an unexpected upstream template.
for pattern in \
  '^session[[:space:]]+required[[:space:]]+pam_selinux\.so[[:space:]]+close$' \
  '^session[[:space:]]+required[[:space:]]+pam_selinux\.so[[:space:]]+multiple[[:space:]]+open$' \
  '^-?session[[:space:]]+optional[[:space:]]+pam_umask\.so([[:space:]]|$)' \
  '^-?session[[:space:]]+optional[[:space:]]+pam_xdg\.so[[:space:]]+notroot$' \
  '^-?session[[:space:]]+optional[[:space:]]+pam_openrc\.so$'; do
  [[ "$(grep -Ec "$pattern" "$candidate")" -eq 1 ]] || {
    echo "Expected exactly one PAM entry matching $pattern in $candidate" >&2; exit 1
  }
done
close_line="$(grep -nE '^session[[:space:]]+required[[:space:]]+pam_selinux\.so[[:space:]]+close$' "$candidate" | cut -d: -f1)"
open_line="$(grep -nE '^session[[:space:]]+required[[:space:]]+pam_selinux\.so[[:space:]]+multiple[[:space:]]+open$' "$candidate" | cut -d: -f1)"
umask_line="$(grep -nE '^-?session[[:space:]]+optional[[:space:]]+pam_umask\.so([[:space:]]|$)' "$candidate" | cut -d: -f1)"
xdg_line="$(grep -nE '^-?session[[:space:]]+optional[[:space:]]+pam_xdg\.so[[:space:]]+notroot$' "$candidate" | cut -d: -f1)"
openrc_line="$(grep -nE '^-?session[[:space:]]+optional[[:space:]]+pam_openrc\.so$' "$candidate" | cut -d: -f1)"
((close_line < open_line && open_line < umask_line && umask_line < xdg_line && xdg_line < openrc_line)) || {
  echo 'Unexpected PAM session ordering; review the pambase update before booting strict' >&2; exit 1
}

if ((${#updates[@]} == 1)); then
  backup_dir="$ROOT/root/selinux-setup"
  install -d -m 700 "$backup_dir"
  backup="$(mktemp "$backup_dir/system-login.before-merge.XXXXXXXX")"
  cp -p -- "$PAM" "$backup"
  chmod 600 "$backup"
  replacement="$(mktemp "$ROOT/etc/pam.d/.system-login.XXXXXXXX")"
  trap 'rm -f -- "$replacement"' EXIT
  install -m 644 -- "$candidate" "$replacement"
  mv -f -- "$replacement" "$PAM"
  rm -f -- "${updates[0]}"
  trap - EXIT
  printf 'Applied pambase system-login update; previous file saved at %s\n' "$backup"
fi

# The current pambase template already provides pam_xdg and SELinux session
# transitions. Keep its order, but require a private umask for all logins.
sed -i -E \
  's/^-?session[[:space:]]+optional[[:space:]]+pam_umask\.so([[:space:]].*)?$/session optional pam_umask.so umask=0077 nousergroups/' \
  "$PAM"
grep -Eq '^session[[:space:]]+optional[[:space:]]+pam_umask\.so[[:space:]]+umask=0077[[:space:]]+nousergroups$' "$PAM"
printf 'Verified SELinux-aware PAM stack and private session umask: %s\n' "$PAM"
