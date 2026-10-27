# Keyed root/home/verity off-device copy · 2026-10-27

## Purpose and device boundary

This trial copies the signed current root, separately keyed home and their
signed dm-verity sidecar from the host's NVMe to a different physical disk.
The source filesystem is Btrfs UUID
`78891b6a-1843-47c2-b77b-011cae7a55cf` on `/dev/mapper/cryptroot`,
backed by `/dev/nvme0n1p2`. The destination is Btrfs UUID
`15634b20-1449-4a1e-982b-4d1bc50a4b7b` on an unlocked LUKS2 mapping
backed by `/dev/sdb`. `lsblk` and `findmnt` showed the distinct parents;
the external filesystem had 1.3 TiB available before the copy.

The destination set is
`/run/media/alice/15634b20-1449-4a1e-982b-4d1bc50a4b7b/gentooshit-keyed-verity-offdevice-20261027`.
It has `root`, `home`, `verity` and `catalog` Btrfs subvolumes. The first
three were copied with
[`copy-recovery-bundle-crossfs.sh`](../scripts/copy-recovery-bundle-crossfs.sh),
which rejects matching filesystem UUIDs and uses `cp --reflink=never`.
A reflink cannot cross these Btrfs filesystems.

## Generation and checks

The three source bundles were already signed by the dedicated recovery
Ed25519 key and sealed Btrfs read-only. Their `SHA256SUMS` digests are:

| Bundle | SHA-256 of signed manifest |
| --- | --- |
| root | `7db87f6d747e95012753fdfd3387abfb48f04306c31482b77ff2882b39e43f59` |
| home | `37741d76d55b3cc0efe8e99333e01c313bbd6014bae37cc1c0040f0435610eb6` |
| verity | `231a4e728a1d8b1888ab3976cd3dec492574a49ad3abf39a6eba735cad241eef` |

The paired sidecar authenticates dm-verity root hashes
`6f9829c4f16d749780f86325762dbc50aaba934ba7ab963f54693de9cae52294`
for root and
`f7431cc542aafb68d9285fa4e5393ceab2909a8dfcd7c965f42b709beddd9575`
for home. The reviewed rescue UKI digest is
`9ce99ebcfb680d72f55ce70af372cc2cbb76a3440ad2f658b68bc7ea3aea88e4`;
its own Secure Boot `db` certificate digest is
`41ebc2a6b853f447ed53db2e8e47187ba6d013524443a92ca0812f306fe1b24e`.

The fourth subvolume contains an exact signed catalog. Its independent
manifest pin is tracked as
[`offdevice-keyed-20261027.catalog.pin`](../config/backup/offdevice-keyed-20261027.catalog.pin).
The pinned SHA-256 of the catalog's `SHA256SUMS` is
`4d04074a73ba8f379deed46b50b2a84f0456d2a13a394d48bf7dde7649a1aacc`;
the detached signature verified under the pinned recovery public key.
The catalog copies the three signed manifests, includes the own-key rescue
UKI and public `db` certificate, the recovery public key, a restore guide
and a source archive with exact trusted file names. The
[`verify-offdevice-keyed-set.py`](../scripts/verify-offdevice-keyed-set.py)
gate checks the pin and detached catalog signature, all exact bundle
profiles, UKI PE signature, full original and padded stream hashes, both
dm-verity trees and all four read-only flags.

From this trusted checkout, the complete gate is:

```sh
source scripts/secure-tool-env.sh
taskset -c 4,5 nice -n 10 python3 scripts/verify-offdevice-keyed-set.py \
  /run/media/alice/15634b20-1449-4a1e-982b-4d1bc50a4b7b/gentooshit-keyed-verity-offdevice-20261027
```

The full gate exited 0. It reported catalog manifest
`4d04074a73ba8f379deed46b50b2a84f0456d2a13a394d48bf7dde7649a1aacc`,
root hash `6f9829c4f16d749780f86325762dbc50aaba934ba7ab963f54693de9cae52294`,
home hash `f7431cc542aafb68d9285fa4e5393ceab2909a8dfcd7c965f42b709beddd9575`,
and UKI SHA-256 `9ce99ebcfb680d72f55ce70af372cc2cbb76a3440ad2f658b68bc7ea3aea88e4`.
This included both `veritysetup verify` runs against the copied padded
streams and Merkle trees.

All heavy reads were pinned to host cores 4 and 5 with `nice -n 10`.
Existing running VMs were left running.

The cross-device helper rejected an attempted destination on the source
Btrfs UUID without creating a subvolume. For a separate mutation probe, a
same-filesystem reflink of the sealed catalog was placed in a writable
scratch directory and the first byte of `RECOVERY.md` changed. The exact
bundle verifier returned `FAIL: RECOVERY.md: SHA-256 mismatch`; the signed
original and its read-only property were untouched. The probe files were
removed individually after the rejection.

Repository validation passed `python3 scripts/check-repo.py`, `git diff
--check` and all 62 unit tests. The README AI disclaimer was not edited.
The later [external-copy restore and cold readback](keyed-verity-offdevice-restore-20261027.md)
booted the signed rescue UKI from this catalog, received both streams from
these copied verity files into fresh LUKS2/Btrfs, and verified them after a
separate rescue boot.

## Recovery limit

This disk is attached to the same active host. Its separate hardware covers
loss of the source NVMe, and its LUKS2 container protects data at rest.
It is not an offline copy: a compromised host can deliberately clear Btrfs
read-only flags, replace files, control the running VM or withhold the disk.
The private Secure Boot and recovery signing keys and LUKS unlock secrets
are not in the set and must be retained separately. The included UKI names
VM trial UUIDs; a physical host needs a rebuilt, signed UKI for its actual
disks and enrolled owner key. Root and home snapshots were taken at
different times, so application state spanning both needs separate review.
