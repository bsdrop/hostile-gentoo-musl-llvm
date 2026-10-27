# Signed v4 recovery bundle · 2026-10-26 UTC

The published bundle is
`/run/media/alice/15634b20-1449-4a1e-982b-4d1bc50a4b7b/gentooshit-backup-validation-20261026-v4`,
mode `0700`, on the separate outer-LUKS Btrfs backup disk. Existing v1–v3
signed directories were left intact. The new
[`offdevice-verity-20261026.files`](../config/backup/offdevice-verity-20261026.files)
profile lists exactly 22 canonical payloads. Four are new: the dm-verity
hash tree, signed metadata, metadata signature, and the own-db-signed trial
rescue UKI. Mutable receiver images, negative-test clones, and the failed
fs-verity file remain outside the signed bundle.

The detached Ed25519 signature was verified against the pinned recovery
public key before publication. Published `SHA256SUMS` SHA-256 is
`c5895649aeac7184c6f247f0bb4320dd68a38b22a1fa1d2582e08bd8139de238`;
its 64-byte signature SHA-256 is
`26111e88bca3449d1633416edc3e99618f3bcdeab24cff28606611b7b023847c`.
The repository's strict bundle verifier checked the signature, exact
22-filename profile, regular-file/no-symlink rule, and SHA-256 of **all 22
files**, including the 20,240,404,268-byte stream, then exited 0. The
signed source tar SHA-256 is
`1d9b4cf866c13d36f0e182fc97ccfc56e5ea896aa245e516ee8bf474817bbe76`.
It contains the reviewed opener, signed metadata, v4 profile, exact V1
kernel config, documentation and earlier VM trial record. This post-sign
publication record was written after the tar cutoff, so it is intentionally
not inside that tar.

`btrfs filesystem du` measured the v4 canonical send stream at 18.85 GiB
shared and zero exclusive bytes, and the hash tree at 152 MiB shared and
zero exclusive bytes. The 22.62 MiB signed UKI crossed from `/home` to the
external disk and therefore required a normal copy; `cp --reflink=always`
correctly refused with `Invalid cross-device link`. Its external copy matched
the host-signed file byte-for-byte, and `sbverify` accepted it under the
bundle's own `db.crt`.

As a final restore-recipe check, a private work file was made with
`cp --reflink=always` **from the published bundle's unpadded send file** on
the same external Btrfs filesystem, then extended by 212 zero bytes to
20,240,404,480 bytes. Host `veritysetup verify` using the signed metadata's
format, salt and root hash and the **published** hash tree exited 0 after
reading the full reconstructed disk. The work file shared 18.85 GiB and had
only 4 KiB exclusive extents. It is outside the 22-file canonical profile.

The bundle's `RECOVERY.md` gives an independent-key bootstrap, exact
sector-padding step, read-only guest device checks, and receive command.
The signed rescue UKI is tied to disposable test root UUIDs; physical
Intel/AMD/Nvidia boot and a destination-specific encrypted restore remain
separate deployment tests.
