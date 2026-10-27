# Read-only signed root/home bundles · 2026-10-27 UTC

The current-generation [signed root/home bundles](btrfs-keyed-full-restore-20261027.md)
were already authenticated and restored successfully. To reduce accidental
changes between later verification and use, the host created a new Btrfs
subvolume for each bundle under its encrypted NVMe runtime directory. The
[`seal-recovery-bundle-btrfs.sh`](../scripts/seal-recovery-bundle-btrfs.sh)
helper verified each source's exact signed profile, copied every payload,
manifest and signature with same-filesystem reflinks, verified the copied
directory, set its Btrfs subvolume `ro=true`, and verified it once more.
The first empty root subvolume had been created during a permissions probe;
the helper used its guarded `--resume-empty` path for that target. The home
subvolume was created by the normal path. No source backup or VM disk was
changed, and no existing VM was stopped. Hashing ran under host CPU affinity
4–5 and `nice 10`.

| Sealed bundle | Signed payloads | Relevant reflink sharing | Write probe |
| --- | ---: | --- | --- |
| Root | 8 | The 18.80 GiB send stream had 18.80 GiB shared and 0 exclusive data bytes in both copies | `EROFS` |
| Home | 3 | The 16 MiB LUKS2 header had 16 MiB shared and 0 exclusive data bytes in both copies | `EROFS` |

Both new subvolumes reported `ro=true`. Their `SHA256SUMS` and
`SHA256SUMS.ed25519` files were byte-for-byte equal to the canonical files.
The [paired verifier](../scripts/verify-recovery-pair.py) authenticated the
sealed root's eight files, sealed home's three files and the signed home
manifest pairing, SHA-256
`37741d76d55b3cc0efe8e99333e01c313bbd6014bae37cc1c0040f0435610eb6`.
The helper itself performs a full source check, a copied-file check and a
post-seal check. On failure before sealing, it removes files it copied and
leaves the writable subvolume for inspection and `--resume-empty`; deleting
the subvolume on this host mount requires privilege.

These are **same-device protective copies**, not extra off-device backups.
Their data extents and original signed bundles share the host NVMe Btrfs
filesystem. `ro=true` blocks ordinary writes, but a sufficiently privileged
or subvolume-owning host process can change the property, and a compromised
host can still affect data served to a VM. The Ed25519 signatures and
independently pinned key remain the authenticity check. No fs-verity claim is
made: the separate large-file probe previously returned `EIO`. The sealed
subvolumes were not cold-remounted or used as a VM restore source in this
trial; the canonical bundles already passed a full encrypted cold-boot
restore.
