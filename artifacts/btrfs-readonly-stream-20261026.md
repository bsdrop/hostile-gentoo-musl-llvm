# Read-only stream experiment and fs-verity failure · 2026-10-26 UTC

## Why verification order matters

The [in-image trial](btrfs-reflink-verified-rescue-20261026.md) checked the
signed stream SHA-256 and then read the same backing file again for
`btrfs receive`. A host writer could change that file between the two reads.
Feeding an unauthenticated stream to `btrfs receive` while computing its hash
would expose the filesystem parser to attacker-controlled input before the
hash comparison. The [Btrfs receive documentation](https://btrfs.readthedocs.io/en/latest/btrfs-receive.html)
warns that crafted incremental streams can create unwanted reflinks to files
already present in the receiving filesystem. This experiment kept the
signature-and-hash check **before** receive.

## fs-verity probe: fail closed

The host kernel was `7.2.11-1-cachyos` with `CONFIG_FS_VERITY=y` and built-in
Btrfs. The [kernel fs-verity API](https://docs.kernel.org/6.14/filesystems/fsverity.html)
makes a file read-only and checks each read against a Merkle tree. The tiny
[`verity-btrfs-file.c`](../scripts/verity-btrfs-file.c) ioctl wrapper compiled
with `cc -O2 -Wall -Wextra -Werror`; a 22-byte Btrfs test file enabled
successfully, produced a SHA-256 fs-verity digest, and refused a one-byte
write with `EPERM`. The test file was then removed.

A disposable 20,240,404,480-byte reflink of the padded backup stream had
18.85 GiB shared and zero exclusive data bytes before fs-verity was enabled.
Its Merkle-tree build returned success. The measured fs-verity digest was
`1f7e4f05b46145b5f57577522dc907abe1c59a1a65608fb42d1b07e4117ef549`,
and a write returned `EPERM`. **Two later sequential reads failed with
`EIO`** before the signed SHA-256 could be checked. The kernel log reported
`FILE CORRUPTED` for inode 1084, first at byte 2,543,431,680: the wanted
block hash was
`dda8e6ce9d03e7534b59ebedfdadbcb19c8f5080415c80ee83450ef1048d16ee`,
which matched that block read from the untouched non-verity source; the
reported real hash was
`ad7facb2586fc6e966c004d7d1d16b024f5805ff7cb47c7a85dabd8b48892ca7`,
the SHA-256 of 4 KiB of zeros. A later isolated 4 KiB `pread` at that offset
returned the expected source bytes. The root cause of this inconsistent
large-file read is **unresolved**. No recovery VM was given the failed file.
It is retained as `FAILED-fsverity-stream-do-not-use.raw` outside every signed
bundle profile. The original canonical stream was not modified.

Enabling fs-verity also caused the host kernel to set the Btrfs
`VERITY` `compat-ro` filesystem flag, as recorded in the kernel log. This is
a disk-format compatibility consideration for older rescue kernels; the
canonical signed backup files remain readable on the current host. Do not
enable fs-verity on a canonical recovery file or assume this large-file path
works from the small-file result alone.

## Read-only Btrfs snapshot

A separate plain reflink of the original padded stream was placed in a
dedicated Btrfs subvolume, then snapshotted read-only. Both the staging
subvolume and `recovery-stream-readonly-20261026` snapshot had `ro=true`;
the unprivileged owner could not delete the staging subvolume on this mount.
The snapshot's `stream.raw` shared all 18.85 GiB of data extents, and a write
failed with `Read-only file system`. Hashing exactly 20,240,404,268 bytes
matched the signed stream SHA-256
`e40f61fb4825ecb23980fbe8fa1b6e44bea2cefeecfd1e4e1a33fd7e8cf0376f`.

## Signed VM and cold receiver check

The existing own-db-signed `Rescue-Verified.efi` was booted from reflinked
root and ESP images under the copied enrolled OVMF varstore. The VM had one
vCPU, `nice 10`, host affinity CPUs 4–5, no network, and a private serial
LUKS unlock. All three original Gentoo VMs remained running. The snapshot
file was presented as read-only `/dev/vdd`; the guest reported `getro=1`
and size 20,240,404,480. Its embedded Ed25519 verifier checked the signature
and all 20,240,404,268 stream bytes, returning **0**.

The guest mounted an empty 32 GiB Btrfs target, UUID
`2bb4be8e-2cca-4c30-a711-8420dd983748`, with `nosuid,nodev,noexec`.
`btrfs receive -e` returned **0**. The new read-only subvolume was ID 256,
UUID `69fcf091-f4eb-d94c-8f99-a13016bd6c18`, with Received UUID
`c3037622-76fb-454b-9ffa-63c69be40655`, matching the source snapshot.
Inside the guest, `world` and `fstab` had their previously pinned SHA-256
values. The target was synced and unmounted, the test LUKS mapping closed,
and the VM powered off cleanly.

The host reopened the receiver through a read-only loop device. The
subvolume still had `ro=true`; `world`, the RX 9060 XT license and `fstab`
hashes were
`f45a001ac88db04689bd812bf8fa6051699fab67b7e6dd0e20de2d7ec07e8fce`,
`743ba7547276973d5986cd1bda39829d59403a6825f3c759f987caa12782e747`
and `5f9aa79495c89cf285aaf4d59835c7f4a61f889a7243b5af99b891f1b6c0038c`.
`/etc/gshadow` remained `0:42`, mode `0440`, with
`security.selinux=system_u:object_r:shadow_t`. The loop was unmounted and
detached.

The snapshot guards against ordinary writes to that path while the trusted
host serves it to QEMU. A host administrator can change the subvolume's
read-only property or replace the path before QEMU opens it, so this is not
a cryptographic defense against a compromised host. The signed initramfs
still authenticates the stream before receive. Full protection against a
host-side writer requires a trusted read-only medium or a guest-side
authenticated block layer with a signed root hash.

## Bundle refresh

The previous signed bundle remains intact. A separate
`gentooshit-backup-validation-20261026-v3` directory uses same-filesystem
reflinks for the 18 canonical files, refreshes the source tar and recovery
procedure with this result, and receives a new detached Ed25519 signature.
The exact 18-file profile and every file digest are checked after signing.
The failed fs-verity file, read-only snapshot and mutable receiver images
are experimental and remain outside that signed canonical set.
