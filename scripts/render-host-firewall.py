#!/usr/bin/env python3
"""Render a scoped nftables host-ingress policy; never apply it implicitly."""

import argparse
import ipaddress
import re
import sys


INTERFACE = re.compile(r"[A-Za-z0-9_.-]{1,15}\Z")


def interface(value: str) -> str:
    if not INTERFACE.fullmatch(value) or value == "lo":
        raise argparse.ArgumentTypeError("uplink must be a literal Linux interface name other than lo")
    return value


def network(value: str, version: int) -> str:
    try:
        parsed = ipaddress.ip_network(value, strict=True)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error
    if parsed.version != version or parsed.prefixlen == 0:
        raise argparse.ArgumentTypeError(f"expected a non-/0 IPv{version} management network")
    if parsed.network_address.is_multicast or parsed.network_address.is_unspecified:
        raise argparse.ArgumentTypeError("management network cannot be multicast or unspecified")
    return str(parsed)


def nft_set(values: list[str], quote: bool = False) -> str:
    entries = [f'"{value}"' if quote else value for value in sorted(set(values))]
    return "{ " + ", ".join(entries) + " }"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--uplink", action="append", type=interface, required=True,
                        help="physical ingress interface; repeat for each uplink")
    parser.add_argument("--ssh-source-v4", action="append", default=[],
                        type=lambda value: network(value, 4), help="allowed IPv4 CIDR; repeat as needed")
    parser.add_argument("--ssh-source-v6", action="append", default=[],
                        type=lambda value: network(value, 6), help="allowed IPv6 CIDR; repeat as needed")
    parser.add_argument("--ssh-port", type=int, default=22)
    parser.add_argument("--dhcp4", action="store_true", help="allow IPv4 DHCP client replies on uplinks")
    parser.add_argument("--dhcp6", action="store_true", help="allow IPv6 DHCP client replies on uplinks")
    parser.add_argument("--ipv6-ra", action="store_true", help="allow IPv6 router advertisements on uplinks")
    args = parser.parse_args()
    if not args.ssh_source_v4 and not args.ssh_source_v6:
        parser.error("at least one explicit SSH management CIDR is required")
    if not 1 <= args.ssh_port <= 65535:
        parser.error("--ssh-port must be in 1..65535")

    print("# Generated host ingress policy. Apply only after reviewing uplinks and management CIDRs.")
    print("# Owns only inet gentooshit_host; no global flush or forward hook.")
    print("destroy table inet gentooshit_host")
    print("table inet gentooshit_host {")
    print("    chain ingress {")
    print("        type filter hook input priority -10; policy accept;")
    print(f"        iifname {nft_set(args.uplink, quote=True)} jump uplink_input")
    print("    }")
    print("    chain uplink_input {")
    print("        ct state invalid counter drop")
    print("        ct state established,related accept")
    if args.dhcp4:
        print("        ip protocol udp udp sport 67 udp dport 68 accept")
    if args.dhcp6:
        print("        ip6 nexthdr udp udp sport 547 udp dport 546 accept")
    icmp6_types = ["destination-unreachable", "packet-too-big", "time-exceeded",
                   "parameter-problem", "nd-neighbor-solicit", "nd-neighbor-advert"]
    if args.ipv6_ra:
        icmp6_types.append("nd-router-advert")
    print(f"        icmpv6 type {{ {', '.join(icmp6_types)} }} accept")
    if args.ssh_source_v4:
        print(f"        ip saddr {nft_set(args.ssh_source_v4)} tcp dport {args.ssh_port} counter accept")
    if args.ssh_source_v6:
        print(f"        ip6 saddr {nft_set(args.ssh_source_v6)} tcp dport {args.ssh_port} counter accept")
    print("        counter drop")
    print("    }")
    print("}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
