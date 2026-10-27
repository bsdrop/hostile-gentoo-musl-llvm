#!/bin/sh
# Sourced by Dracut. Fail closed; the original writable Btrfs root is never a fallback.
if ! /usr/bin/open-verified-gentoo-root-trial.sh; then
    die 'Full-root dm-verity trial failed; refusing the writable Btrfs root'
fi
root=block:/dev/mapper/gentooshit-verified-root
fstype=ext4
rflags=ro,noload
rootok=1
export root fstype rflags rootok
