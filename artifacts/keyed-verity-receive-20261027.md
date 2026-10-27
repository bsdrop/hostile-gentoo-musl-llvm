# Current root/home recovery through signed dm-verity · 2026-10-27 UTC

## Inputs and isolated boot

The [current paired root/home bundles](btrfs-keyed-full-restore-20261027.md)
and their [signed dm-verity sidecar](keyed-verity-sidecar-20261027.md) were
unchanged. The [rescue opener](../scripts/open-keyed-recovery-verity.sh)
authenticates that sidecar and reads each complete stream through a
read-only dm-verity mapping before reporting success. The V1 Gentoo kernel
has `CONFIG_DM_VERITY=y`. A new dracut initramfs included the opener and
trust files, plus `mkfs.btrfs` and `getfattr` for this receive trial. Its
SHA-256 is `875329e94ff0571f2deac939eb8f2a4b35477ff1e35689ee9dc21cc3442c54e6`.
The host checked the exported kernel config and six-input manifest, signed
the separate rescue UKI with its own `db` key, and verified its PE signature
and sections. The UKI SHA-256 is
`9ce99ebcfb680d72f55ce70af372cc2cbb76a3440ad2f658b68bc7ea3aea88e4`.
It did not replace either installed A/B UKI.

The VM used a same-filesystem reflink of a **stopped** V1 rescue root. That
clone initially shared all 20.32 GiB of root-image extents with its source
and had 0 B exclusive. A separate reflinked OVMF varstore passed the
own-key PK/KEK/db check before boot and again after shutdown. The VM had
one vCPU, host affinity CPUs 4–5, `nice 10`, 4 GiB RAM and no network. The
signed UKI booted to `rd.break=pre-mount`; six previously running Gentoo
VMs were left running.

The root and home data/hash files were presented as four distinct read-only
virtio disks. A separate, initially sparse 48 GiB raw image on the outer
encrypted Btrfs drive was the **only** new writable destination. The guest
checked its exact 51,539,607,552-byte size, read-write flag and absence of
a `blkid -p` signature before formatting it. The source disks reported the
exact signed sizes and read-only flags. `/dev/vdc` and `/dev/vdd` were root
data/hash; `/dev/vde` and `/dev/vdf` were home data/hash; `/dev/vdg` was
the blank destination. These device names are specific to this VM.

## Authentication and receive

The home opener authenticated all 10,149 stream bytes and returned 0. The
root opener authenticated all 20,188,620,973 stream bytes and returned 0.
Both mappings reported `verified` and `readonly` with the sidecar's pinned
root hashes. Only then was the blank destination formatted as a new LUKS2
volume with AES-XTS-plain64, a 512-bit key and Argon2id. Its UUID is
`b7c91584-1878-424f-ac21-756f334c20f5`. The nested Btrfs UUID is
`d33c73b2-d1cf-483c-97cf-95b3f430127a`. The test unlock key was
generated from the guest RNG in `/run` tmpfs. Its 64 bytes were later
preserved outside the repository in an owner-only host state directory for
the cold-boot check; SHA-256
`75620aa638e609dc4b8858a1b34b6dab6d501f9b162bb4058f06bd6293f05a69`.
Neither the key nor a key disk was embedded in the UKI.

The new Btrfs top level was mounted `nosuid,nodev,noexec` and empty. The
receiver read only the authenticated mappings, stopping at each Btrfs
stream's END marker:

```sh
btrfs receive -e /mnt/verityreceive < /dev/mapper/gentooshit-keyed-home
btrfs receive -e /mnt/verityreceive < /dev/mapper/gentooshit-keyed-root
```

Both commands exited 0. The resulting subvolumes remained `ro=true`:

| Received subvolume | Received UUID | Signed source snapshot |
| --- | --- | --- |
| `@home-backup-20261027` | `b7815332-16ef-ef4c-84e7-5f806941d846` | home |
| `keyed-root-20261027` | `874bf350-7423-604f-9469-db1ac3d796b7` | root |

The restored root `/etc/fstab` SHA-256 was
`a56b02ff8e8760109f4cf16100978187597acf3791b667cc42311fbd6748b6b4`;
`/var/lib/portage/world` was
`f45a001ac88db04689bd812bf8fa6051699fab67b7e6dd0e20de2d7ec07e8fce`.
The restored home `desktop/.ssh/authorized_keys` was
`da1097cd4252c98c48aaf41786912a468870f0350ae74b8531c99fd7ec3000ae`,
mode 0600 and UID/GID 1000. The home subvolume root was mode 0711/root;
`desktop` was mode 0700/UID 1000. SELinux xattrs included root
`/etc/shadow` as `shadow_t`, home root as `home_root_t`, desktop as
`user_home_dir_t`, and `authorized_keys` as `ssh_home_t`. After both
receives, both dm-verity statuses were still `verified` and `readonly`.

## Cold checks and scope

The guest synced and unmounted the target, closed its LUKS mapper, reopened
it with the tmpfs key and mounted Btrfs read-only. The two Received UUIDs,
file hashes and sampled SELinux labels still matched. It then closed the
target and both verity mappings and powered off normally. The destination
raw file occupied about 21 GiB of the outer encrypted Btrfs drive.

A **fresh second signed rescue VM** booted with a separate reflinked root
and own-key OVMF varstore. The disposable test key was attached as a
read-only 512-byte virtio disk; the guest checked the SHA-256 of its first
64 bytes against the private key fingerprint and opened only the 48 GiB
destination LUKS UUID above. A read-only Btrfs mount again showed both
received subvolumes, `ro=true`, the expected Received UUIDs, the same three
file hashes, `shadow_t` and `ssh_home_t`. That VM unmounted, closed LUKS and
powered off. Its OVMF varstore still passed the own-key gate afterward.

This trial proves a write-mode receive and a separate-boot readback of the
current root/home streams through the tested signed dm-verity rescue path.
The **scratch target places both snapshots under one disposable LUKS key**;
the earlier [full recovery trial](btrfs-keyed-full-restore-20261027.md)
tested distinct root and home keys and booted a restored OS. This trial did
not boot an installed OS from the new target or test physical firmware,
GPU drivers, host loss, or application consistency across the two source
snapshots. The host running QEMU and holding the signing key remains trusted.
