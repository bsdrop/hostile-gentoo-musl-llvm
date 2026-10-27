#!/bin/sh
# Physical-profile probe stops after SELinux loads. No normal init yet.
if [ ! -r /sys/fs/selinux/enforce ]; then
    mount -t selinuxfs selinuxfs /sys/fs/selinux ||
        die 'Cannot inspect physical verified-root SELinux enforcement'
fi
if ! grep -Eq '^/dev/mapper/gentooshit-physical-verified-root[[:space:]]+/sysroot[[:space:]]+ext4[[:space:]]+ro[,[:space:]]' /proc/mounts ||
   [ ! -f /sysroot/etc/selinux/config ] ||
   [ ! -e /sysroot/sbin/init ] ||
   [ "$(cat /sys/fs/selinux/enforce)" != 1 ]; then
    die 'Physical verified root or enforcing SELinux is absent'
fi
if ! grep -qx 'SELINUX=enforcing' /sysroot/etc/selinux/config ||
   ! grep -qx 'SELINUXTYPE=strict' /sysroot/etc/selinux/config; then
    die 'Physical verified root does not select strict Enforcing SELinux'
fi
if ! veritysetup status gentooshit-physical-verified-root |
     grep -Eq '^[[:space:]]*status:[[:space:]]+verified[[:space:]]*$'; then
    die 'Physical verified root mapping is unhealthy'
fi
warn 'PHYSICAL_VERITY_PROBE_PASS: ext4 dm-verity root and strict Enforcing SELinux before pivot'
die 'Physical verified-root probe ended before normal init'
