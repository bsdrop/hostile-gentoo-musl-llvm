# Verified root image boot probe · 2026-10-27 UTC

## Purpose and fixture

The current normal Btrfs A/B root is writable. A reflink of it saves space
for VM trials but cannot authenticate the root at the next boot. This probe
tests the different mechanism needed for that property: mounting a filesystem
**through** a dm-verity mapping whose root hash is held outside the writable
image and hash tree. It is a small filesystem fixture, not a bootable Gentoo
root or a completed A/B update.

The host created a 32 MiB ext4 image with 4 KiB filesystem blocks, containing
`/etc/gentooshit-release` and `/usr/lib/probe.txt`. `veritysetup format` made
a separate format-1 SHA-256 tree with 4 KiB data and hash blocks, no on-disk
superblock, and 8,192 data blocks. The tree has 65 blocks (266,240 bytes).
The recorded salt is
`cdf060717243c3ec41161c094fa4934db2ce361eb91ef45bd2aea5827cf75bcb`;
the root hash is
`6fed90e6adbe790f49d303c1b844700e9a94a897f1357adfe350f2972fb4cbdd`.
SHA-256 of the pristine data file is
`fc94e1d4c71c24f6594fefc27f5e76359bcb220ea35b54654715879ea0f6530c`;
the hash tree file is
`dfa486f376aefea3b68ccdd9387f951afa8ad5f03deacba83621ba212999a46a`.
The files remain in ignored `qemu-run/verity-root-image-trial-20261027/`.

Host `veritysetup verify` accepted those two files. A same-filesystem
`cp --reflink=always` copy of the data file had its byte at offset 1024
flipped; verification against the **unchanged** root hash and tree failed at
data block 0. The pristine file was not modified.

## Signed rescue VM read path

A reflinked, stopped V1 LUKS2/Btrfs rescue root and a private copy of its
enrolled OVMF variable store booted the existing own-key-signed
`Rescue-Verity-V1-Checked.efi`, SHA-256
`3870b60c680d76810bc599d6f91d4070ff57581c463f6501a9b17ab18c192b96`.
The UKI uses `7.3.0-gentoo-u20261026V1-strict` with built-in dm-verity. It
stopped at its reviewed pre-mount rescue shell after unlocking its LUKS2
root. The **probe data and hash files were separate, read-only Virtio disks**,
not files inside that LUKS2 root. QEMU had one vCPU, no network, nice level
10 and affinity limited to host CPUs 4 and 5. The five pre-existing VMs were
left running.

With the root hash and salt entered at that rescue shell, `veritysetup open`
created `/dev/mapper/gentoo-probe`. The guest mounted it as ext4 read-only
and read both fixture files. `veritysetup status` reported `verified` and
`readonly`, with the recorded root hash and `/dev/vdc` data plus `/dev/vdd`
hash devices. The guest then unmounted and closed the mapping, and only the
disposable VM powered off.

The relevant rescue-shell commands, with `SALT` and `ROOT_HASH` set to the
recorded values above, were:

```sh
veritysetup --no-superblock --format=1 --hash=sha256 \
  --data-block-size=4096 --hash-block-size=4096 --data-blocks=8192 \
  --salt="$SALT" open /dev/vdc gentoo-probe /dev/vdd "$ROOT_HASH"
mkdir -p /mnt/probe
mount -t ext4 -o ro /dev/mapper/gentoo-probe /mnt/probe
cat /mnt/probe/etc/gentooshit-release
veritysetup status gentoo-probe
```

A second boot attached the one-byte-corrupted reflink as `/dev/vdc`, retaining
the same tree and root hash. Mapping creation succeeded; the **first mount
read** produced `device-mapper: verity: ... data block 0 is corrupted` and a
buffer I/O error. ext4 did not mount, and `veritysetup status` reported
`corrupted`. The disposable VM then powered off. This is the important
read-time behavior: successful mapping creation alone does not authenticate
every block. The kernel rejects a changed block when it is read. The initial
fixture had 1 KiB ext4 blocks and failed to mount even with a verified
mapping; rebuilding it with 4 KiB ext4 blocks resolved that unrelated kernel
compatibility error.

## Boundary still open

The fixed root hash was typed interactively. It was **not** embedded in the
signed UKI. The data and hash disks were not inside LUKS2, and the small
image had no Gentoo userspace, strict SELinux policy, package database or
writable-state split. This demonstrates kernel dm-verity behavior under the
signed rescue boot, not a verified production root or a physical host boot.
The pre-mount rescue shell ran before the normal root's strict SELinux policy
could be loaded.
The [verified-root design](../docs/16-verified-root.md) records the missing
integration steps before it can replace the writable Btrfs A/B root.
