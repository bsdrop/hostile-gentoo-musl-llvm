# Physical verified-root candidate gate

[`verify-physical-verity-candidate.py`](../scripts/verify-physical-verity-candidate.py)
checks a file-backed dm-verity candidate **before** a physical UKI is signed.
It does not itself authorize signing or boot. The normal mode requires root
and an exclusively read-only Btrfs mount of the top-level encrypted store.
The caller supplies a manifest
SHA-256 retained outside the candidate store, and independently supplies the
expected slot, final kernel release, LUKS UUID, Btrfs store UUID and ext4 image
UUID. A manifest copied from the candidate with a freshly computed digest is
not an independent trust anchor.

The canonical ASCII `physical-file-v1` manifest has exactly these fields in
this order, with one trailing newline:

```text
format=physical-file-v1
release=<final -strict kernel release>
slot=<A or B>
luks_uuid=<LUKS2 UUID>
store_uuid=<Btrfs UUID>
root_uuid=<ext4 image UUID>
subvolume=<direct top-level @NAME>
data_file=root.ext4
data_bytes=<multiple of 4096, at least 4 MiB>
hash_file=root.hash
hash_bytes=<multiple of 4096>
hash_sha256=<64 lowercase hex digits>
data_blocks=<data_bytes / 4096>
salt=<64 lowercase hex digits>
root_hash=<64 lowercase hex digits>
```

The checker rejects duplicate, reordered and extra fields; malformed or
reused UUIDs; unsafe names; geometry mismatches; symlinks and hard links for
the three files; unexpected file sizes; a changed full hash tree; and a wrong
ext4 UUID or type. It runs `veritysetup verify` over the complete declared
data range with explicit SHA-256, 4096-byte blocks, format 1 and no on-disk
superblock. It hashes the data before and after that pass, then checks file
identity and tree and manifest digests again to detect ordinary concurrent
changes. It checks the store mount has read-only VFS **and** superblock flags,
no alias or submount in the caller's namespace, one LUKS2 device-mapper
backing partition, the expected LUKS and Btrfs UUID aliases, and a read-only
Btrfs candidate subvolume. It rechecks the chain after the data pass. Its
JSON result includes the full data digest and authenticated root hash.

Run it against a **stopped** candidate with a separately retained manifest
digest. Keep the input paths on a read-only view of the reviewed encrypted
store. Use a private host session and take the independent values from the
installation inventory, not from the candidate manifest:

```sh
taskset -c 10,11 nice -n 10 python3 scripts/verify-physical-verity-candidate.py \
  --manifest "$REVIEWED_MANIFEST" \
  --manifest-sha256 "$INDEPENDENT_MANIFEST_SHA256" \
  --store-mount "$READ_ONLY_STORE" \
  --slot-dir "$READ_ONLY_STORE/@physical-B" \
  --mapper-device /dev/mapper/cryptroot \
  --luks-device "$REVIEWED_BY_ID_PARTITION" \
  --slot B --release "$EXPECTED_STRICT_RELEASE" \
  --luks-uuid "$EXPECTED_LUKS_UUID" \
  --store-uuid "$EXPECTED_STORE_UUID" \
  --root-uuid "$EXPECTED_IMAGE_UUID"
```

The `--file-only` option deliberately skips the mount/device chain for copied
fixtures; its result reports `complete-data-and-tree` rather than physical
storage verification. The normal gate cannot rule out a privileged writer in
another mount namespace changing the Btrfs filesystem after inspection.
It does not inspect SELinux labels or
the contents of the ext4 root, stage an A/B update, or sign a UKI. The normal
physical signer and initrd gate still reject verified-root hooks. A distinct
[`--physical-verity-probe`](../scripts/build-exported-uki.sh) path binds this
manifest to a signed physical-only UKI and reaches dm-verity and strict
SELinux [before pivot](../artifacts/physical-verity-own-key-nvme-probe-20261027.md).
That probe stops before normal init. A separate
[`--physical-verity-service-trial`](../artifacts/physical-verity-service-own-key-nvme-20261027.md)
reached OpenRC login with encrypted writable state, and a missing resolver
file stopped before pivot. It still uses a fixed disposable VM state layout.
A [live postboot gate](../artifacts/physical-verity-live-boot-gate-20261027.md)
now passed on a separate own-key NVMe clone, checking the running root and
state chain; its wrong independent root UUID test failed. A physical release
still needs complete content and policy audit, a signed or independently
protected gate transport, production state and key enrollment, and an actual
host A/B recovery transaction.

The [EFI boot binding follow-up](../artifacts/physical-verity-efi-boot-binding-20261027.md)
extends that same live gate. Supply `--esp` as an exclusively read-only
mounted ESP, `--esp-device` as its direct by-id partition path, plus separately
retained `--esp-partuuid`, `--boot-id` and `--uki-sha256`. The pinned boot ID
must be the active `BootCurrent` entry selecting `\EFI\Gentoo\B.efi` on that
exact GPT partition; the file must match the independent SHA-256. These
arguments are required in addition to the manifest, command-line, kernel,
firmware certificate and module pins. Mount the ESP with root-only
permissions, for example `mount -t vfat -o ro,umask=0077 "$ESP_DEVICE" "$ESP"`,
and inspect the live result from confined `sysadm_t`. A normal physical
promotion still needs the strict separate ESP inventory and offline
candidate checks. The EFI variables and ESP bytes are observed after boot,
so this gate alone does not attest the precise UKI bytes executed earlier.

The [independent gate-media trial](../artifacts/physical-verity-independent-gate-media-20261027.md)
removed `/gate` from a new ESP clone. The guest checked a read-only ISO's
*entire* block-device SHA-256 against a digest supplied from the host before
mounting the ISO and running the same gate. A changed byte in a replacement
ISO failed that preflight. Build an ISO containing only the reviewed public
bundle with `xorriso -as mkisofs -r -J -iso-level 3`; `-r` matters because
the manifest reader requires root ownership, while `-R` preserves the
builder's UID. The basic manual preflight from the already verified root is:

```sh
set -euo pipefail
[[ $INDEPENDENT_ISO_SHA256 =~ ^[0-9a-f]{64}$ ]]
[[ $(blockdev --getro /dev/sr0) == 1 ]]
[[ $(sha256sum /dev/sr0 | cut -d' ' -f1) == "$INDEPENDENT_ISO_SHA256" ]]
mkdir -m 700 /run/physical-gate
mount -t iso9660 -o ro,nosuid,nodev,noexec /dev/sr0 /run/physical-gate
(cd /run/physical-gate && sha256sum -c --status SHA256SUMS)
```

The independent digest must come from an off-media release record, never
from the ISO being checked. This trial did not install an automated trusted
preflight into the sealed root, stop a privileged host from swapping the
medium later, supply a separate signed A slot or complete physical rollback.

The [complete physical service B audit](../artifacts/physical-verity-service-full-content-audit-20261027.md)
uses [`audit-physical-verity-service.py`](../scripts/audit-physical-verity-service.py)
on four read-only dm-verity views. Two retain disk SELinux labels for a
742,152-entry metadata/xattr/hardlink walk; two use temporary `mnt_t` mounts
for a complete byte comparison under confined `sysadm_t`. The only accepted
logical delta is the exact fstab root selector, one os-release marker and the
47-entry pinned physical module archive. Both complete 32 GiB image ranges
are reverified. It passed on the disposable NVMe clone and rejected a changed
archive. This is **after-signing** evidence; the signer has not yet been
changed to require this audit before a new physical B signature.

The focused test creates a 4 MiB ext4 image and format-1 dm-verity tree with
the real host tools. The intact candidate passes; a changed data block, a
changed tree byte, and an incorrect independently supplied manifest digest
fail. Run with:

```sh
taskset -c 10,11 nice -n 10 python3 -m unittest \
  tests.test_verify_physical_verity_candidate -v
```
