#!/bin/sh
# Dracut sources this before its SELinux policy loader.
if [ -f /etc/gentooshit-verified-root/service-v2.manifest ]; then
    /usr/bin/prepare-verified-gentoo-resolver-trial.sh ||
        die 'Verified Gentoo resolver preparation failed; refusing pivot'
fi
