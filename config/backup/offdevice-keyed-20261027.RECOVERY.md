# Keyed root/home recovery set · 2026-10-27

This directory contains `root/`, `home/`, `verity/` and `catalog/`. The first
three are exact, independently Ed25519-signed backup bundles. `verity/`
binds the root and home stream digests to read-only dm-verity root hashes.
`catalog/` signs their three manifest copies, this guide, the recovery UKI,
its public Secure Boot `db` certificate, the recovery public key and a small
source archive. The three data bundles were copied from the original NVMe
to this encrypted external disk; the catalog was built on the destination.
All four Btrfs subvolumes were then sealed read-only.

## Bootstrap trust

Use a trusted OpenSSL binary and an **independently retained** recovery-key
fingerprint. For this generation the public PEM SHA-256 is
`4ebb3e37dc5ec1a0e506116825faf1cd0e938532cde940df21b528227c3d876c`.
Also retain the signed catalog `SHA256SUMS` digest separately to identify
the intended latest generation; a valid old signed set can be replayed.
The catalog and its `SOURCE.tar` are data until this bootstrap succeeds.

From the set directory, after checking the public-key fingerprint:

```sh
sha256sum catalog/recovery-ed25519.pub.pem
openssl pkeyutl -verify -rawin -pubin \
  -inkey catalog/recovery-ed25519.pub.pem \
  -in catalog/SHA256SUMS -sigfile catalog/SHA256SUMS.ed25519
(cd catalog && sha256sum --check --strict SHA256SUMS)
```

The catalog's `CATALOG.json` names the exact generation, source-manifest
digests, dm-verity root hashes, db certificate fingerprint and signed UKI
SHA-256. Check each inner bundle against its own detached signature and
exact trusted file profile. A trusted checkout of this project provides the
combined gate. Run it from that checkout, with `OFFDEVICE_SET` pointing to
this set directory:

```sh
source scripts/secure-tool-env.sh
taskset -c 10,11 nice -n 10 python3 scripts/verify-offdevice-keyed-set.py \
  "$OFFDEVICE_SET"
```

The trusted checkout supplies the separately recorded catalog manifest pin.
If using the signed `SOURCE.tar` after losing that checkout, supply the
independently retained digest with `--catalog-manifest-sha256 SHA256`.

The full gate requires OpenSSL, `sbverify`, Btrfs tools and `veritysetup`.
It checks the catalog signature and exact payloads, safe source archive,
UKI signature, root/home pairing, all original and padded payload hashes,
both Merkle trees and all four Btrfs read-only flags. `SOURCE.tar` contains
the generation's verifier and profile sources for an emergency when the
checkout is lost. Inspect archive names and file types before extracting it
to a new empty directory; never execute unverified files from the disk.

## Restore boundary

Preserve the source LUKS unlock secrets, host Secure Boot signing key and
recovery-key fingerprint independently. None of those private values is in
this set. The included `Rescue-Keyed-Receive.efi` is a **VM trial image**:
its signed kernel command line names the trial LUKS/Btrfs UUIDs and
`@restored`, then drops to a pre-mount shell. It is not a generic physical
host boot image. Rebuild and sign a destination-specific UKI for physical
recovery after checking the target's UUIDs, hardware support and firmware
key enrollment.

In a trusted rescue environment, present `verity/root.send.padded` and
`verity/root.hash` as distinct read-only block devices; do the same for
home. Check their sizes and device identities, then use the **signed**
`open-keyed-recovery-verity.sh root|home` helper from the rescue UKI. It
authenticates each whole stream before returning a read-only dm-verity
mapping. Create fresh, independently keyed root and home LUKS targets.
Feed only `/dev/mapper/gentooshit-keyed-root` and
`/dev/mapper/gentooshit-keyed-home` to `btrfs receive -e`. Reject any read
error, failed receive, wrong Received UUID, changed file hash or SELinux
xattr. Keep received snapshots read-only until the destination has been
validated and deliberately promoted. The separately signed root and home
snapshots were taken at different times; cross-filesystem application state
may require additional recovery work.

The outer disk is mounted on the same active host in this trial. Its LUKS
protects data at rest, and a different physical disk protects against loss
of the source NVMe. A compromised running host can still read, replace or
withhold these files and can control the VM. Maintain another offline copy
and separately held keys for host-loss recovery.
