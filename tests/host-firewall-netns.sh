#!/usr/bin/env bash
# Real packet trial in disposable user/network namespaces; never touches host nftables.
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
if [[ ${1:-} != --inside ]]; then
    [[ $# -eq 0 ]] || { echo "Usage: $0" >&2; exit 2; }
    exec unshare -Urn "$0" --inside
fi
[[ $# -eq 1 ]] || exit 2
policy=$(mktemp)
ready=$(mktemp)
client_pid='' server_pid=''
cleanup() {
    [[ -z $server_pid ]] || kill "$server_pid" 2>/dev/null || true
    [[ -z $client_pid ]] || kill "$client_pid" 2>/dev/null || true
    rm -f "$policy" "$ready"
}
trap cleanup EXIT

python3 "$REPO/scripts/render-host-firewall.py" --uplink wan0 \
    --ssh-source-v4 192.0.2.10/32 --ssh-source-v6 2001:db8:100::10/128 > "$policy"
nft -c -f "$policy"
nft add table inet libvirt_sentinel
nft add chain inet libvirt_sentinel forward '{ type filter hook forward priority filter; policy accept; }'
nft -f "$policy"
nft -f "$policy" # Reapply without changing another owner's table.
nft list chain inet libvirt_sentinel forward | grep -q 'hook forward'
! nft list chain inet gentooshit_host forward >/dev/null 2>&1

unshare -n sleep 30 &
client_pid=$!
ip link add wan0 type veth peer name client0
ip link set client0 netns "$client_pid"
ip link add virbr0 type veth peer name guest0
ip link set guest0 netns "$client_pid"
ip addr add 192.0.2.1/24 dev wan0
ip -6 addr add 2001:db8:100::1/64 dev wan0 nodad
ip addr add 198.51.100.1/24 dev virbr0
ip link set wan0 up
ip link set virbr0 up
nsenter -t "$client_pid" -n ip link set lo up
nsenter -t "$client_pid" -n ip addr add 192.0.2.10/24 dev client0
nsenter -t "$client_pid" -n ip addr add 192.0.2.20/24 dev client0
nsenter -t "$client_pid" -n ip -6 addr add 2001:db8:100::10/64 dev client0 nodad
nsenter -t "$client_pid" -n ip -6 addr add 2001:db8:100::20/64 dev client0 nodad
nsenter -t "$client_pid" -n ip addr add 198.51.100.10/24 dev guest0
nsenter -t "$client_pid" -n ip link set client0 up
nsenter -t "$client_pid" -n ip link set guest0 up

python3 - "$ready" <<'PY' &
import socket
import sys
import time

sockets = []
for family, address, port in (
    (socket.AF_INET, "192.0.2.1", 22),
    (socket.AF_INET, "192.0.2.1", 23),
    (socket.AF_INET6, "2001:db8:100::1", 22),
    (socket.AF_INET, "198.51.100.1", 23),
):
    server = socket.socket(family, socket.SOCK_STREAM)
    server.bind((address, port))
    server.listen(8)
    sockets.append(server)
with open(sys.argv[1], "w", encoding="ascii") as marker:
    marker.write("READY\n")
time.sleep(20)
PY
server_pid=$!
for _ in $(seq 1 40); do
    grep -q READY "$ready" && break
    sleep 0.1
done
grep -q READY "$ready"

probe() {
    nsenter -t "$client_pid" -n python3 - "$@" <<'PY'
import socket
import sys

source, target, port, expected = sys.argv[1:]
family = socket.AF_INET6 if ":" in source else socket.AF_INET
sock = socket.socket(family, socket.SOCK_STREAM)
sock.settimeout(0.7)
sock.bind((source, 0))
try:
    sock.connect((target, int(port)))
    actual = "allow"
except OSError:
    actual = "deny"
finally:
    sock.close()
if actual != expected:
    raise SystemExit(f"{source} -> {target}:{port}: got {actual}, expected {expected}")
print(f"{source} -> {target}:{port}: {actual}")
PY
}
probe 192.0.2.10 192.0.2.1 22 allow
probe 192.0.2.20 192.0.2.1 22 deny
probe 192.0.2.10 192.0.2.1 23 deny
probe 2001:db8:100::10 2001:db8:100::1 22 allow
probe 2001:db8:100::20 2001:db8:100::1 22 deny
probe 198.51.100.10 198.51.100.1 23 allow
nft list chain inet libvirt_sentinel forward | grep -q 'hook forward'
echo 'Scoped host ingress and libvirt rule preservation passed in isolated namespaces.'
