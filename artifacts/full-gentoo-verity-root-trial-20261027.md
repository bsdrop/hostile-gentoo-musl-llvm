# Full Gentoo dm-verity root trial · 2026-10-27 UTC

This is a disposable VM result, not an installed A/B profile. A complete
Gentoo file tree was copied into ext4, authenticated through dm-verity, mounted
as `/sysroot`, and used to load strict SELinux policy. The signed trial initrd
deliberately stops before `switch_root` because writable state and updates are
not yet designed. The normal A/B UKIs still boot writable Btrfs roots.

## Reflink staging and complete image

The stopped, positive V1 LUKS2 raw VM disk was copied with
`cp --reflink=always` on the same outer Btrfs filesystem. Only the disposable
copy was extended from 32 to 64 GiB. On its first rescue boot, the LUKS mapper
saw the new size and `btrfs filesystem resize max` expanded the decrypted
filesystem. The original disk and five pre-existing QEMU processes were not
changed. All new VMs used one vCPU, nice level 10 and host CPU affinity 4–5.

Inside the enlarged copy, `@restored` was snapshotted read-only as
`@verity-source-20261027`. A 32 GiB ext4 image without a journal was created
inside private `@verity-full-candidate`.
`rsync -aHAX --numeric-ids --one-file-system` enumerated 742,152 entries
and created 742,150, with a total logical file size of 19,950,653,023
bytes. A sample of `/etc/selinux/config`, `/usr/bin/bash`, and
`/home` retained matching owners, permissions, and SELinux labels; the image
used about 21 GiB. The image was unmounted, and `e2fsck -fn` completed all five
passes without a filesystem error. Both final files are root-owned mode 0600,
the containing subvolume is root-owned mode 0700 and `ro=true`.

The no-superblock, format-1, SHA-256 dm-verity tree uses 4 KiB data and hash
blocks over 8,388,608 data blocks. `veritysetup format` reported 66,053 hash
blocks and exactly 270,553,088 tree bytes. `veritysetup verify` reread the
whole image and exited 0. The [signed-initrd manifest](../config/verified-root/full-v1.manifest)
has SHA-256 `ab2f265b2c5f8d9b27fa3b58873f6333c24943892843477f3a5e0cd7e282fd06`.
Its root hash is
`ca1787d13f20f8ec2d77ed34322c51b0b24ee720954cd40fc8adde5bfb833309`;
the complete hash-tree file SHA-256 is
`dca952720e2d99dea0ec1424b9b64de00bf3b12f2524783cb40f87ff49bc3fe2`.
The tree-file digest is an early consistency check; the UKI-held root hash is
the dm-verity trust anchor.

## Signed boot path and positive result

The V1 kernel has `CONFIG_DM_VERITY=y`, `CONFIG_DM_BUFIO=y`, built-in ext4,
Btrfs, and loop support. The final Dracut initrd SHA-256 is
`9647723562773faf22a51d3979c62f9dbd43c662f67effdd5576b15ec7ef84d6`.
`lsinitrd` showed the exact root-owned manifest and scripts, plus `crypt`,
`btrfs`, and `selinux`; it had no private signing key or SSH login-key path.
The own-db-signed trial UKI SHA-256 is
`779d08ae59b3eb06443102df5b71b2c30de34a2a955b198cc7f84e9e6dc3939e`.
The independent [signed-UKI gate](../scripts/verify-signed-uki.py)
checked the exact UKI, kernel config, initrd, command line, sections, and VM
db certificate. The enrolled VM db certificate DER SHA-256 is
`34c2ece77113299ee7559664b2c46f30caaa333c75f091c6b6ec6183c95917b5`.
These are VM test identities, not physical-machine keys.

The signed command line identifies the encrypted Btrfs image store but has
`rootfstype=ext4 rootflags=noload ro`. The [trial opener](../scripts/open-verified-gentoo-root-trial.sh)
checks the embedded manifest, command-line selectors, LUKS and Btrfs UUIDs,
private read-only subvolume, file metadata and tree digest. It opens read-only
loops and a dm-verity mapping. The [pre-mount hook](../scripts/verified-gentoo-root-trial-pre-mount.sh)
then selects that mapping as the only root. The [pre-pivot hook](../scripts/verified-gentoo-root-trial-pre-pivot.sh)
runs after Dracut's SELinux loader and stops before normal init.

The positive VM unlocked LUKS2 and automatically mounted the complete ext4
image at `/sysroot` from `/dev/mapper/gentooshit-verified-root`. `/proc/mounts`
reported `ext4 ro,seclabel,...,norecovery`. Dracut logged `Loading SELinux
policy`; the hook mounted `selinuxfs` for inspection and read `enforce=1`.
The verified root's config contains `SELINUX=enforcing` and
`SELINUXTYPE=strict`. `veritysetup status` reported `verified`, `readonly`,
the embedded root hash and the expected two loop-backed files. The VM reached
the `verified-gentoo-root:/#` shell. Exiting it triggered a fatal refusal to
pivot into an unreviewed normal root. The VM was cleaned up and powered off.

## Negative and missing-hook boots

Each negative disk was another reflink of the **stopped, pristine** positive
raw image, with a separate OVMF varstore. None ran concurrently with another
copy carrying the same LUKS/Btrfs UUIDs.

- In the tree-negative clone, one byte of `root.hash` changed. Its size,
  root ownership, 0600 mode, and the candidate subvolume's final `ro=true`
  remained the same. Its SHA-256 became
  `f3d8b98edf3d7286f50ff7f31baec7d099565e66820bde7333e6f10a7624408a`.
  The same signed UKI took its fatal path; rerunning its embedded opener in
  the rescue shell reported `hash tree differs from signed manifest`.
  The mapping was inactive, loops absent, and `/sysroot` unmounted.
- In the data-negative clone, one byte of the first 4 KiB data block changed;
  the tree stayed intact and the image size and mode stayed fixed. The same
  signed UKI opened the mapping, but the kernel logged `data block 0 is
  corrupted`. ext4 could not read its superblock, so the hook rejected the
  root and Dracut took its fatal path. A transient `Resource busy` appeared
  while removing the just-failed mapping; the later rescue-shell check found
  the mapping inactive, loops absent, and `/sysroot` unmounted.
- A separate own-db-signed UKI, SHA-256
  `6699169e212b6e70cc8f344a3c2d85385de037bf972e406d4b0aeba301f7bd62`,
  carried the same fail-closed command line but an initrd with **no** verified
  root opener, manifest or hook. Dracut detected the underlying Btrfs format
  and attempted to mount it with the signed `noload` root flag. Btrfs rejected
  that option, leaving `/sysroot` unmounted and no verity mapping. This
  directly tests the hook-absent fallback boundary; the no-hook UKI is only a
  negative fixture and was never installed as a normal boot entry.

## Limit

This trial establishes a full image mount and enforcing-policy load in the
initrd. It does **not** prove a normal Gentoo service boot or safe writable
state. `/var`, `/home`, `/etc` changes, secrets and swap still need separate
encrypted and labeled storage or an explicitly reviewed overlay design.
Candidate creation, signed A/B publication, rollback after a failed normal
boot, anti-rollback freshness and physical Intel/AMD/NVIDIA hardware remain
unverified. Reflinks saved staging work and kept the negatives separate; they
are neither a signature nor an integrity root.
