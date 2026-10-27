#!/bin/sh
# Sourced by Dracut before its root-mount hooks. Never pivot to the old root.
if /usr/bin/open-verified-root-probe.sh; then
    emergency_shell -n verified-root 'Verified image probe passed; normal root pivot is disabled'
    die 'Verified-root probe ended; refusing the unverified normal root'
fi
die 'Verified-root probe failed; refusing the unverified normal root'
