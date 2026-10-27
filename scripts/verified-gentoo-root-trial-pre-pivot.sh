#!/bin/sh
# Sourced after Dracut's SELinux pre-pivot hook.
if [ ! -r /sys/fs/selinux/enforce ]; then
    mount -t selinuxfs selinuxfs /sys/fs/selinux ||
        die 'Cannot inspect SELinux enforcement after policy loading'
fi
if ! grep -Eq '^/dev/mapper/gentooshit-verified-root[[:space:]]+/sysroot[[:space:]]+ext4[[:space:]]+ro[,[:space:]]' /proc/mounts ||
   [ ! -f /sysroot/etc/selinux/config ] ||
   [ ! -e /sysroot/sbin/init ] ||
   [ ! -r /sys/fs/selinux/enforce ] ||
   [ "$(cat /sys/fs/selinux/enforce)" != 1 ]; then
    die 'Verified Gentoo root or enforcing SELinux policy is missing'
fi
if ! grep -qx 'SELINUX=enforcing' /sysroot/etc/selinux/config ||
   ! grep -qx 'SELINUXTYPE=strict' /sysroot/etc/selinux/config; then
    die 'Verified Gentoo root does not require enforcing strict policy'
fi
if ! veritysetup status gentooshit-verified-root |
     grep -Eq '^[[:space:]]*status:[[:space:]]+verified[[:space:]]*$'; then
    die 'Verified Gentoo root mapping is no longer healthy'
fi
if [ -f /etc/gentooshit-verified-root/service-v1.manifest ]; then
    /usr/bin/mount-verified-gentoo-state-trial.sh ||
        die 'Encrypted writable state failed; refusing normal pivot'
    warn 'Verified Gentoo root, enforcing SELinux and separate state passed pre-pivot gates'
    return 0
fi
warn 'Full Gentoo image and enforcing SELinux policy passed; normal pivot remains disabled'
emergency_shell -n verified-gentoo-root 'Inspect the verified full-root trial'
die 'Full-root trial ended; refusing an unreviewed normal pivot'
