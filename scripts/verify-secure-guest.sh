#!/usr/bin/env bash
# Run as root inside the encrypted, UKI-booted guest after unlocking LUKS.
set -u
[[ $EUID -eq 0 ]] || { echo 'Run as root in the encrypted guest' >&2; exit 2; }
case "${1:-}" in
  "") AB_MODE=0 RESTORED_MODE=0 ;;
  --ab) AB_MODE=1 RESTORED_MODE=0 ;;
  --restored) AB_MODE=0 RESTORED_MODE=1 ;;
  *) echo "Usage: $0 [--ab|--restored]" >&2; exit 2 ;;
esac
[[ $# -le 1 ]] || { echo "Usage: $0 [--ab|--restored]" >&2; exit 2; }
LUKS_DEVICE=/dev/vda2
if ((AB_MODE)); then
  [[ "${GENTOO_UKI_A_SHA256:-}" =~ ^[0-9a-f]{64}$ &&
     "${GENTOO_UKI_B_SHA256:-}" =~ ^[0-9a-f]{64}$ &&
     "$GENTOO_UKI_A_SHA256" != "$GENTOO_UKI_B_SHA256" ]] || {
    echo 'A/B verification requires distinct GENTOO_UKI_A_SHA256 and GENTOO_UKI_B_SHA256' >&2; exit 2
  }
  B_ROOT_SUBVOL=${GENTOO_UKI_B_ROOT_SUBVOL:-@}
  [[ ( $B_ROOT_SUBVOL == @ || $B_ROOT_SUBVOL =~ ^@[A-Za-z0-9][A-Za-z0-9._-]{0,63}$ ) &&
     $B_ROOT_SUBVOL != @home && $B_ROOT_SUBVOL != @swap &&
     $B_ROOT_SUBVOL != @snapshots ]] || {
    echo 'GENTOO_UKI_B_ROOT_SUBVOL must be @ or a non-reserved direct top-level @NAME' >&2; exit 2
  }
fi
if ((RESTORED_MODE)); then
  for name in GENTOO_RESTORED_LUKS_DEVICE GENTOO_RESTORED_LUKS_UUID \
              GENTOO_RESTORED_ROOT_UUID GENTOO_RESTORED_ESP_UUID \
              GENTOO_RESTORED_ROOT_SUBVOL GENTOO_RESTORED_UKI_SHA256; do
    [[ -n ${!name:-} ]] || { echo "--restored requires $name" >&2; exit 2; }
  done
  [[ $GENTOO_RESTORED_LUKS_DEVICE == /dev/* &&
     -b $GENTOO_RESTORED_LUKS_DEVICE &&
     $GENTOO_RESTORED_LUKS_UUID =~ ^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$ &&
     $GENTOO_RESTORED_ROOT_UUID =~ ^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$ &&
     $GENTOO_RESTORED_ESP_UUID =~ ^[0-9A-F]{4}-[0-9A-F]{4}$ &&
     $GENTOO_RESTORED_ROOT_SUBVOL =~ ^@[A-Za-z0-9][A-Za-z0-9._-]{0,63}$ &&
     $GENTOO_RESTORED_ROOT_SUBVOL != @home &&
     $GENTOO_RESTORED_ROOT_SUBVOL != @swap &&
     $GENTOO_RESTORED_ROOT_SUBVOL != @snapshots &&
     $GENTOO_RESTORED_UKI_SHA256 =~ ^[0-9a-f]{64}$ ]] || {
    echo 'Malformed --restored device, UUID, subvolume, or UKI digest' >&2; exit 2
  }
  LUKS_DEVICE=$GENTOO_RESTORED_LUKS_DEVICE
fi
failures=0
check() {
  local label="$1"; shift
  if "$@"; then printf 'PASS  %s\n' "$label"; else printf 'FAIL  %s\n' "$label" >&2; failures=$((failures+1)); fi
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
efi_flag() {
  local name="$1" expected="$2" file
  file="$(find /sys/firmware/efi/efivars -maxdepth 1 -name "$name-*" -print -quit 2>/dev/null)"
  [[ -n "$file" && "$(od -An -tu1 -j4 -N1 "$file" | tr -d '[:space:]')" == "$expected" ]]
}
ssh_reviewed_config() {
  local main=/etc/ssh/sshd_config dir=/etc/ssh/sshd_config.d reviewed=/etc/ssh/sshd_config.d/99-hostile-vm.conf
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
encrypted_root_mount() {
  local source
  source="$(findmnt -no SOURCE /)" || return 1
  [[ "$(readlink -f "${source%%\[*}")" == "$(readlink -f /dev/mapper/cryptroot)" ]]
}
active_uki_slot() {
  local state current esp_guid entry
  state=$(efibootmgr -v) || return 1
  current=$(sed -n 's/^BootCurrent: \([0-9A-Fa-f]\{4\}\)$/\U\1/p' <<< "$state")
  [[ $current =~ ^[0-9A-F]{4}$ ]] || return 1
  esp_guid=$(blkid -s PARTUUID -o value "$(findmnt -no SOURCE /boot)") || return 1
  [[ $esp_guid =~ ^[0-9a-fA-F-]{36}$ ]] || return 1
  entry=$(grep -E "^Boot${current}\\*[[:space:]]" <<< "$state") || return 1
  [[ ${entry,,} == *"gpt,${esp_guid,,},"* ]] || return 1
  case $entry in
    *"\\EFI\\Gentoo\\A.efi") printf 'A\n' ;;
    *"\\EFI\\Gentoo\\B.efi") printf 'B\n' ;;
    *) return 1 ;;
  esac
}
active_restored_entry() {
  local state current order esp_guid entry
  state=$(efibootmgr -v) || return 1
  current=$(sed -n 's/^BootCurrent: \([0-9A-Fa-f]\{4\}\)$/\U\1/p' <<< "$state")
  order=$(sed -n 's/^BootOrder: \([0-9A-Fa-f,]*\)$/\U\1/p' <<< "$state")
  [[ $current =~ ^[0-9A-F]{4}$ && ${order%%,*} == "$current" &&
     $state != *'BootNext:'* ]] || return 1
  esp_guid=$(blkid -s PARTUUID -o value "$(findmnt -no SOURCE /boot)") || return 1
  [[ $esp_guid =~ ^[0-9a-fA-F-]{36}$ ]] || return 1
  entry=$(grep -E "^Boot${current}\\*[[:space:]]+GentooshitRestored[[:space:]]" <<< "$state") || return 1
  [[ ${entry,,} == *"gpt,${esp_guid,,},"* &&
     $entry == *'\EFI\Gentoo\Restored.efi' ]] || return 1
}
root_layout() {
  local fs subvol fstab_opts slot token rootflag_count expected_count
  local -a cmd_tokens
  fs="$(findmnt -no FSTYPE /)" || return 1
  grep -Eq "(^| )rootfstype=$fs( |$)" /proc/cmdline || return 1
  case "$fs" in
    ext4) [[ "$(findmnt -no FSROOT /)" == / ]] ;;
    btrfs)
      if ((RESTORED_MODE)); then
        subvol=$GENTOO_RESTORED_ROOT_SUBVOL
      elif ((AB_MODE)); then
        slot=$(active_uki_slot) || return 1
        subvol=@
        [[ $slot != B ]] || subvol=$B_ROOT_SUBVOL
      else
        subvol=@
      fi
      rootflag_count=0 expected_count=0
      read -r -a cmd_tokens < /proc/cmdline
      for token in "${cmd_tokens[@]}"; do
        [[ $token != rootflags=subvol=* ]] || rootflag_count=$((rootflag_count + 1))
        [[ $token != "rootflags=subvol=$subvol" ]] || expected_count=$((expected_count + 1))
      done
      [[ $rootflag_count -eq 1 && $expected_count -eq 1 ]] || return 1
      fstab_opts=$(awk '$2 == "/" && $3 == "btrfs" {print $4}' /etc/fstab)
      [[ "$(findmnt -no FSROOT /)" == "/$subvol" &&
         ",$fstab_opts," == *",subvol=$subvol,"* &&
         "$(findmnt -no FSTYPE /var/lib/gentooshit-swap)" == btrfs &&
         "$(findmnt -no FSROOT /var/lib/gentooshit-swap)" == /@swap ]] || return 1
      matchpathcon -V /var/lib/gentooshit-swap \
        /var/lib/gentooshit-swap/swapfile >/dev/null
      ;;
    *) return 1 ;;
  esac
}
encrypted_swap() {
  case "$(findmnt -no FSTYPE /)" in
    ext4) [[ "$(swapon --noheadings --show=NAME | tr -d '[:space:]')" == /var/swap ]] ;;
    btrfs) [[ "$(swapon --noheadings --show=NAME | tr -d '[:space:]')" == /var/lib/gentooshit-swap/swapfile ]] ;;
    *) return 1 ;;
  esac
}
btrfs_swap_service() {
  [[ -L /etc/runlevels/boot/gentooshit-btrfs-swap &&
     ! -e /etc/runlevels/boot/swap &&
     -L /run/openrc/started/gentooshit-btrfs-swap &&
     "$(readlink -f /etc/runlevels/boot/gentooshit-btrfs-swap)" == /etc/init.d/gentooshit-btrfs-swap ]] &&
  matchpathcon -V /etc/init.d/gentooshit-btrfs-swap >/dev/null
}
esp_layout() {
  [[ "$(findmnt -no FSTYPE /boot)" == vfat && -s /boot/EFI/BOOT/BOOTX64.EFI ]] || return 1
  local path
  [[ -z "$(find /boot -mindepth 1 -type l -print -quit)" ]] || return 1
  while IFS= read -r -d '' path; do
    case "${path#/boot/}" in
      EFI/BOOT/BOOTX64.EFI|loader/random-seed|loader/boot-secret-mixin) ;;
      EFI/Gentoo/A.efi|EFI/Gentoo/B.efi) ((AB_MODE)) || return 1;;
      EFI/Gentoo/Restored.efi) ((RESTORED_MODE)) || return 1;;
      *) return 1;;
    esac
  done < <(find /boot -mindepth 1 -type f -print0)
  while IFS= read -r -d '' path; do
    case "${path#/boot/}" in
      EFI|EFI/BOOT|loader) ;;
      EFI/Gentoo) ((AB_MODE || RESTORED_MODE)) || return 1;;
      *) return 1;;
    esac
  done < <(find /boot -mindepth 1 -type d -print0)
  [[ -f /boot/EFI/BOOT/BOOTX64.EFI && ! -L /boot/EFI/BOOT/BOOTX64.EFI &&
     $(stat -c %u /boot/EFI/BOOT/BOOTX64.EFI) == 0 ]] || return 1
  (( (8#$(stat -c %a /boot/EFI/BOOT/BOOTX64.EFI) & 8#77) == 0 )) || return 1
  if ((AB_MODE)); then
    [[ -n $(active_uki_slot) ]] || return 1
    for path in /boot/EFI/Gentoo/A.efi /boot/EFI/Gentoo/B.efi; do
      [[ -f "$path" && ! -L "$path" &&
         "$(stat -c %u "$path")" == 0 ]] || return 1
      (( (8#$(stat -c %a "$path") & 8#77) == 0 )) || return 1
    done
    local fallback_sha
    fallback_sha=$(sha256sum /boot/EFI/BOOT/BOOTX64.EFI | cut -d' ' -f1)
    [[ "$(sha256sum /boot/EFI/Gentoo/A.efi | cut -d' ' -f1)" == "$GENTOO_UKI_A_SHA256" &&
       "$(sha256sum /boot/EFI/Gentoo/B.efi | cut -d' ' -f1)" == "$GENTOO_UKI_B_SHA256" &&
       ( "$fallback_sha" == "$GENTOO_UKI_A_SHA256" || "$fallback_sha" == "$GENTOO_UKI_B_SHA256" ) ]]
  elif ((RESTORED_MODE)); then
    local restored=/boot/EFI/Gentoo/Restored.efi
    [[ -f $restored && ! -L $restored && $(stat -c %u "$restored") == 0 ]] &&
    (( (8#$(stat -c %a "$restored") & 8#77) == 0 )) &&
    [[ $(sha256sum /boot/EFI/BOOT/BOOTX64.EFI | cut -d' ' -f1) == "$GENTOO_RESTORED_UKI_SHA256" &&
       $(sha256sum "$restored" | cut -d' ' -f1) == "$GENTOO_RESTORED_UKI_SHA256" ]]
  fi
}
check 'UEFI Secure Boot enabled' efi_flag SecureBoot 1
check 'firmware SetupMode off' efi_flag SetupMode 0
check 'firmware platform key present' bash -c 'compgen -G "/sys/firmware/efi/efivars/PK-*" >/dev/null'
check 'firmware image trust database present' bash -c 'compgen -G "/sys/firmware/efi/efivars/db-*" >/dev/null'
if ((AB_MODE)); then
  check 'ESP has only two pinned UKI slots, fallback, and stub entropy files' esp_layout
elif ((RESTORED_MODE)); then
  check 'ESP has only the pinned restored UKI, fallback, and stub entropy files' esp_layout
  check 'restored UEFI entry is current and first in BootOrder' active_restored_entry
else
  check 'ESP has only the UKI and expected stub entropy files' esp_layout
fi
check 'LUKS2 root container' bash -c '[[ $(cryptsetup luksDump "$1" 2>/dev/null | awk "/^Version:/ {print \$2; exit}") == 2 ]]' _ "$LUKS_DEVICE"
check 'cryptroot mapping active' cryptsetup status cryptroot
check 'root mounted from cryptroot' encrypted_root_mount
check 'root filesystem and subvolume match signed command line' root_layout
check 'embedded LUKS UUID on command line' bash -c 'uuid=$(cryptsetup luksUUID "$1"); grep -Fq "rd.luks.uuid=$uuid" /proc/cmdline' _ "$LUKS_DEVICE"
check 'cryptroot name embedded on command line' bash -c 'uuid=$(cryptsetup luksUUID "$1"); grep -Fq "rd.luks.name=$uuid=cryptroot" /proc/cmdline' _ "$LUKS_DEVICE"
check 'resume disabled on command line' bash -c 'grep -Eq "(^| )noresume( |$)" /proc/cmdline'
check 'embedded root UUID on command line' bash -c 'uuid=$(blkid -s UUID -o value /dev/mapper/cryptroot); grep -Fq "root=UUID=$uuid" /proc/cmdline'
if ((RESTORED_MODE)); then
  check 'restored LUKS identity and mapper source' bash -c '
    [[ $(cryptsetup luksUUID "$1") == "$2" &&
       $(readlink -f "$(cryptsetup status cryptroot | sed -n "s/^[[:space:]]*device:[[:space:]]*//p")") == $(readlink -f "$1") ]]
  ' _ "$LUKS_DEVICE" "$GENTOO_RESTORED_LUKS_UUID"
  check 'restored filesystem and ESP UUIDs' bash -c '
    [[ $(blkid -s UUID -o value /dev/mapper/cryptroot) == "$1" &&
       $(blkid -s UUID -o value "$(findmnt -no SOURCE /boot)") == "$2" ]]
  ' _ "$GENTOO_RESTORED_ROOT_UUID" "$GENTOO_RESTORED_ESP_UUID"
fi
check 'only encrypted swapfile active' encrypted_swap
if [[ "$(findmnt -no FSTYPE /)" == btrfs ]]; then
  check 'Btrfs swap starts after localmount through the reviewed OpenRC service' btrfs_swap_service
fi
check 'kernel confidentiality lockdown active' bash -c 'grep -Fq "[confidentiality]" /sys/kernel/security/lockdown'
check 'running kernel embeds its config' test -s /proc/config.gz
kernel_build_tree=$(readlink -e "/lib/modules/$(uname -r)/build" 2>/dev/null || true)
check 'running release has an installed build tree' test -n "$kernel_build_tree"
check 'kernel build tree matches running config' bash -c '
  [[ -s "$1/.config" ]] && cmp -s "$1/.config" <(zcat /proc/config.gz) &&
  { grep -qx "# CONFIG_MODULES is not set" "$1/.config" || [[ -s "$1/Module.symvers" ]]; }
' _ "$kernel_build_tree"
check 'kernel module private key absent' bash -c '[[ ! -e "$1/certs/signing_key.pem" ]]' _ "$kernel_build_tree"
if zcat /proc/config.gz | grep -qx 'CONFIG_SYSTEM_TRUSTED_KEYS="certs/gentooshit_external_modules.pem"'; then
  check 'external module public cert available for rebuilds' bash -c \
    '[[ -s "$1/certs/gentooshit_external_modules.pem" ]] && openssl x509 -in "$1/certs/gentooshit_external_modules.pem" -checkend 0 -noout >/dev/null' _ "$kernel_build_tree"
fi
check 'final strict kernel release running' bash -c '[[ $(uname -r) == *-strict ]]'
check 'unsigned kernel module extension prohibited' bash -c \
  'zcat /proc/config.gz | grep -Eq "^(CONFIG_MODULE_SIG_FORCE=y|# CONFIG_MODULES is not set)$"'
if zcat /proc/config.gz | grep -qx '# CONFIG_MODULES is not set'; then
  check 'module-free kernel has no external trust anchor' bash -c \
    'zcat /proc/config.gz | grep -qx "CONFIG_SYSTEM_TRUSTED_KEYS=\"\""'
  check 'module-free kernel has no installed or loaded modules' bash -c \
    '[[ ! -s /proc/modules && -d "/lib/modules/$(uname -r)" && -z $(find "/lib/modules/$(uname -r)" -type f -name "*.ko*" -print -quit) ]]'
fi
check 'dm-crypt built into running kernel' bash -c 'zcat /proc/config.gz | grep -x "CONFIG_DM_CRYPT=y" >/dev/null'
check 'virtio RNG built into running kernel' bash -c 'zcat /proc/config.gz | grep -x "CONFIG_HW_RANDOM_VIRTIO=y" >/dev/null'
check 'hibernate disabled in running kernel' bash -c 'zcat /proc/config.gz | grep -x "# CONFIG_HIBERNATION is not set" >/dev/null'
check 'SELinux boot disable removed' bash -c 'zcat /proc/config.gz | grep -x "# CONFIG_SECURITY_SELINUX_BOOTPARAM is not set" >/dev/null'
check 'SELinux permissive toggle removed' bash -c 'zcat /proc/config.gz | grep -x "# CONFIG_SECURITY_SELINUX_DEVELOP is not set" >/dev/null'
check 'OpenRC running as PID 1' bash -c '[[ $(cat /proc/1/comm) == init ]] && command -v rc-status >/dev/null'
check 'no Xorg server installed' bash -c '! compgen -G "/var/db/pkg/x11-base/xorg-server-[0-9]*" >/dev/null'
check 'no XWayland server installed' bash -c '! compgen -G "/var/db/pkg/x11-base/xwayland-[0-9]*" >/dev/null'
check 'SELinux enforcing' bash -c '[[ $(getenforce) == Enforcing ]]'
check 'strict SELinux loaded' bash -c 'sestatus | grep -Eq "Loaded policy name:[[:space:]]+strict$"'
check '/etc, /usr and /opt match strict SELinux file contexts' installed_paths_match_policy
check 'WirePlumber mmap limited to labeled configuration' wireplumber_map_scope
for module in pipewire seatd xserver wayland; do
  check "strict $module policy module loaded" bash -c 'semodule -s strict -l | grep -qx "$1"' _ "$module"
done
for module in desktop_runtime portage_sandbox; do
  check "reviewed $module policy module loaded" bash -c 'semodule -s strict -l | grep -qx "$1"' _ "$module"
done
check 'historical qa_local policy not loaded' bash -c \
  'modules=$(semodule -s strict -l) && ! grep -qx qa_local <<<"$modules"'
check 'ordinary logins confined to user_u' bash -c 'semanage login -l | grep -Eq "^__default__[[:space:]]+user_u"'
check 'home mount, modes, login mapping, and SSH read boundary' home_boundary
check 'root login in sysadm_t' bash -c 'id -Z | grep -Eq "^sysadm_u:sysadm_r:sysadm_t(:|$)"'
check 'sshd running with reviewed first-include configuration' ssh_reviewed_config
check 'SSH password login disabled' ssh_reviewed_setting PasswordAuthentication no
check 'SSH keyboard-interactive login disabled' ssh_reviewed_setting KbdInteractiveAuthentication no
check 'SSH root key login only' ssh_reviewed_setting PermitRootLogin prohibit-password
check 'SSH requires public-key authentication' ssh_reviewed_setting AuthenticationMethods publickey
check 'SSH uses PAM session hooks' ssh_reviewed_setting UsePAM yes
printf '%s secure-guest checks failed\n' "$failures"
((failures == 0))
