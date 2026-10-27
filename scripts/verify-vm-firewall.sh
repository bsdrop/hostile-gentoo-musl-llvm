#!/usr/bin/env bash
# Run inside the installed QEMU guest over the pinned SSH connection.
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo 'Run as root' >&2; exit 1; }
grep -qi QEMU /sys/class/dmi/id/sys_vendor || { echo 'QEMU guest required' >&2; exit 1; }
command -v nft >/dev/null || { echo 'nftables executable missing' >&2; exit 1; }
[[ -s /etc/nftables.conf ]] || { echo 'VM firewall policy missing' >&2; exit 1; }
service_status=$(rc-status -a)
[[ -L /run/openrc/started/gentooshit-firewall ]] &&
grep -Eq '^[[:space:]]*gentooshit-firewall[[:space:]]+\[[[:space:]]*started' <<<"$service_status" || {
  echo 'gentooshit-firewall did not start' >&2; exit 1;
}
nft -c -f /etc/nftables.conf
for expected in 'input drop' 'forward drop' 'output accept'; do
  read -r chain policy <<<"$expected"
  chain_rules=$(nft list chain inet filter "$chain")
  grep -Eq "type filter hook $chain priority (filter|0); policy $policy;" \
    <<<"$chain_rules" || {
    echo "inet filter $chain is not policy $policy" >&2; exit 1;
  }
done
rules=$(nft list chain inet filter input)
grep -Eq 'ip saddr 10\.0\.2\.2 tcp dport 22 counter packets [1-9][0-9]* bytes [0-9]+ accept' <<<"$rules" || {
  echo 'No counted QEMU-gateway SSH acceptance' >&2; exit 1;
}
grep -Eq 'iifname "lo" accept' <<<"$rules" || { echo 'Loopback rule missing' >&2; exit 1; }
grep -Eq 'ct state established,related accept' <<<"$rules" || {
  echo 'Established connection rule missing' >&2; exit 1;
}
echo 'VM nftables: service active, policy valid, input/forward drop, QEMU SSH counted'
