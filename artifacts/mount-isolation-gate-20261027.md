# Read-only superblock and mount isolation · 2026-10-27

The root and ESP production gates now read `/proc/self/mountinfo` through
one shared parser. They require exactly one mount of the selected filesystem
in the verifier's mount namespace, with **both** VFS mount options and
superblock options set to `ro`. They compare that mount identity again after
the UKI, root/module or ESP/UEFI checks. Mountpoint matching and filesystem
type are exact; malformed or excessive mountinfo fails closed.

This closes a concrete gap: `mount --bind` followed by
`mount -o remount,bind,ro` makes the new mountpoint read-only while the
original filesystem can stay writable. The two flag layers and this bind
behavior are documented in [mount(8)](https://man7.org/linux/man-pages/man8/mount.8.html)
and [`proc_pid_mountinfo(5)`](https://man7.org/linux/man-pages/man5/proc_pid_mountinfo.5.html).

## Runtime trial

On the running PAMD5B Gentoo/OVMF VM, the historical private-namespace
read-only binds of `/` and `/boot` were rerun against the updated production
CLIs. Both now refused the candidate before file scanning with
`filesystem has another mount in this namespace`. The real `/` Btrfs root
and `/boot` vfat ESP remained writable and the five existing VMs stayed
running. A separate short-lived **actual read-only tmpfs mount** passed the
shared mountinfo parser; its VFS options began `ro,relatime` and its
superblock options began `ro,seclabel`. Synthetic tests cover a writable
superblock behind a read-only bind, a writable VFS mount, a second Btrfs
subvolume alias, a second read-only alias, a wrong filesystem and malformed
mountinfo.

The current production gates therefore require an offline target mounted
read-only at the filesystem level. A [later isolated LUKS2/Btrfs fixture](offline-release-pair-20261027.md)
passed the complete release-pair gate with a genuinely read-only superblock;
the same fixture rejected a read-only bind over a writable superblock. They
still cannot observe other mount namespaces, writes through a block device,
a hostile privileged process or later changes. A [stopped-image ESP clone](read-only-esp-full-gate-20261027.md)
subsequently passed the full ESP/UEFI gate with both vfat flag layers genuinely
read-only. That clone had already booted from its ESP; a physical read-only ESP
and firmware acceptance run are still required. The current gate requires
`BootCurrent` to name known A, so a separate rescue boot would need a
different reviewed boot-identity policy.
