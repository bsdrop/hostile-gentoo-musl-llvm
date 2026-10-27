# Verified Gentoo service boot on a reflinked VM disk

This is a disposable x86_64 QEMU trial. It does not change the ordinary A/B
boot slots or authorize use on a physical host. The first full-root trial
stopped before pivot; this one reached OpenRC and tested services with a
read-only, authenticated root.

## Inputs and trust boundary

- The stopped 64 GiB raw LUKS2 VM disk was copied with
  `cp --reflink=always --preserve=mode,ownership,timestamps`. The clone had
  the same 68,719,476,736 logical bytes and shared the source extents. No
  Gentoo reinstall was needed. Both copies retained LUKS UUID
  `391b7412-33d0-4387-a894-960de0ccd888`; they were never attached to the
  same guest at once. After the negative test, `btrfs filesystem du -s`
  showed 42.03 GiB of shared extents on each raw file, with only 2.04 MiB
  and 2.35 MiB exclusive, respectively.
- Inside the clone, `/var` and `/home` were copied from the read-only source
  subvolume into `@verity-state-v1` using `cp -a --reflink=always`. Btrfs
  reported 4.95 GiB of shared `/var` extents and zero exclusive data before
  writes. Owners, modes and SELinux xattrs were preserved. The new state
  subvolume root was labeled `system_u:object_r:mnt_t` and made 0700.
- The 32 GiB ext4 root image was also reflinked. Only its verified `fstab`
  was changed: `/` identifies the dm-verity mapping, while the initrd owns
  the `/var`, `/home` and `/tmp` mounts. The candidate lives in private,
  read-only Btrfs subvolume `@verity-service-v1` inside LUKS2.
- The [signed manifest](../config/verified-root/service-v1.manifest) fixes the
  LUKS and Btrfs UUIDs, candidate path, sizes, tree SHA-256, salt and root
  hash. The image has 8,388,608 data blocks of 4096 bytes; the tree is
  270,553,088 bytes. `veritysetup verify` read the entire image and exited 0.

| Item | SHA-256 or value |
| --- | --- |
| dm-verity root hash | `0008a8098c16a499d47bb977e15288bcf553405b41138ef267b8da22a233de64` |
| Hash-tree file SHA-256 | `f9c0ab29b5d1a34d057f6bd575d5604db194377801de59ea71d82d3108e101fd` |
| Salt | `6ab4c18ca168c30fcb62444f205d992d52fe767b11af7ace44c9c0f8585be1cb` |
| Final VM UKI SHA-256 | `1eeec5261b14bea416192c6032e65d3b8b4d8bf936af917418c086a63538d531` |
| Final initrd SHA-256 | `b6b42100200abddebb2a2deae1e1de8848ba165b16c817f703e3ec2954ffef98` |
| Enrolled VM db certificate DER SHA-256 | `34c2ece77113299ee7559664b2c46f30caaa333c75f091c6b6ec6183c95917b5` |

The UKI was signed with the VM's own db key, which remained outside the
guest disk and repository. `verify-signed-uki.py` checked its signature,
certificate pin, kernel, initrd and exact command line. As in the earlier
trial, the signed command line uses `rootfstype=ext4 rootflags=noload ro`
against the Btrfs store UUID. Without the signed opener, it cannot silently
fall back to the old writable Btrfs root.

## Boot and state gates

1. The [pre-mount opener](../scripts/open-verified-gentoo-root-trial.sh)
   checks the signed manifest, encrypted store, read-only candidate, tree
   digest, loop devices and dm-verity status before selecting its ext4 root.
2. Dracut mounts that mapping read-only. The signed
   [resolver hook](../scripts/prepare-verified-gentoo-resolver-trial.sh) runs
   before policy load, mounts `@verity-state-v1` separately, and binds its
   labeled DNS file over the one verified `/etc/resolv.conf` inode. It pins
   source identity, modes and mount flags.
3. Dracut loads the strict policy from the verified root. The
   [post-policy state gate](../scripts/mount-verified-gentoo-state-trial.sh)
   requires SELinux enforcement and exact labels, confirms the DNS bind,
   mounts `/var` and `/home` with `nosuid,nodev,noexec`, mounts the existing
   `@swap` subvolume under `/var/lib/gentooshit-swap` with the same flags,
   and mounts `/tmp` as a restricted 1 GiB tmpfs. Missing or altered state
   aborts pivot.
4. The final [pre-pivot hook](../scripts/verified-gentoo-root-trial-pre-pivot.sh)
   checks the dm-verity mapping and policy again, then permits `switch_root`.

The VM used one vCPU, 4 GiB RAM, host CPU affinity 4–5 and `nice 10`.
Existing long-running test VMs were left running. The final signed UKI
booted Gentoo OpenRC with:

```text
/                         /dev/mapper/gentooshit-verified-root  ext4   ro
/var                      /dev/mapper/cryptroot[@verity-state-v1/var]   btrfs  rw,nosuid,nodev,noexec
/home                     /dev/mapper/cryptroot[@verity-state-v1/home]  btrfs  rw,nosuid,nodev,noexec
/etc/resolv.conf          /dev/mapper/cryptroot[@verity-state-v1/var/lib/gentooshit-resolver/resolv.conf]  btrfs  rw,nosuid,nodev,noexec
/var/lib/gentooshit-swap  /dev/mapper/cryptroot[@swap]            btrfs  rw,nosuid,nodev,noexec
/tmp                      tmpfs                                    tmpfs  rw,nosuid,nodev,noexec
```

`getenforce` reported `Enforcing`; `veritysetup status` reported `verified`,
`readonly` and the root hash above. OpenRC started `auditd`, `dbus`,
`dhcpcd`, `sshd` and `gentooshit-btrfs-swap`. `/proc/swaps` showed the
2 GiB swapfile inside the encrypted `@swap` subvolume. DHCP rewrote the
labeled DNS file for `enp0s4`, and `getent ahostsv4 gentoo.org` resolved a
host address. The resolver bind and state file had the same device and inode,
and both showed `system_u:object_r:net_conf_t`.

## Failure test and remaining work

A second stopped-disk reflink was modified only in its writable state:
`resolv.conf` was renamed away. The same signed UKI authenticated the
dm-verity root, then the pre-policy state check reported the missing file
and entered Dracut's emergency shell. `/sysroot` was still the read-only
dm-verity ext4 mount; no state bind, OpenRC pivot or writable Btrfs-root
fallback occurred. Earlier full-root trials separately rejected changed
data and hash-tree bytes.

The complete VM service boot still logged a few strict-policy denials:
`udev_t` probing unlabeled backing image files and `nsfs`, plus `loadkeys_t`
on an initrc devpts node. OpenRC also warned that its legacy `mtab`
service could not write `/etc`, even though `/etc/mtab` was already a valid
symlink to `/proc/self/mounts`; the QEMU RTC service timed out. These need
targeted labeling or service-profile work, not a permissive policy or a
writable verified root.

This trial does not provide authenticated writable-state contents, freshness
against rollback to an older signed generation, a production update and
recovery path, or physical Intel/AMD/NVIDIA validation. Reflink saves copy
time and space; dm-verity plus the signed root hash provide read integrity.
The ordinary A/B profile remains writable until the verified-root path has
its own update, rollback, provisioning and hardware tests. `/home` shared
the root LUKS key in this VM clone; the earlier separate-key home trial has
not yet been integrated with verified-root boot.
Portage compilation also needs an explicitly reviewed executable build mount;
the trial keeps `/var` and `/tmp` `noexec` throughout service boot.
