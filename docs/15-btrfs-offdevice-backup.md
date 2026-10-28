# Off-device Btrfs backup and recovery

This page combines the backup procedure and its recovery checks. Start with
[what reflinks cover](#what-reflinks-cover), then follow
[export](#export), [signed publication](#publish-a-signed-generation),
[off-device copy](#copy-the-keyed-generation-to-another-disk), and
[restore verification](#restore-verification). The linked artifacts are
dated trials; authenticate and restore **both** root and home generations
for the current separate-home layout.

## What reflinks cover

A Btrfs snapshot already shares unchanged extents with its parent. A reflink
is useful for a second file on the **same filesystem**, such as a stopped VM
image or a kernel source tree. It cannot copy between the guest's encrypted
Btrfs filesystem and a separate physical disk, even if that disk also uses
Btrfs. A same-device snapshot or reflink is lost with that device.

Use a read-only subvolume and `btrfs send`/`receive` to cross this boundary.
The [offline A snapshot](../artifacts/btrfs-offline-a-snapshot-20261026.md)
was made after booting B, while A was unmounted. This matters for a root that
contains Portage's database and world selection. Quiesce each additional
application data filesystem separately; this root snapshot does not cover it.
The signed October 2026 v4 stream came from the older layout where `/home`
was inside `@`, so that historical stream includes its then-current home
contents. New Btrfs installs use a separate `@home`: a root-only send stream
will **not** contain user data. Back up a quiesced read-only `@home` snapshot
separately, authenticate its manifest, and test its restore and fstab mount
before depending on it. Do not describe a root-only bundle as a complete
system backup after the layout change; see the
[home split trial](../artifacts/btrfs-home-subvolume-20261026.md).

The [full migration and home recovery trial](../artifacts/btrfs-home-full-migration-20261026.md)
did this for an idle new-layout guest. It sent a read-only `@home` snapshot
to the host's different physical Btrfs disk, signed its exact two-file
manifest with the dedicated recovery Ed25519 key, and authenticated it with
the reviewed [`home-20261026.files`](../config/backup/home-20261026.files)
profile. A separate live ISO VM received the stream on a new Btrfs disk;
after a cold remount, its Received UUID, ownership, modes, SELinux labels,
and selected file hashes matched the source. A one-byte mutation in a
reflinked test bundle was rejected. That trial stream covers `@home` only;
the older signed root bundle is from the previous layout. For each new
backup generation, publish a fresh trusted exact-name profile and manifest,
and restore both the root and home streams before relying on the result.

The later [separate-key home boot trial](../artifacts/btrfs-separate-keyed-home-20261026.md)
uses **two LUKS2 containers**, so a backup of its root image or root `@`
still does not include its home. Its new root and home header backups are
separate files, and recovery requires the corresponding separate unlock
secrets. The older signed home stream predates this new home filesystem and
must not be presented as a current backup of it. A
[fresh signed home stream and cold restore](../artifacts/btrfs-keyed-home-recovery-20261027.md)
now cover this newer home's read-only snapshot and header: the live ISO
authenticated the bundle before receiving it into a new LUKS2 disk, then
reopened and rechecked the result. The exact three-file trusted profile is
[`keyed-home-20261027.files`](../config/backup/keyed-home-20261027.files).
A [matching current-generation root bundle](../artifacts/btrfs-keyed-full-restore-20261027.md)
now contains a read-only root `@` send stream, the root LUKS2 header,
existing signed UKI, public owner certificates, and signed metadata pairing
the separate home manifest. Its trusted profile is
[`keyed-root-20261027.files`](../config/backup/keyed-root-20261027.files).
Verify **both** signed bundles and the recorded pairing before any restore;
neither bundle carries private signing keys or unlock secrets. The fresh
encrypted full-system restore and cold boot result are recorded in that
trial artifact. Reflinking a stopped source image only makes another file
on the same host Btrfs; it is not an independent current-generation backup.

## Export

Choose a directory on a mounted, **separate physical encrypted disk**. Check
its backing device with `lsblk`, its filesystem and free space with `findmnt`
and `df`, and restrict the directory to its owner. A directory elsewhere on
the source disk does not provide device-loss recovery. In the guest, verify
that the snapshot is read-only and has the expected UUID before sending. The
sender must use a pinned SSH host key; [`gssh`](../scripts/gssh) enforces this.

```sh
# Run on the host, with BACKUP_DIR set to the reviewed external mount.
set -euo pipefail
umask 077
[[ $(findmnt -no FSTYPE --target "$BACKUP_DIR") == btrfs ]]
[[ ! -e "$BACKUP_DIR/offline-a.send" &&
   ! -e "$BACKUP_DIR/offline-a.send.part" ]]
GENTOO_RUNTIME_DIR="$RUNTIME" GENTOO_SSH_PORT="$PORT" \
  GENTOO_SSH_KEY="$SSH_KEY" scripts/gssh 'bash -s' \
  > "$BACKUP_DIR/offline-a.send.part" <<'GUEST'
set -euo pipefail
[[ $(getenforce) == Enforcing ]]
! mountpoint -q /mnt/btrfs-top
mount -t btrfs -o subvolid=5,noatime,nosuid,nodev,noexec \
  /dev/mapper/cryptroot /mnt/btrfs-top
trap 'umount /mnt/btrfs-top' EXIT
snapshot=/mnt/btrfs-top/@snapshots/offline-a-pamd5b-firmware-20261026
[[ $(btrfs property get "$snapshot" ro) == ro=true ]]
[[ $(btrfs subvolume show "$snapshot" | sed -n \
  's/^[[:space:]]*UUID:[[:space:]]*//p' | head -1) == \
  c3037622-76fb-454b-9ffa-63c69be40655 ]]
btrfs send --proto 1 "$snapshot"
GUEST
sync -f "$BACKUP_DIR/offline-a.send.part"
mv -T "$BACKUP_DIR/offline-a.send.part" "$BACKUP_DIR/offline-a.send"
(cd "$BACKUP_DIR" && sha256sum offline-a.send > offline-a.send.sha256.part)
sync -f "$BACKUP_DIR/offline-a.send.sha256.part"
mv -T "$BACKUP_DIR/offline-a.send.sha256.part" \
  "$BACKUP_DIR/offline-a.send.sha256"
```

Keep the `.part` name until the sender exits successfully. A checksum
detects accidental corruption; a checksum stored beside its data does not
authenticate either file against a malicious editor. Keep your own trusted
record of its digest. Copy the signed A/B UKIs, public Secure Boot
certificates and the matching LUKS2 header backup to the encrypted backup
media. Store **private signing keys and unlock secrets separately**; never
place them in the repository. Refresh the header backup after a keyslot change.

## Publish a signed generation

Prepare a new owner-only directory containing **only** the payloads named in
its trusted profile. Each payload must be a regular file owned by the signer,
mode 0600, with one hard link; the directory must be mode 0700. Keep the
Ed25519 recovery private key outside both the repository and bundle. The
public key and its pinned fingerprint must come from an independent trust
record. For a new generation, review and publish a new exact-name profile
before using it in recovery.

```sh
taskset -c 10,11 nice -n 10 python3 scripts/publish-recovery-bundle.py \
  "$BUNDLE_DIR" --profile "$TRUSTED_PROFILE" \
  --signing-key "$BACKUP_SIGN_KEY"
```

The [publisher](../scripts/publish-recovery-bundle.py) hashes every payload
through a file descriptor, rejects extra files and links, writes private
temporary manifest and signature files, verifies the signature against the
pinned public key, and only then creates the final names. It syncs the
directory and reruns the exact-directory verifier against every payload.
An interrupted or failed publication is **not** a valid bundle: inspect any
remaining `.part` file or incomplete final pair before retrying. The tool
never overwrites a previously published manifest. The signing key cannot be
inside the checkout or bundle. This check does not establish that the backup
disk and signer are physically separate; review their actual devices.
The [keyed root/home publication trial](../artifacts/btrfs-keyed-bundle-publication-20261027.md)
reproduced both canonical signed bundles from reflinked payload files.

## Seal a same-disk working copy

After publication, a Btrfs read-only subvolume can protect a working copy
from ordinary writes while keeping unchanged blocks shared with the signed
bundle on that **same filesystem**. The destination must be a new path under
an existing Btrfs parent. The helper compares the source and destination
filesystem UUIDs before creating the subvolume, authenticates the source, uses
`cp --reflink=always` for the signed files, verifies the copy, sets
`ro=true`, checks that a write fails, and verifies the sealed result:

```sh
taskset -c 10,11 nice -n 10 scripts/seal-recovery-bundle-btrfs.sh \
  --source "$BUNDLE_DIR" --destination "$SEALED_DIR" \
  --profile "$TRUSTED_PROFILE"
```

If a new destination subvolume was created but remains empty after an
interruption, inspect it and use `--resume-empty`. The helper clears partial
file copies when possible; some Btrfs mounts require privilege to delete
the subvolume itself. Run the paired verifier on sealed root and home
directories before restore. The
[root/home sealing trial](../artifacts/btrfs-keyed-readonly-bundles-20261027.md)
verified `ro=true`, an `EROFS` write refusal and both signed generations.
Reflinks here add no device-loss redundancy. The subvolume owner or a
privileged host can change the read-only property, so signatures remain
the authenticity check. Do not substitute the earlier failed large-file
fs-verity experiment for this verified read-only Btrfs path.

## Copy the keyed generation to another disk

For the current separate-key root and home generation, use
[`copy-recovery-bundle-crossfs.sh`](../scripts/copy-recovery-bundle-crossfs.sh)
to copy each sealed `root`, `home` and `verity` bundle to an encrypted Btrfs
filesystem on a different physical disk. The helper requires different Btrfs
filesystem UUIDs, forces `cp --reflink=never`, authenticates the source and
destination, and seals each destination subvolume read-only. Check the backing
devices with `lsblk` as well: different filesystem UUIDs alone do not prove
different hardware. A Btrfs reflink cannot cross this filesystem boundary.

The [`offdevice-keyed-20261027.files`](../config/backup/offdevice-keyed-20261027.files)
profile closes a fourth signed `catalog` subvolume over the copied manifests,
rescue UKI, db certificate, public recovery key, restore guide and verifier
source archive. From a trusted checkout, run
[`verify-offdevice-keyed-set.py`](../scripts/verify-offdevice-keyed-set.py)
against the parent of those four subvolumes. It requires the independently
pinned catalog manifest digest, checks all four exact signed directories and
read-only flags, verifies the UKI against the pinned db certificate, and
checks both full dm-verity trees. The exact trial device map, hashes and
failure probes are in the
[cross-device keyed recovery trial](../artifacts/keyed-verity-offdevice-20261027.md).
The [follow-up recovery trial](../artifacts/keyed-verity-offdevice-restore-20261027.md)
booted the catalog's signed rescue UKI, received both streams through the
copied dm-verity files into a fresh LUKS2/Btrfs target, and checked the
restored snapshots again in a separate signed rescue VM.

The attached external disk is still writable by the active host after
deliberately clearing a read-only flag. Keep a separate offline copy and
separately held unlock and signing secrets for recovery from host compromise
or loss of both attached devices.

## Authenticate the recovery bundle

The October 2026 trial bundle also has `SHA256SUMS.ed25519`, a detached
Ed25519 signature over the **exact bytes** of `SHA256SUMS`. Its dedicated
private key lives only in the host's owner-only state directory; it is not a
Secure Boot/db key or a LUKS unlock secret. The trusted public PEM is
[`config/backup/recovery-ed25519.pub.pem`](../config/backup/recovery-ed25519.pub.pem),
whose SHA-256 is
`4ebb3e37dc5ec1a0e506116825faf1cd0e938532cde940df21b528227c3d876c`.
Record that fingerprint outside the source host and backup disk. A public key
carried on the same disk as the data is only a convenience copy until its
fingerprint is compared with an independent record. A host compromise that
steals the private key also defeats future authenticity claims; rotate the
key and trust record after such an event.

From a **trusted checkout**, verify before extracting or executing anything
from the backup disk:

```sh
taskset -c 10,11 nice -n 10 python3 scripts/verify-recovery-bundle.py \
  "$BACKUP_DIR"
```

The verifier pins the public-key hash, validates the detached signature
first, requires the exact filenames in the trusted
[`offdevice-20261026.files`](../config/backup/offdevice-20261026.files)
profile, rejects symlinks, duplicate names and path traversal, then hashes
each listed file. It intentionally excludes the mutable `received.raw`,
`boot-trial.raw` and `boot-trial-esp.raw` validation images; the canonical
`offline-a-pamd5b.send` stream **is** included. The profile is for this
specific trial, so a future bundle needs a reviewed profile and fresh
signature. Do not pass a profile or trust key fetched unverified from the
bundle to the verifier. The [authenticated-bundle run](../artifacts/btrfs-offdevice-auth-20261026.md)
records the actual 18-file check and attack probes.

For a self-contained current-generation bundle, pass `--profile` with its
trusted exact-name profile and `--exact-directory`. The latter also rejects
unsigned, unlisted directory entries. The older trial bundle keeps mutable
validation images beside the signed payloads, so its default verification
authenticates the listed files without asserting that the whole directory is
closed. Verify a paired root and home generation by comparing the signed
root metadata's home-manifest digest with the authenticated home manifest.
For the reviewed independently keyed generation, use the paired verifier
from a trusted checkout; it verifies both exact directories, both detached
signatures and all payload hashes before comparing the digest carried in
signed root metadata with the authenticated home manifest:

```sh
taskset -c 10,11 nice -n 10 python3 scripts/verify-recovery-pair.py \
  "$ROOT_BACKUP_DIR" "$HOME_BACKUP_DIR" \
  --root-profile config/backup/keyed-root-20261027.files \
  --home-profile config/backup/keyed-home-20261027.files
```

The VM-only [`restore-keyed-system-vm.sh`](../scripts/restore-keyed-system-vm.sh)
calls the same paired verifier before it formats a blank root disk. Stage
both verifier scripts, both trusted profiles and the pinned public key in
the rescue image's read-only tool share. The paired verifier binds the
metadata it reads after authentication to the digest in the signed root
manifest, so a changed metadata file cannot silently change the selected
home generation. The restore helper then uses the bundle verifier's
`--stream-payload keyed-root-20261027.send` mode in a `pipefail` pipeline to
`btrfs receive`. This mode authenticates the manifest, requires an exact
directory and hashes the **same bytes** written to the receiver. It emits no
status text on stdout. A changed stream makes the pipeline fail before the
received snapshot can become a writable root. The
[sealed-stream read trial](../artifacts/keyed-stream-bound-receive-20261027.md)
consumed the full signed root stream through this mode.

The receiver may write into the fresh throwaway target before the final hash
is known. On any pipeline failure, discard that target and restart from a
fresh one; do not resume it or boot it. This is a read-time integrity check,
not a pre-write authentication boundary. The
[current-generation signed dm-verity rescue](../artifacts/keyed-verity-signed-rescue-20261027.md)
provides that boundary for the root and home streams by checking both
against pinned root hashes before exposing the mappings to a receiver.

Changing even a comment in a listed document requires a fresh file digest,
signature, and generation. Publish it in a new directory; do not overwrite
the authenticated bytes of an older backup.

If only the backup disk survived, first check the bundle's public PEM against
the fingerprint recorded elsewhere. With a trusted OpenSSL binary, verify
the detached signature over `SHA256SUMS`; next compare the source tar's
SHA-256 to its entry in that authenticated manifest. Extract and run the
repository verifier only after those bootstrap checks. The signature proves
the manifest came from the holder of this dedicated key, not that the source
machine was uncompromised when it was signed. Continue to protect the disk
with outer LUKS and keep a separately held recovery unlock secret.

## Signed dm-verity sidecar for the current pair

The [current-generation sidecar trial](../artifacts/keyed-verity-sidecar-20261027.md)
prepared separate sector-padded root/home stream files and dm-verity hash
trees without modifying the original signed bundles. Its signed
[`VERITY-METADATA.json`](../config/backup/keyed-verity-20261027.meta.json)
binds each root hash and salt to the original bundle-manifest and stream
digests. The exact [sidecar profile](../config/backup/keyed-verity-20261027.files)
and tracked [signed manifest](../config/backup/keyed-verity-20261027.SHA256SUMS)
make those public parameters reviewable. The
[`verify-recovery-verity.py`](../scripts/verify-recovery-verity.py) gate
authenticates all three bundles, checks the root/home pairing, verifies zero
padding and calls `veritysetup verify` for both trees:

```sh
taskset -c 10,11 nice -n 10 python3 scripts/verify-recovery-verity.py \
  "$ROOT_BACKUP_DIR" "$HOME_BACKUP_DIR" "$VERITY_SIDECAR_DIR"
```

The [Linux dm-verity documentation](https://www.kernel.org/doc/html/latest/admin-guide/device-mapper/verity.html)
describes the read-only block mapping and trusted-root-hash boundary. The
[signed rescue follow-up](../artifacts/keyed-verity-signed-rescue-20261027.md)
booted the V1 `CONFIG_DM_VERITY=y` kernel under the VM's own-key Secure Boot
varstore. Its embedded
[`open-keyed-recovery-verity.sh`](../scripts/open-keyed-recovery-verity.sh)
opened both current root and home streams read-only, authenticated their
complete contents through the mappings and rejected one-byte data and hash
tree changes made only to disposable reflinks. A
[write-mode follow-up](../artifacts/keyed-verity-receive-20261027.md)
received both streams from those mappings into a fresh LUKS2/Btrfs scratch
target and verified both snapshots after a separate signed rescue VM boot.
Physical-host recovery remains untested. The sidecar remains a reflinked
copy on the source backup filesystem. The later
[cross-device keyed recovery trial](../artifacts/keyed-verity-offdevice-20261027.md)
copied the complete signed bundles and sidecar to a separate encrypted
physical disk, then signed a closed catalog for that set. This gives a tested
copy against loss of the source NVMe; retain an offline copy for host-loss
recovery. Keep the private signer and independent public-key pin separate
from either backup disk.

## Restore verification

Boot a separately trusted rescue image, attach only the intended destination
disk, check its physical/virtual serial and LUKS UUID, unlock it, and check the
filesystem UUID before mounting. Require an empty destination directory and
feed the exact stream to `btrfs receive`. Then verify the received subvolume's
`Received UUID` matches the source snapshot UUID, its read-only property, file
hashes, ownership, ACLs and `security.selinux` xattrs. Reopen the volume after
a clean unmount to test that the result persists. Do not make a received root
writable in place; snapshot it into a new root slot and set that slot's fstab
and UKI `rootflags` together.

The installed strict kernel intentionally has
`CONFIG_SECURITY_SELINUX_DEVELOP=n`, so `setenforce 0` is unavailable. Its
strict policy also forbids a normal SSH administration session from applying
all of the original root labels during `btrfs receive`; `shadow_t` is protected
by a `neverallow`. Do not work around that by adding a blanket local allow to
the installed system. Use a trusted offline rescue environment for the
receive, then check the restored labels under the installed enforcing policy
before selecting a root for boot. The [separate-disk trial](../artifacts/btrfs-offdevice-backup-20261026.md)
records the exact boundary and evidence.

An [own-key signed rescue UKI trial](../artifacts/btrfs-signed-rescue-20261026.md)
booted from a reflinked ESP and stopped **after** the test LUKS unlock at
Dracut's `pre-mount` shell. To reproduce that distinct maintenance image from
a reviewed six-input export, use `build-exported-uki.sh --root-fs btrfs
--root-subvol @restored --rescue-pre-mount`; the normal signer still refuses
`rd.break`. The rescue image belongs on protected offline media, not the
regular ESP. Its shell runs before SELinux policy loads and therefore has a
different security boundary from the installed Enforcing system. From it, a
read-only inspection mount used `ro,rescue=nologreplay` (the standalone
`nologreplay` option is removed in newer kernels). A second signed VM
received the independently authenticated send stream onto a separate Btrfs
trial disk. When reading the stream from a sector-padded raw block device,
use `btrfs receive -e` to stop at the protocol END marker; without `-e`,
padding caused a final `unexpected header` and nonzero exit despite a
read-only received subvolume. The `-e` retry exited 0, and a cold read-only
remount preserved the expected hashes, firmware bytes, ownership and labels.
The trial destination was plain Btrfs inside the outer encrypted backup disk;
the first signed rescue shell lacked an in-image manifest verifier. A
[follow-up](../artifacts/btrfs-reflink-verified-rescue-20261026.md) rebuilt
the signed UKI with a pinned Ed25519 public key, the signed 18-file manifest,
the exact name profile, and a verifier that hashes the read-only stream disk
inside the VM before receiving it. The stream disk was a reflink on the same
external Btrfs filesystem as the canonical send file, so only its final
sector-padding block occupied new space. The target Btrfs image still needs
physical space for received data. A reflink cannot cross into that target
filesystem, and this validation target still lacks nested LUKS. The backing
file remains mutable to the trusted host between verification and receive.
A [read-only snapshot follow-up](../artifacts/btrfs-readonly-stream-20261026.md)
put a reflink of the stream in a Btrfs read-only subvolume, then successfully
verified and received it through the same signed rescue UKI. The snapshot
shared every data extent and ordinary host writes failed with `EROFS`.
A separate **fs-verity probe failed**: the small-file test passed, but two
reads of the 20 GB reflink returned `EIO` from the host kernel, so that file
was quarantined and never passed to a VM. Enabling fs-verity also set the
outer backup filesystem's `VERITY` `compat-ro` flag; check the target rescue
kernel's Btrfs compatibility before depending on that disk. The read-only
snapshot reduces accidental host changes, while a host administrator can
still change the snapshot's read-only property. The current rescue kernel
has `CONFIG_DM_VERITY=n`.

The [dm-verity follow-up](../artifacts/btrfs-dmverity-stream-20261026.md)
built a separate, versioned Gentoo kernel with `CONFIG_DM_VERITY=y`. A
same-filesystem reflink supplied the 20,240,404,480-byte padded stream, and a
separate 159,383,552-byte SHA-256 hash tree was generated with a random salt.
The root hash and exact format are in
[`recovery-stream-verity-20261026.meta`](../config/backup/recovery-stream-verity-20261026.meta),
signed by the dedicated recovery Ed25519 key and embedded with its public key
in an own-db-signed rescue UKI. The
[`open-recovery-verity-stream.sh`](../scripts/open-recovery-verity-stream.sh)
helper requires read-only block devices of the exact sizes, verifies the
metadata signature and hash disk, opens dm-verity, then checks the **whole**
stream through that mapping against the earlier signed manifest before
reporting success. Only `/dev/mapper/gentooshit-stream` is passed to
`btrfs receive -e`. A host-side change after that pass is detected on a later
read by dm-verity. This closes the earlier verification/use race for stream
bytes while the signed UKI, its signing keys and VM control remain trusted.

The VM restored a read-only subvolume through that mapping with receive exit
0; a cold read-only mount preserved the file hashes and SELinux label. The
final signed UKI then authenticated the full pristine stream directly, while
a one-byte-corrupted reflink was refused with exit 1 and an inactive mapping.
This was a QEMU trial with one vCPU and no network. The trial UKI's root UUIDs
are fixed to its LUKS clone, so physical recovery needs a separately signed
image for the actual destination. A physically write-protected source remains
an additional useful defense.

The v4 off-device bundle adds the hash tree, signed metadata and trial UKI to
the previous 18 files. Verify it from a trusted checkout with the reviewed
[`offdevice-verity-20261026.files`](../config/backup/offdevice-verity-20261026.files)
profile:

```sh
taskset -c 10,11 nice -n 10 python3 scripts/verify-recovery-bundle.py \
  --profile config/backup/offdevice-verity-20261026.files "$BUNDLE_V4"
```

The signed bundle holds the unpadded `offline-a-pamd5b.send`; reconstruct the
sector-aligned raw disk on the **same Btrfs filesystem** with a reflink and
`truncate -s 20240404480`. The added 212 bytes must be zero. The hash tree
covers the padded bytes too. The bundle's standalone `RECOVERY.md` details
the trust bootstrap and the read-only guest device checks.

The [signed recovery boot](../artifacts/btrfs-offdevice-boot-20261026.md)
used a reflinked **working copy** of the verified receiver image. It made a
writable `@restored` snapshot, recreated `@swap`, prepared a fresh GPT ESP,
changed fstab and signed a UKI for the new LUKS, Btrfs and subvolume IDs.
The received subvolume remained read-only. A new keyslot on the working copy
made serial unlock possible; its secret was kept separately. Both a BootNext
trial and an ordinary boot from the promoted explicit UEFI entry reached
strict/Enforcing Gentoo with the expected data and labels. On such a boot,
run `verify-secure-guest.sh --restored` with all six expected values:

```sh
GENTOO_RESTORED_LUKS_DEVICE="$ROOT_DISK" \
GENTOO_RESTORED_LUKS_UUID="$LUKS_UUID" \
GENTOO_RESTORED_ROOT_UUID="$BTRFS_UUID" \
GENTOO_RESTORED_ESP_UUID="$ESP_FAT_UUID" \
GENTOO_RESTORED_ROOT_SUBVOL=@restored \
GENTOO_RESTORED_UKI_SHA256="$SIGNED_UKI_SHA256" \
  /root/verify-secure-guest.sh --restored
```

Supply values measured from the destination and the host-signed UKI; the
verifier refuses missing or malformed values. It checks the actual booted
UEFI entry, ESP contents, LUKS mapping, root command line, strict SELinux,
swap, SSH and kernel policy. Separately verify the firmware varstore's exact
PK/KEK/db certificates on the trusted host.

This stream covers only the selected root subvolume. The ESP, `@swap`, any
other subvolumes, service data on other filesystems, firmware NVRAM and
private keys need their own recovery plan. The VM boot does not establish a
physical boot; test the target's storage, UEFI, GPU and network path before
retiring the working installation.
