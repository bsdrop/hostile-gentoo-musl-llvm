# Signed root/home publication from reflinked payloads · 2026-10-27 UTC

The independently keyed root and home recovery trial used exact-name
profiles, SHA-256 payload manifests and a dedicated Ed25519 recovery signer.
The initial manifests were assembled by hand. The new
[`publish-recovery-bundle.py`](../scripts/publish-recovery-bundle.py) makes
that publication step repeatable. It accepts only an owner-only payload-only
directory, private regular payload files named by a trusted profile, and a
mode-0600 private signing key outside the checkout and bundle. It refuses
unlisted files, symlinks, multiple hard links, existing manifests and an
unmatched signing key. It writes and syncs temporary files, verifies the
signature against the pinned public key before exposing final names, then
rehashes the published bundle with the existing exact-directory verifier.

For a non-destructive trial, the three payload files from the canonical
[keyed home backup](btrfs-keyed-home-recovery-20261027.md) were reflinked to
an ignored private directory on the **same host Btrfs**. The 16 MiB LUKS2
header backup had 16 MiB shared and zero exclusive data bytes in both the
original and trial copies. The publisher used the reviewed
[`keyed-home-20261027.files`](../config/backup/keyed-home-20261027.files)
profile and the existing owner-only recovery signer. Its post-publication
verification passed. The newly produced `SHA256SUMS` and detached signature
were byte-for-byte equal to the canonical bundle; the manifest SHA-256 was
`37741d76d55b3cc0efe8e99333e01c313bbd6014bae37cc1c0040f0435610eb6`.
The eight payloads from the matching
[keyed root backup](btrfs-keyed-full-restore-20261027.md) were tested the
same way. Its 18.80 GiB Btrfs send file had 18.80 GiB shared and zero
exclusive data bytes in both copies. Publication and the full post-publication
hash verification passed under host CPU affinity 4–5 and `nice 10`. The new
`SHA256SUMS` and detached signature again matched the canonical bundle byte
for byte; the root manifest SHA-256 was
`7db87f6d747e95012753fdfd3387abfb48f04306c31482b77ff2882b39e43f59`.
No source or canonical backup file was changed.

Eight automated publication tests cover independent verification of a valid
bundle, an unlisted file, a symlink or hardlinked payload, a mismatched or
non-private signing key, an existing manifest and non-private payload
permissions. These trials prove reproducible publication
for the current root and home generations. They do not produce a second
independent copy: a reflink shares the original disk's extents. Physical
media separation and signer custody still need deliberate host-specific
review.
