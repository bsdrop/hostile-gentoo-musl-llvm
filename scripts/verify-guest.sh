#!/usr/bin/env bash
# Final-state checks. Run as root inside the installed guest after enforcing.
set -u
[[ $EUID -eq 0 ]] || { echo 'Run as root inside the installed guest' >&2; exit 2; }
FINAL_KERNEL=0
HARDWARE_CANDIDATE=0
case "${1:-}" in
  "") ;;
  --final-kernel) FINAL_KERNEL=1 ;;
  --hardware-candidate) FINAL_KERNEL=1; HARDWARE_CANDIDATE=1 ;;
  *) echo "Usage: $0 [--final-kernel|--hardware-candidate]" >&2; exit 2 ;;
esac
[[ $# -le 1 ]] || { echo "Usage: $0 [--final-kernel|--hardware-candidate]" >&2; exit 2; }

failures=0
check() {
  local label="$1"
  shift
  if "$@"; then
    printf 'PASS  %s\n' "$label"
  else
    printf 'FAIL  %s\n' "$label" >&2
    failures=$((failures + 1))
  fi
}

absent_package() { ! compgen -G "/var/db/pkg/$1" >/dev/null; }
present_package() { compgen -G "/var/db/pkg/$1" >/dev/null; }
strict_module() { semodule -s strict -l | grep -qx "$1"; }
running() { pgrep -x "$1" >/dev/null; }
active_lsm() { tr ',' '\n' < /sys/kernel/security/lsm | grep -qx "$1"; }
openrc_deptree_has_service() {
  [[ -r /run/openrc/deptree ]] &&
  grep -Eq "^depinfo_[0-9]+_service='$1'$" /run/openrc/deptree
}
runtime_labels() {
  local uid
  uid="$(id -u desktop)"
  [[ "$(stat -c %a /run/user)" == 755 ]] &&
  [[ "$(stat -c %a /run/user/"$uid")" == 700 ]] &&
  [[ "$(stat -c %U:%G /run/user/"$uid")" == desktop:desktop ]] &&
  [[ "$(stat -c %C /run/user)" == *:user_runtime_root_t ]] &&
  [[ "$(stat -c %C /run/user/"$uid")" == *:user_runtime_t ]]
}
ssh_reviewed_config() {
  local main=/etc/ssh/sshd_config
  local dir=/etc/ssh/sshd_config.d
  local reviewed="$dir/99-hostile-vm.conf"
  [[ -f "$main" && -f "$reviewed" && ! -L "$reviewed" ]] || return 1
  [[ "$(head -n 1 "$main")" == 'Include /etc/ssh/sshd_config.d/*.conf' ]] || return 1
  [[ "$(find "$dir" -maxdepth 1 -name '*.conf' -printf '%f\n' | LC_ALL=C sort | head -n 1)" == '99-hostile-vm.conf' ]] || return 1
  ! grep -Eiq '^[[:space:]]*Match[[:space:]]' "$main" "$dir"/*.conf || return 1
  ! find "$main" "$dir" -maxdepth 1 \( ! -uid 0 -o -perm /022 \) -print -quit | grep -q . || return 1
  pgrep -x sshd >/dev/null
}
ssh_reviewed_setting() {
  ssh_reviewed_config && grep -Eiq "^$1[[:space:]]+$2$" /etc/ssh/sshd_config.d/99-hostile-vm.conf
}
kernel_option() {
  if [[ -s /proc/config.gz ]]; then
    zcat /proc/config.gz | grep -x "$1" >/dev/null
  else
    local config="/boot/config-$(uname -r)"
    [[ -f "$config" ]] && grep -qx "$1" "$config"
  fi
}
udev_rules_have_final_labels() {
  local suspect
  suspect="$(find /usr/lib/udev/rules.d -maxdepth 1 -type f \
    -context '*portage_tmp_t*' -print -quit)" || return 1
  [[ -z "$suspect" ]]
}
installed_paths_match_policy() {
  local suspect
  local -a roots=(/etc /usr)
  [[ -d /etc && ! -L /etc && -d /usr && ! -L /usr ]] || return 1
  if [[ -e /opt || -L /opt ]]; then
    [[ -d /opt && ! -L /opt ]] || return 1
    roots+=(/opt)
  fi
  suspect="$(find "${roots[@]}" -xdev -context '*portage_tmp_t*' -print -quit)" || return 1
  [[ -z "$suspect" ]] || { echo "Portage temporary label remains: $suspect" >&2; return 1; }
  (
    export LC_ALL=C
    set -o pipefail
    find "${roots[@]}" -xdev -print0 |
      xargs -0 -r -n64 matchpathcon -V 2>&1 |
      awk '$0 !~ / verified\.$/ {
             bad++
             if (bad <= 8) print > "/dev/stderr"
           }
           END {
             if (bad) {
               printf "%d installed paths differ from strict policy contexts\n", bad > "/dev/stderr"
               exit 1
             }
           }'
  )
}
home_boundary() {
  local helper
  helper="$(dirname -- "${BASH_SOURCE[0]}")/verify-home-boundary.sh"
  [[ -f "$helper" && ! -L "$helper" && -O "$helper" ]] || return 1
  ! find "$helper" -maxdepth 0 -perm /022 -print -quit | grep -q . || return 1
  bash "$helper"
}
wireplumber_map_scope() {
  local conf=/etc/wireplumber/wireplumber.conf.d/gentoo-sound-server-enable-audio-bluetooth.conf
  local old_map new_map
  local label
  label=$(stat -c %C "$conf") || return 1
  [[ -f "$conf" && ! -L "$conf" &&
     $label =~ ^[^:]+:[^:]+:gentooshit_wireplumber_conf_t(:.*)?$ ]] || return 1
  matchpathcon -V "$conf" >/dev/null || return 1
  old_map=$(sesearch -A -s wireplumber_t -t etc_t -c file -p map) || return 1
  new_map=$(sesearch -A -s wireplumber_t -t gentooshit_wireplumber_conf_t -c file -p map) || return 1
  [[ -z "$old_map" && "$new_map" == *'allow wireplumber_t gentooshit_wireplumber_conf_t:file'* ]]
}

check 'musl libc' bash -c 'ldd --version 2>&1 | grep -qi "musl libc"'
check 'OpenRC PID 1' bash -c '[[ $(cat /proc/1/comm) == init ]] && command -v rc-status >/dev/null'
check 'clang selected by profile' bash -c '[[ $(portageq envvar CC) == clang ]]'
check 'full LTO configured' bash -c 'grep -Eq "COMMON_FLAGS=.*-flto([[:space:]\"]|$)" /etc/portage/make.conf'
check 'KCFI enabled' kernel_option 'CONFIG_CFI=y'
check 'kernel Clang LTO enabled' kernel_option 'CONFIG_LTO_CLANG=y'
if (( ! HARDWARE_CANDIDATE )); then
  check 'unused Intel GPU driver disabled' kernel_option '# CONFIG_DRM_I915 is not set'
  check 'QEMU HDA codec built in' kernel_option 'CONFIG_SND_HDA_GENERIC=y'
  check 'virtio RNG built in' kernel_option 'CONFIG_HW_RANDOM_VIRTIO=y'
fi
check 'SELinux enforcing' bash -c '[[ $(getenforce) == Enforcing ]]'
check 'strict SELinux policy loaded' bash -c 'sestatus | grep -Eq "Loaded policy name:[[:space:]]+strict$"'
if (( HARDWARE_CANDIDATE )); then
  check 'Landlock active in kernel LSM stack' active_lsm landlock
  check 'Yama active in kernel LSM stack' active_lsm yama
  check 'Yama ptrace mode 2' bash -c '[[ $(sysctl -n kernel.yama.ptrace_scope 2>/dev/null) == 2 ]]'
fi
check 'installed udev rules have final SELinux labels' udev_rules_have_final_labels
check '/etc, /usr and /opt match strict SELinux file contexts' installed_paths_match_policy
for module in pipewire seatd xserver wayland; do
  check "strict $module policy module loaded" strict_module "$module"
done
check 'reviewed desktop runtime policy module loaded' strict_module desktop_runtime
check 'WirePlumber mmap limited to labeled configuration' wireplumber_map_scope
check 'reviewed Portage sandbox policy module loaded' strict_module portage_sandbox
check 'historical qa_local policy not loaded' bash -c \
  'modules=$(semodule -s strict -l) && ! grep -qx qa_local <<<"$modules"'
check 'root confined to sysadm_t' bash -c 'id -Z | grep -Eq "^sysadm_u:sysadm_r:sysadm_t(:|$)"'
check 'SELinux in boot LSM list' bash -c 'grep -Eq "(^| )lsm=[^ ]*selinux" /proc/cmdline'
check 'lockdown requested at boot' bash -c 'grep -q "lockdown=confidentiality" /proc/cmdline'
check 'no Xorg server package' absent_package 'x11-base/xorg-server-[0-9]*'
check 'no XWayland server package' absent_package 'x11-base/xwayland-[0-9]*'
check 'no PulseAudio daemon package' absent_package 'media-sound/pulseaudio-[0-9]*'
check 'no PulseAudio daemon split package' absent_package 'media-sound/pulseaudio-daemon-[0-9]*'
check 'no systemd init package' absent_package 'sys-apps/systemd-[0-9]*'
check 'PipeWire installed' present_package 'media-video/pipewire-[0-9]*'
check 'PipeWire sound server enabled' bash -c 'grep -qw sound-server /var/db/pkg/media-video/pipewire-*/USE'
check 'PipeWire ALSA bridge enabled' bash -c 'grep -qw pipewire-alsa /var/db/pkg/media-video/pipewire-*/USE'
check 'WirePlumber installed' present_package 'media-video/wireplumber-[0-9]*'
check 'sway installed' present_package 'gui-wm/sway-[0-9]*'
check 'foot installed' present_package 'gui-apps/foot-[0-9]*'
check 'pam_xdg installed' present_package 'sys-auth/pam_xdg-[0-9]*'
check 'desktop account in seat group' bash -c 'id -nG desktop | tr " " "\n" | grep -qx seat'
check 'desktop home is private' bash -c '[[ $(stat -c %a /home/desktop) == 700 ]]'
check '/home listing is private' bash -c '[[ $(stat -c %a /home) == 711 ]]'
check 'single-user home labels, login mapping, and SSH read boundary' home_boundary
check 'desktop XDG runtime directory is private and correctly labeled' runtime_labels
check 'ordinary SELinux logins are confined' bash -c 'semanage login -l | grep -Eq "^__default__[[:space:]]+user_u"'
check 'PAM SELinux session close configured' bash -c 'grep -Eq "^session[[:space:]]+required[[:space:]]+pam_selinux\.so[[:space:]]+close$" /etc/pam.d/system-login'
check 'PAM SELinux session open configured' bash -c 'grep -Eq "^session[[:space:]]+required[[:space:]]+pam_selinux\.so[[:space:]]+multiple[[:space:]]+open$" /etc/pam.d/system-login'
check 'no pending system-login PAM update' bash -c '! compgen -G "/etc/pam.d/._cfg*_system-login" >/dev/null'
check 'PAM runtime directory configured' bash -c 'grep -Eq "^-?session[[:space:]]+optional[[:space:]]+pam_xdg\.so[[:space:]]+notroot$" /etc/pam.d/system-login'
check 'PAM session umask is private' bash -c 'grep -Eq "^session[[:space:]]+optional[[:space:]]+pam_umask\.so[[:space:]]+umask=0077[[:space:]]+nousergroups" /etc/pam.d/system-login'
check 'current login umask is private' bash -c '[[ $(umask) == 0077 ]]'
check 'Portage configuration has no non-root owner' bash -c '! find /etc/portage -xdev ! -uid 0 -print -quit | grep -q .'
check 'Portage configuration is not group/other writable' bash -c '! find /etc/portage -xdev \( -type d -o -type f \) -perm /022 -print -quit | grep -q .'
check 'SELinux setup files have no non-root owner' bash -c '! find /root/selinux-setup -xdev ! -uid 0 -print -quit | grep -q .'
if (( ! HARDWARE_CANDIDATE )); then
  check 'DRM device available' test -e /dev/dri/card0
  check 'HDA audio device available' test -e /dev/snd/controlC0
else
  echo 'SKIP  actual GPU/audio device checks: matching physical PCI devices are not attached to this VM'
fi
check 'seatd running' running seatd
check 'seatd in OpenRC dependency tree' openrc_deptree_has_service seatd
check 'dbus running' running dbus-daemon
check 'auditd running' running auditd
check 'auditd in OpenRC dependency tree' openrc_deptree_has_service auditd
check 'kernel audit stream enabled with no lost records' bash -c \
  'auditctl -s | awk '\''$1 == "enabled" { enabled=$2 } $1 == "pid" { pid=$2 } $1 == "lost" { lost=$2 } END { exit !(enabled >= 1 && pid > 0 && lost == 0) }'\'''
check 'sshd running with reviewed first-include configuration' ssh_reviewed_config
check 'SSH password login disabled' ssh_reviewed_setting PasswordAuthentication no
check 'SSH keyboard-interactive login disabled' ssh_reviewed_setting KbdInteractiveAuthentication no
check 'SSH root key login only' ssh_reviewed_setting PermitRootLogin prohibit-password
check 'SSH requires public-key authentication' ssh_reviewed_setting AuthenticationMethods publickey
check 'SSH uses PAM session hooks' ssh_reviewed_setting UsePAM yes
check 'kernel pointer exposure restricted' bash -c '[[ $(sysctl -n kernel.kptr_restrict) == 2 ]]'
if ((FINAL_KERNEL)); then
  check 'strict kernel is running' bash -c '[[ $(uname -r) == *-strict ]]'
  check 'running kernel embeds its config' test -s /proc/config.gz
  check 'dm-crypt built into running kernel' kernel_option 'CONFIG_DM_CRYPT=y'
  check 'unsigned kernel module extension prohibited' bash -c \
    'zcat /proc/config.gz | grep -Eq "^(CONFIG_MODULE_SIG_FORCE=y|# CONFIG_MODULES is not set)$"'
  check 'hibernation disabled in running kernel' kernel_option '# CONFIG_HIBERNATION is not set'
  check 'no built-in kernel command line' kernel_option 'CONFIG_CMDLINE=""'
  check 'SELinux boot disable option removed' kernel_option '# CONFIG_SECURITY_SELINUX_BOOTPARAM is not set'
  check 'SELinux permissive toggle removed' kernel_option '# CONFIG_SECURITY_SELINUX_DEVELOP is not set'
fi

printf '%s checks failed\n' "$failures"
((failures == 0))
