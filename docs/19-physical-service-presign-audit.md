# Physical service B signer-host content gate

The [guest content audit](18-physical-service-content-audit.md) established
the complete logical delta after the first physical service UKI had already
been signed. The fixed
[`audit-physical-verity-host-presign.py`](../scripts/audit-physical-verity-host-presign.py)
profile makes the **signing host** repeat that audit from independently
exported images. `build-exported-uki.sh --physical-verity-service-trial`
requires it before calling `build-uki.sh` for any subsequent signature.
This profile is fixed to the reviewed 2026-10-27 old service B and physical
service B hashes; a changed release needs newly reviewed pins and code.

## Input custody

Use a stopped-disk clone to export `@physical-service-B/root.ext4` and
`root.hash` into an extra VM disk. The trial used a third NVMe ext4 disk,
while the running physical B store stayed `ro=true`. After a clean guest
shutdown, open the export disk **read-only** on the signer host. Check both
file sizes, the tree SHA-256
`30c584daacf45e15fe17055cf35a78782e43032f63b5162de5c5f444860f623f`,
the complete data SHA-256
`e28118aabd66bbc5a45e8e2d398bb35f3dba867e9a3cf0d158c3daf668621104`,
and `veritysetup verify` for all 8,388,608 4 KiB blocks against root hash
`e35b193c9e0ec37b100f2634da56b717a591057f159eff032628b116a4656e3c`.
The export disk is a transport, not a trust anchor. The host checks the
received bytes itself.

The host audit bundle is a private `0700` **read-only Btrfs subvolume** on
LUKS-backed storage. It has exactly five owner-only `0400` regular files:

| Name | Provenance |
| --- | --- |
| `old.ext4`, `old.hash` | Reflinks of the already sealed VM service-v2 B image/tree |
| `new.ext4`, `new.hash` | Files copied from the read-only export disk |
| `modules.tar` | Pinned physical module archive, SHA-256 `a60db2de34ffd44218d37f667716cf270146f611d2659c3b6430c2f4e6a72708` |

Use `cp --reflink=always` for the old files on the same Btrfs filesystem;
use `cp --sparse=always` across the export ext4/Btrfs boundary. Enable
fs-verity on **both hash trees and `modules.tar`**, then set those files to
`0400` and create a read-only Btrfs snapshot. `fsverity enable` needs owner
write permission, so set the three small files to `0600` only during that
operation; the large ext4 images remain `0400` and do not get fs-verity on
this host. The earlier [host audit](../artifacts/verified-root-host-presign-audit-20261027.md)
recorded EIO on fs-verity reads from these large sparse reflinked images.
The host auditor instead fully verifies both 32 GiB images before inspection
and verifies the FUSE reflink views again afterward.

## Host audit and signer call

The host auditor pins its `fuse2fs`, `fsverity` and `libfsverity` binaries,
requires working fs-verity on the two trees and module tar, checks complete
dm-verity roots, and mounts private image reflinks with `fuse2fs` using
`ro,norecovery,nosuid,nodev,noexec,fakeroot`. It compares every logical byte,
owner, mode, time, ACL, SELinux xattr, symlink target and hardlink topology.
Only the exact fstab mapper selector, os-release marker and 47-entry module
archive may differ. It rechecks the sealed bundle and fs-verity measurements
at the end. On this low-CPU signer, complete FUSE `diff` and rsync may each
run for up to two hours; their outputs remain capped at 1 MiB and must match
the exact expected lines.

Run the host auditor with the independently retained physical manifest pin.
The CPU IDs below are for this validation server; select at most two suitable
cores on another signer:

```sh
taskset -c 10,11 nice -n 10 python3 -I scripts/audit-physical-verity-host-presign.py \
  --bundle "$SEALED_PHYSICAL_AUDIT_BUNDLE" \
  --manifest "$REVIEWED_PHYSICAL_B_MANIFEST" \
  --manifest-sha256 "$REVIEWED_PHYSICAL_B_MANIFEST_SHA256" \
  --fuse2fs "$PINNED_FUSE2FS" \
  --fsverity "$PINNED_FSVERITY" \
  --fsverity-library "$PINNED_LIBFSVERITY"
```

For a new signature under the fixed physical service B trial profile, pass
those same four host inputs to
[`build-exported-uki.sh`](../scripts/build-exported-uki.sh) along with the
already required physical hardware, storage UUID, db certificate, kernel,
initrd and `physical-file-v1` manifest pins:

```sh
--physical-verity-service-trial \
--physical-audit-bundle "$SEALED_PHYSICAL_AUDIT_BUNDLE" \
--audit-fuse2fs "$PINNED_FUSE2FS" \
--audit-fsverity "$PINNED_FSVERITY" \
--audit-fsverity-library "$PINNED_LIBFSVERITY"
```

An absent or incomplete audit bundle makes the signer fail before creating
an output UKI. The signed probe profile and normal physical profiles cannot
borrow this trial's fixed bundle. The first physical B UKI was signed before
this gate existed; this gate applies to **later signing attempts**, and the
trial does not claim a new production signature, physical-host boot, source
provenance or automatic A/B rollback.

The [2026-10-28 host run record](../artifacts/physical-verity-host-presign-gate-20261028.md)
documents the complete two-core audit, report digest, fail-closed signer
probe and remaining trust limits.
