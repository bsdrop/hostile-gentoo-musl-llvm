#!/usr/bin/env bash
# Run at the live ISO's serial root shell after a scoped 9p launcher starts.
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo 'Run as root in the live ISO' >&2; exit 1; }
mkdir -p /mnt/hostshare
if ! mountpoint -q /mnt/hostshare; then
  mount -t 9p -o trans=virtio,version=9p2000.L,ro hostshare /mnt/hostshare
fi
[[ -s /mnt/hostshare/authorized_keys ]] || { echo 'No authorized_keys in the scoped share' >&2; exit 1; }
install -d -m 700 /root/.ssh
install -m 600 /mnt/hostshare/authorized_keys /root/.ssh/authorized_keys
mkdir -p /etc/ssh/sshd_config.d
cat > /etc/ssh/sshd_config.d/99-live-key-only.conf <<'EOF'
PermitRootLogin prohibit-password
PasswordAuthentication no
KbdInteractiveAuthentication no
AuthenticationMethods publickey
AllowAgentForwarding no
X11Forwarding no
EOF
if ! grep -Eq '^Include[[:space:]]+/etc/ssh/sshd_config.d/\*' /etc/ssh/sshd_config; then
  sed -i '1i Include /etc/ssh/sshd_config.d/*.conf' /etc/ssh/sshd_config
fi
ssh-keygen -A
sshd -t
effective="$(sshd -T)"
grep -iqx 'passwordauthentication no' <<<"$effective"
grep -iqx 'kbdinteractiveauthentication no' <<<"$effective"
grep -iqx 'authenticationmethods publickey' <<<"$effective"
rc-service sshd restart || rc-service sshd start
echo 'Live SSH ready with public-key authentication only.'
ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub -E sha256
