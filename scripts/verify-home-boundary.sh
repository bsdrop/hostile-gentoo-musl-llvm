#!/usr/bin/env bash
# Audit root SSH custody and the single-user home boundary under strict policy.
set -euo pipefail
[[ $EUID -eq 0 && $(getenforce) == Enforcing ]] || {
  echo 'Expected root on an enforcing SELinux system' >&2; exit 1
}
sestatus | grep -Eq 'Loaded policy name:[[:space:]]+strict$'
[[ ! -L /root && ! -L /root/.ssh && ! -L /root/.ssh/authorized_keys ]]
[[ $(stat -c '%a %u:%g' /root) == '700 0:0' ]]
[[ $(stat -c '%a %u:%g' /root/.ssh) == '700 0:0' ]]
[[ $(stat -c '%a %u:%g' /root/.ssh/authorized_keys) == '600 0:0' ]]
matchpathcon -V /root /root/.ssh /root/.ssh/authorized_keys >/dev/null
[[ ! -L /home && ! -L /home/desktop && ! -L /home/desktop/.ssh ]]
[[ $(stat -c '%a %u:%g %C' /home) == \
   '711 0:0 system_u:object_r:home_root_t' ]]
[[ $(stat -c '%a %u:%g %C' /home/desktop) == \
   '700 1000:1000 user_u:object_r:user_home_dir_t' ]]
[[ $(stat -c '%a %u:%g %C' /home/desktop/.ssh) == \
   '700 1000:1000 user_u:object_r:ssh_home_t' ]]
matchpathcon -V /home /home/desktop /home/desktop/.ssh >/dev/null
[[ $(id -u desktop) == 1000 && $(id -g desktop) == 1000 ]]
logins=$(semanage login -l)
grep -Eq '^__default__[[:space:]]+user_u([[:space:]]|$)' <<<"$logins"
grep -Eq '^root[[:space:]]+sysadm_u([[:space:]]|$)' <<<"$logins"
! grep -Eq '^[^[:space:]#]+[[:space:]]+unconfined_u([[:space:]]|$)' <<<"$logins"
[[ $(getsebool httpd_enable_homedirs) == 'httpd_enable_homedirs --> off' ]]
[[ $(getsebool httpd_read_user_content) == 'httpd_read_user_content --> off' ]]
# New Btrfs roots carry this marker. Older trial roots did not split /home.
if [[ -e /etc/gentooshit-home-layout ]]; then
  [[ ! -L /etc/gentooshit-home-layout &&
     $(stat -c '%a %u:%g' /etc/gentooshit-home-layout) == '600 0:0' &&
     $(cat /etc/gentooshit-home-layout) == btrfs-home-v1 ]]
  home_entry=$(awk '$2 == "/home" { print $1, $3, $4; count++ }
                    END { if (count != 1) exit 1 }' /etc/fstab)
  read -r home_device home_fs home_options <<<"$home_entry"
  [[ $home_device == UUID="$(blkid -s UUID -o value /dev/mapper/cryptroot)" &&
     $home_fs == btrfs && ",$home_options," == *',subvol=@home,'* &&
     ",$home_options," == *',nosuid,'* && ",$home_options," == *',nodev,'* ]]
  mountpoint -q /home
  [[ $(findmnt -no FSROOT /home) == /@home &&
     $(findmnt -no FSTYPE /home) == btrfs ]]
  home_source=$(findmnt -no SOURCE /home)
  [[ $(readlink -f "${home_source%%\[*}") == $(readlink -f /dev/mapper/cryptroot) ]]
  # This launcher hides @home for ordinary Portage operations. Its presence
  # does not make a privileged ebuild unable to reopen the encrypted device.
  launcher=/usr/local/sbin/gentooshit-emerge
  [[ -f $launcher && ! -L $launcher &&
     $(stat -c '%a %u:%g' "$launcher") == '700 0:0' ]]
  matchpathcon -V "$launcher" >/dev/null
  "$launcher" --check >/dev/null
fi
# sshd needs the separate ssh_home_t key type, not read access to user_home_t.
rules=$(sesearch -A -s sshd_t -t user_home_t -c file -p read)
[[ -z $rules ]]
echo 'PASS  single-user home mount, login, and SSH read boundary'
