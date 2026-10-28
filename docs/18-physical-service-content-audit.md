# Physical service B content audit procedure

This is the exact **disposable VM** profile exercised in the
[full audit record](../artifacts/physical-verity-service-full-content-audit-20261027.md).
It compares sealed `@verity-service-v2` with `@physical-service-B` while the
physical B root is running under own-key Secure Boot and strict SELinux.
The auditor is [fixed to these roots, salts, UUIDs and the 47-entry module
tar](../scripts/audit-physical-verity-service.py). It is after-signing
evidence; the physical signer does not yet require it.

Run this only inside a stopped-disk **clone** booted with the physical service
UKI. The encrypted Btrfs top-level store must already be mounted read-only at
`/run/gentooshit-physical-verity-store`, with both source subvolumes `ro=true`.
Keep the setup, execution and cleanup commands in the same confined shell so
the six loop-device variables retain their exact values.
Keep all reference digests outside the candidate. The ISO used in the trial
held only the auditor, the pinned module tar and their `SHA256SUMS`; its full
SHA-256 was
`d192d84f72d090e3b0e4b82635d4bed0bad9d1c4c67ddb7c1b8f383e3790e1c2`.

## Establish read-only views

As confined root (`sysadm_t`), with SELinux Enforcing, verify the old B tree
and full data range before making the extra mappings. The new B mapping is
already the active root. These commands are specific to the two pinned
`physical-file-v1` and `service-v2` trial manifests:

```sh
set -euo pipefail
GENTOOSHIT_AUDIT_STORE=/run/gentooshit-physical-verity-store
GENTOOSHIT_AUDIT_VIEW=/run/physical-audit
[[ $(getenforce) == Enforcing && $(id -Z) == sysadm_u:sysadm_r:sysadm_t* ]]
[[ $(btrfs property get -ts "$GENTOOSHIT_AUDIT_STORE/@verity-service-v2" ro) == ro=true ]]
[[ $(btrfs property get -ts "$GENTOOSHIT_AUDIT_STORE/@physical-service-B" ro) == ro=true ]]
[[ $(sha256sum "$GENTOOSHIT_AUDIT_STORE/@verity-service-v2/root.hash" | cut -d' ' -f1) == 1779e3808ad6cbf0a87dff204a29c2512e0c4dd885413ac284493c433a96de2c ]]
[[ $(sha256sum "$GENTOOSHIT_AUDIT_STORE/@physical-service-B/root.hash" | cut -d' ' -f1) == 30c584daacf45e15fe17055cf35a78782e43032f63b5162de5c5f444860f623f ]]
veritysetup --no-superblock --format=1 --hash=sha256 \
  --data-block-size=4096 --hash-block-size=4096 --data-blocks=8388608 \
  --salt=4bdd7e5905e476b7eee84e0d80a85d6a433952d1ca00c8b0a03520b15ba6a9c0 \
  verify "$GENTOOSHIT_AUDIT_STORE/@verity-service-v2/root.ext4" \
  "$GENTOOSHIT_AUDIT_STORE/@verity-service-v2/root.hash" \
  4621f49468f62ac5c38dcdb7fcafaabd4e0f8842df4b8743cd6a5dc6bb58a441

mkdir -p -m700 "$GENTOOSHIT_AUDIT_VIEW"/{old-normal,new-normal,old-content,new-content,media}
GENTOOSHIT_OLD_DATA=$(losetup --read-only --find --show "$GENTOOSHIT_AUDIT_STORE/@verity-service-v2/root.ext4")
GENTOOSHIT_OLD_TREE=$(losetup --read-only --find --show "$GENTOOSHIT_AUDIT_STORE/@verity-service-v2/root.hash")
GENTOOSHIT_OLD_NEUTRAL_DATA=$(losetup --read-only --find --show "$GENTOOSHIT_AUDIT_STORE/@verity-service-v2/root.ext4")
GENTOOSHIT_OLD_NEUTRAL_TREE=$(losetup --read-only --find --show "$GENTOOSHIT_AUDIT_STORE/@verity-service-v2/root.hash")
GENTOOSHIT_NEW_NEUTRAL_DATA=$(losetup --read-only --find --show "$GENTOOSHIT_AUDIT_STORE/@physical-service-B/root.ext4")
GENTOOSHIT_NEW_NEUTRAL_TREE=$(losetup --read-only --find --show "$GENTOOSHIT_AUDIT_STORE/@physical-service-B/root.hash")

veritysetup --no-superblock --format=1 --hash=sha256 \
  --data-block-size=4096 --hash-block-size=4096 --data-blocks=8388608 \
  --salt=4bdd7e5905e476b7eee84e0d80a85d6a433952d1ca00c8b0a03520b15ba6a9c0 \
  open "$GENTOOSHIT_OLD_DATA" physical-audit-old "$GENTOOSHIT_OLD_TREE" \
  4621f49468f62ac5c38dcdb7fcafaabd4e0f8842df4b8743cd6a5dc6bb58a441
veritysetup --no-superblock --format=1 --hash=sha256 \
  --data-block-size=4096 --hash-block-size=4096 --data-blocks=8388608 \
  --salt=4bdd7e5905e476b7eee84e0d80a85d6a433952d1ca00c8b0a03520b15ba6a9c0 \
  open "$GENTOOSHIT_OLD_NEUTRAL_DATA" physical-audit-old-neutral \
  "$GENTOOSHIT_OLD_NEUTRAL_TREE" \
  4621f49468f62ac5c38dcdb7fcafaabd4e0f8842df4b8743cd6a5dc6bb58a441
veritysetup --no-superblock --format=1 --hash=sha256 \
  --data-block-size=4096 --hash-block-size=4096 --data-blocks=8388608 \
  --salt=f284dd7dea616b41212ab1038272e5ce0cee31dd7eedd2f2870feb1f597c9866 \
  open "$GENTOOSHIT_NEW_NEUTRAL_DATA" physical-audit-new-neutral \
  "$GENTOOSHIT_NEW_NEUTRAL_TREE" \
  e35b193c9e0ec37b100f2634da56b717a591057f159eff032628b116a4656e3c

mount -t ext4 -o ro,noload,nosuid,nodev,noexec \
  /dev/mapper/physical-audit-old "$GENTOOSHIT_AUDIT_VIEW/old-normal"
mount -t ext4 -o ro,noload,nosuid,nodev,noexec \
  /dev/mapper/gentooshit-physical-verified-root "$GENTOOSHIT_AUDIT_VIEW/new-normal"
mount -t ext4 -o ro,noload,nosuid,nodev,noexec,context=system_u:object_r:mnt_t \
  /dev/mapper/physical-audit-old-neutral "$GENTOOSHIT_AUDIT_VIEW/old-content"
mount -t ext4 -o ro,noload,nosuid,nodev,noexec,context=system_u:object_r:mnt_t \
  /dev/mapper/physical-audit-new-neutral "$GENTOOSHIT_AUDIT_VIEW/new-content"
```

The normal mounts retain the source SELinux xattrs. The neutral mounts make
`shadow_t` and other otherwise unreadable bytes visible to the confined
auditor without relabeling either image. Each mapping uses its own two
read-only loops. The auditor independently checks every mapping, backing
file, ext4 UUID, root hash, salt and mount flag before comparing contents.

## Authenticate the audit medium and run

The whole-media digest must come from a trusted off-media release record.
The first ISO in the trial used `xorriso -R` and preserved UID 1000, so the
auditor rejected its manifest. Build the final ISO with `xorriso -r`, which
normalizes on-media ownership to root. This example uses the exact trial
digest and a QEMU CD-ROM; a later release must use its own independent pin:

```sh
[[ $(blockdev --getro /dev/sr0) == 1 ]]
[[ $(sha256sum /dev/sr0 | cut -d' ' -f1) == d192d84f72d090e3b0e4b82635d4bed0bad9d1c4c67ddb7c1b8f383e3790e1c2 ]]
mount -t iso9660 -o ro,nosuid,nodev,noexec /dev/sr0 "$GENTOOSHIT_AUDIT_VIEW/media"
(cd "$GENTOOSHIT_AUDIT_VIEW/media" && sha256sum -c --status SHA256SUMS)
python3 "$GENTOOSHIT_AUDIT_VIEW/media/audit-physical-verity-service.py" \
  --old-labeled "$GENTOOSHIT_AUDIT_VIEW/old-normal" \
  --new-labeled "$GENTOOSHIT_AUDIT_VIEW/new-normal" \
  --old-content "$GENTOOSHIT_AUDIT_VIEW/old-content" \
  --new-content "$GENTOOSHIT_AUDIT_VIEW/new-content" \
  --archive "$GENTOOSHIT_AUDIT_VIEW/media/modules.tar"
```

The successful JSON must report `reviewed-physical-service-delta`, 742152
common entries, 47 module entries and both full data ranges. The trial's
report SHA-256 was
`fa4b41a4e197bef51346a33e1ef94b17875b6eb18e3d13268578554801cd8e8b`.
If any command fails, do not treat the candidate as approved.

## Close the audit views

After the audit process has exited, return to `/` so the ISO mount is not
held by the shell. Stop on an unmount failure and inspect the remaining
mounts before deleting anything:

```sh
cd /
umount "$GENTOOSHIT_AUDIT_VIEW/media"
umount "$GENTOOSHIT_AUDIT_VIEW/old-content"
umount "$GENTOOSHIT_AUDIT_VIEW/new-content"
umount "$GENTOOSHIT_AUDIT_VIEW/old-normal"
umount "$GENTOOSHIT_AUDIT_VIEW/new-normal"
veritysetup close physical-audit-old-neutral
veritysetup close physical-audit-new-neutral
veritysetup close physical-audit-old
losetup -d "$GENTOOSHIT_OLD_DATA" "$GENTOOSHIT_OLD_TREE" \
  "$GENTOOSHIT_OLD_NEUTRAL_DATA" "$GENTOOSHIT_OLD_NEUTRAL_TREE" \
  "$GENTOOSHIT_NEW_NEUTRAL_DATA" "$GENTOOSHIT_NEW_NEUTRAL_TREE"
```

The running root's original two loops and mapping stay active until normal
shutdown. The [run record](../artifacts/physical-verity-service-full-content-audit-20261027.md)
includes cleanup, varstore, ESP and temporary LUKS keyslot checks. A future
signer must run an equivalent independent audit **before** signing a new
physical release; this after-the-fact procedure alone is not that gate.
The [signer-host pre-sign profile](19-physical-service-presign-audit.md)
uses an encrypted read-only export bundle and repeats the complete audit
before a subsequent physical service B signature.
