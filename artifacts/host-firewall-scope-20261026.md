# Scoped physical-host ingress policy trial, 2026-10-26 UTC

The physical host is currently running a libvirt VM and has an active
`virbr0` bridge. The QEMU-only fixture policy contains `flush ruleset`,
which would delete libvirt-managed rules if applied to that host. No host
firewall rule was changed in this trial.

[`render-host-firewall.py`](../scripts/render-host-firewall.py) now emits an
`inet gentooshit_host` table only after the operator supplies every uplink
interface and at least one explicit IPv4 or IPv6 SSH management CIDR. It
rejects `/0`, unspecified or multicast networks, malformed interface names,
and invalid ports. Its `destroy table` plus replacement is one nftables
transaction, so reloading changes only that project-owned table. There is
no global flush and **no forward hook**; libvirt remains responsible for
guest forwarding/NAT. The input base chain has policy accept and jumps to
a drop-ending chain only for the named uplinks. Other interfaces, including
a libvirt bridge, are untouched by this table. Existing nftables base chains
may still reject traffic accepted by this one.

The uplink chain permits established/related traffic, necessary ICMPv6
errors and neighbor discovery, then SSH only from the supplied management
CIDRs. DHCPv4, DHCPv6 and IPv6 router advertisements require explicit
`--dhcp4`, `--dhcp6` and `--ipv6-ra` switches. Those choices must match the
actual host's address and routing setup. Source CIDRs limit exposure but do
not authenticate a peer; SSH public-key authentication and the management
network's own anti-spoofing controls remain necessary. No real management
CIDR was selected or installed by this experiment.

`tests/host-firewall-netns.sh` created disposable user/network namespaces,
installed a sentinel table with a forward hook to represent another owner,
and applied the rendered policy twice. The sentinel table and forward hook
survived both applications; the project table had no forward chain. TCP
packet trials returned:

| Source and target | Result |
| --- | --- |
| Allowed IPv4 management source to uplink SSH | accepted |
| Other IPv4 source to uplink SSH | dropped |
| Allowed IPv4 source to another uplink port | dropped |
| Allowed IPv6 management source to uplink SSH | accepted |
| Other IPv6 source to uplink SSH | dropped |
| Simulated bridge-side source to bridge-side service | accepted |

The policy also passed `nft -c` with all three optional address-acquisition
switches enabled. Negative CLI tests rejected a `/0` management range, an
injected interface string and port zero. The namespace test runs without
host root privileges and does not alter the host's actual nftables state.

This is a tested **policy renderer**, not a deployed physical-host firewall.
Before deployment, identify every uplink and the real management networks,
inspect other base chains, test IPv4/IPv6 from a separate management machine,
and verify libvirt DHCP, DNS, forwarding and NAT with its actual backend.
An out-of-band console and rollback path remain necessary while replacing
host network policy. The current VM firewall service still loads the
QEMU-only policy and must not be copied unchanged to the host.
