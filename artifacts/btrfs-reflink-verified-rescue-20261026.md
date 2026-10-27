# In-image authentication of a reflinked Btrfs send stream · 2026-10-26 UTC

## Why the reflink works here

The canonical `offline-a-pamd5b.send` file and the disposable
`rescue-stream-trial.raw` are on the **same external, LUKS-encrypted Btrfs
filesystem**. The latter is a reflink plus 212 bytes of sector padding: its
logical size is 20,240,404,480 bytes, while `btrfs filesystem du` reported
18.85 GiB shared and only 4 KiB exclusive. QEMU exposed this file as a
read-only virtio block device. No second 19 GiB copy was needed to give the
signed rescue environment direct access to the stream. A reflink is still on
the same physical disk and does not create another off-device backup.

Moving those bytes *into* a separate Btrfs filesystem image would cross a
filesystem boundary and require an actual copy or send/receive. This trial
kept the stream as a raw read-only block device and used a separate sparse
32 GiB Btrfs image for the receiver. Both images reside inside the outer
encrypted backup disk; the receiver itself has no nested LUKS header.

## Signed image and trust inputs

The enforcing PAMD5B Gentoo VM built a fresh dracut initramfs with
`crypt selinux btrfs`, omitting `systemd resume`. Its overlay contained
[`verify-recovery-stream-initrd.sh`](../scripts/verify-recovery-stream-initrd.sh),
the exact 18-name profile, the dedicated Ed25519 public PEM, and a detached
signature plus manifest copied from the verified external bundle. Dracut
installed Gentoo's `openssl`, `sha256sum`, `head`, `stat`, and `blockdev` with
their dependencies. `lsinitrd` showed all trust files, tools, the verifier,
and the SELinux loader. An initial dracut attempt used its temporary parent
as the `--include` source, triggering a recursive copy; that image was
discarded. The signed image was rebuilt from an isolated `overlay/` source
and inspected before export. The six exported UKI inputs were SHA-pinned and
checked against the restored-root LUKS/Btrfs IDs and reviewed command-line
template. The host's own db key signed only the disposable
`Rescue-Verified.efi`, SHA-256
`1c1646f25b47217c0239844eb496374bf8c32e7bd3e817c18847b30225300d90`.
Its PE signature and exact `.linux`, `.initrd`, `.cmdline`, `.osrel` and
`.uname` sections were verified before use. The installed A/B UKIs were not
changed.

The effective dracut invocation inside the Gentoo guest was:

```sh
dracut --tmpdir /var/tmp/gentooshit-dracut/recovery-stream-20261026 \
  --no-hostonly --add 'crypt selinux btrfs' --omit 'systemd resume' \
  --include /var/tmp/gentooshit-dracut/recovery-stream-20261026/overlay / \
  --install '/usr/bin/openssl /usr/bin/sha256sum /usr/bin/head /usr/bin/stat /usr/bin/blockdev' \
  /var/tmp/gentooshit-dracut/recovery-stream-20261026/initramfs-recovery.img \
  7.3.0-gentoo-u20261026PAMD5B-strict
```

The root-owned overlay had `etc/gentooshit-recovery/{SHA256SUMS,
SHA256SUMS.ed25519,offdevice-20261026.files,recovery-ed25519.pub.pem}` and
`usr/bin/verify-recovery-stream-initrd.sh`. Its private parent was labeled
`gentooshit_dracut_tmp_t` under the enforcing guest. A future build should
stage a new signed manifest and verify its signature on the trusted host
before transferring the overlay over pinned SSH.

In the initramfs, the verifier requires a read-only block device of exactly
20,240,404,480 bytes; pins the public PEM SHA-256; checks the 64-byte
Ed25519 signature over the **exact manifest bytes**; matches all 18 manifest
entries, in order, to the embedded trusted profile; then hashes exactly the
first 20,240,404,268 bytes of the block device. The trailing 212 bytes of
sector padding are excluded from the digest and from `btrfs receive -e`.
This image authenticates the **stream** against an embedded signed manifest.
That embedded manifest's SHA-256 is
`f2412519c9d58db6531b86c644e3fd76b319ae366ac1d18f489692652ab38afa`.
It is a fixed, signed revision; later re-signing the external 18-file bundle
after repository documentation changes does not alter the already signed UKI.
The host-side [`verify-recovery-bundle.py`](../scripts/verify-recovery-bundle.py)
continues to authenticate all 18 backup files. Future stream versions need a
reviewed byte length, profile, signed manifest, and rebuilt UKI.

## VM run

The working root and ESP were same-filesystem reflinks of previously booted
encrypted images. All three EFI loader paths on the cloned ESP held the new
signed UKI. The copied OVMF variable store still used the project's own
PK/KEK/db. QEMU ran with one vCPU, `nice 10`, host affinity CPUs 4–5,
4 GiB RAM, no network, and no direct `-kernel` path. The other three Gentoo
VMs remained running. A private serial helper submitted the existing test
LUKS key without writing it to the serial log.

The VM reached `pre-mount:/#` after opening its LUKS2 root. The stream was
`/dev/vdd`, `blockdev --getro` returned `1`, and its size matched the pinned
sector-padded length. Running the embedded verifier returned **0** and printed
`Authenticated 20240404268 bytes of /dev/vdd using pinned Ed25519 manifest
and SHA-256.` The separate target `/dev/vdc` had Btrfs UUID
`2b438f46-f044-4e08-a4c5-fa2ac1ec7de6`, was writable, and had no existing
subvolumes before `btrfs receive -e` began. Receive returned **0** and made
subvolume ID 256, UUID `da88eb7e-5c35-a44e-b05a-74cff9f7e397`, with
`ro=true` and Received UUID
`c3037622-76fb-454b-9ffa-63c69be40655`, matching the source snapshot.
The received `world` and `fstab` hashes matched the prior trial:
`f45a001ac88db04689bd812bf8fa6051699fab67b7e6dd0e20de2d7ec07e8fce`
and `5f9aa79495c89cf285aaf4d59835c7f4a61f889a7243b5af99b891f1b6c0038c`.

Appending one byte to the initramfs manifest made the verifier fail on the
Ed25519 signature and return 1 **before** hashing the stream. The target was
then synced and unmounted, the test root LUKS mapping closed, and the VM
powered off. On a read-only host loop remount, the received subvolume still
had `ro=true`; `world`, the RX 9060 XT license and `fstab` hashes matched
their original values. `/etc/gshadow` remained `0:42`, mode `0440`, with
`security.selinux=system_u:object_r:shadow_t`.

A second, separate signed VM boot used another reflink of the ESP and root,
plus a reflink of the stream with **only its first byte** changed from `0x62`
to `0x00`. The changed stream had the same sector-padded length, remained
read-only to QEMU, and had only 4 KiB of exclusive Btrfs extents after sync.
The same in-image verifier read the full stream, printed `FAIL: stream SHA-256
mismatch`, and returned **1**. No receive target was attached to that VM.
Its LUKS mapping was closed and the VM powered off. The canonical backup
stream and the successful receiver were untouched by this negative test.

## Off-device bundle refresh

The earlier signed recovery directory was retained intact. A sibling
`gentooshit-backup-validation-20261026-v2` directory started with reflinks
of all 18 canonical files on the same external encrypted Btrfs filesystem.
Its `RECOVERY.md`, `BACKUP-MANIFEST.txt` and `source-tree-20261026.tar` were
refreshed; the tar contains this run record and the initramfs verifier. The
dedicated backup key signed a new `SHA256SUMS`, and the repository verifier
checked the signature, exact profile and hashes of all 18 files successfully.
The v2 canonical stream shared its entire 18.85 GiB extent set with the old
file and had zero exclusive bytes at the measurement. Mutable test images
remain outside both signed manifests.

## Boundaries

The rescue shell is still before SELinux policy load and has root access to
attached devices. The shell and this UKI must remain on protected offline
maintenance media, not the regular ESP. The stream is read-only to QEMU, but
the trusted host can still modify its backing file between the verification
read and the receive read. This trial does not establish atomic verification
and use against a compromised host. It also does not test a nested-LUKS
destination, physical firmware, keyboard or storage compatibility, or a
recovery path for application data outside the selected root subvolume.
The [read-only snapshot follow-up](btrfs-readonly-stream-20261026.md)
tested one way to prevent ordinary writes to the host backing path and
recorded an fs-verity failure on this kernel.
