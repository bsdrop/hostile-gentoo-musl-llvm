#!/bin/sh
# Sourced by Dracut. Never fall back to the writable Btrfs store.
if ! /usr/bin/open-physical-verity-root.sh; then
    die 'Physical dm-verity root failed; refusing the Btrfs store as root'
fi
root=block:/dev/mapper/gentooshit-physical-verified-root
fstype=ext4
rflags=ro,noload
rootok=1
export root fstype rflags rootok
