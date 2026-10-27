#!/bin/sh
# Sourced before Dracut loads the verified root's strict SELinux policy.
/usr/bin/prepare-physical-verity-resolver-service.sh ||
    die 'Physical verified resolver preparation failed; refusing pivot'
