# Signed initrd root-hash probe inside LUKS2 · 2026-10-27 UTC

## Signed inputs and storage

The earlier [read-time fixture](verity-root-image-boot-probe-20261027.md)
attached a 32 MiB ext4 data image and its dm-verity tree as unencrypted VM
disks and typed the root hash in a rescue shell. This follow-up copied the
unchanged data and tree bytes **inside** a disposable V1 LUKS2/Btrfs VM root.
It used a private `@verity-probe-private` subvolume, root-owned mode 0700,
with both files root-owned mode 0600 and the subvolume's Btrfs `ro` property
set. The copy used `cp --reflink=always` within that Btrfs filesystem.
Its image and tree SHA-256 values match the earlier fixture:

- Data: `fc94e1d4c71c24f6594fefc27f5e76359bcb220ea35b54654715879ea0f6530c`
- Tree: `dfa486f376aefea3b68ccdd9387f951afa8ad5f03deacba83621ba212999a46a`

The root hash, salt, exact LUKS2 and Btrfs UUIDs, file names, sizes and
8,192-block geometry are in the
[probe manifest](../config/verified-root/probe-v1.manifest), SHA-256
`801e8e6fe94b4c2015e99d50c35470f706091e57a2b64da0e1cebeace15bd0eb`.
The [opener](../scripts/open-verified-root-probe.sh) reads that manifest only
from the initrd, checks it against the signed command line and unlocked
LUKS2/Btrfs identities, requires the private read-only subvolume and exact
file metadata, checks the small tree's SHA-256, then opens read-only loop and
dm-verity devices. It mounts ext4 `ro,nosuid,nodev,noexec,noload`, reads a
known marker and checks mapping status. Any failure closes its mappings and
mounts. The hash tree check is an early diagnostic; the UKI-held root hash is
the cryptographic anchor for dm-verity reads even if the tree changes later.

The root-owned manifest, opener, and
[pre-mount hook](../scripts/verified-root-probe-pre-mount.sh) were inspected
inside a freshly built Dracut initrd, SHA-256
`af6fcd1aa1d5ccfdbeaad82d976ecac990dcbe9df9bbf8a04a33719913e42e24`.
Its pre-mount hook invokes the opener automatically after Dracut unlocks
LUKS2. On success it drops to a probe shell; when that shell exits, it calls
Dracut's fatal path. On failure it calls that path immediately. Thus this
trial image cannot continue into the ordinary writable `@restored` root.
`lsinitrd` showed `crypt`, `btrfs` and `selinux`, no `systemd` or `resume`
module, and no signing key, SSH host key or LUKS test-key path.
The unsigned exported inputs were SHA-pinned, the V1 kernel's embedded
config and release were checked, and the resulting own-db-signed
`Probe-Verity-Auto.efi`, SHA-256
`77b53b531a973cae3f1beb492a5af6bf2d4fc49ca40ddb915fde8670077e7238`,
passed `verify-signed-uki.py` with the copied VM db certificate's DER SHA-256
`34c2ece77113299ee7559664b2c46f30caaa333c75f091c6b6ec6183c95917b5`.
An offline read of the **post-boot** OVMF varstore showed
`SecureBootEnable: ON` and exactly one PK, KEK and db certificate. Their DER
digests matched the three local VM public certificates exactly; the db DER
digest was the same value passed to the signed-UKI gate. This probe did not
copy the PK, KEK or db private signing keys into its initrd or VM disks.
The signed command line has no `rd.break`; the Dracut hook is what stops it.
Installed A/B UKIs were not changed.

Two build errors were corrected before this final UKI: Dracut's default
`/var/tmp` directory denied `depmod` under strict SELinux, so the build used
the existing private `gentooshit_dracut_tmp_t` path; a tar transfer initially
left the overlay owned by the guest's desktop UID, so ownership was changed
to root and the initrd rebuilt. An intermediate signed rescue UKI opened and
mounted the image but its exact-space status comparison falsely failed on
`veritysetup` output. The reviewed opener now parses the three status fields
individually; the final automatic UKI uses that corrected script.

## Isolated boot and negative tests

The final UKI booted from a copied own-key OVMF varstore with only its
LUKS2/Btrfs root disk attached: no plain data or hash disks. After the LUKS
passphrase, the hook automatically opened the two inner files through
read-only loops and dm-verity, mounted the ext4 fixture, and reached a
`verified-root:/#` probe shell. The marker read matched, and `veritysetup
status` reported `verified`, `readonly`, the expected root hash and the two
loop devices backed by `@verity-probe-private`. Exiting that shell printed
`FATAL: ... refusing the unverified normal root`; exiting the subsequent
Dracut failure shell powered the disposable VM off.

A **stopped** positive LUKS root disk was reflinked to a distinct negative
disk. In that clone only, the Btrfs `ro` property was cleared and the data
file replaced with a one-byte-corrupted file of the same size, owner and
mode; `ro=true` was restored before verification. The embedded-manifest
rescue opener returned 1 when dm-verity detected `data block 0 is corrupted`
during ext4 mount. It closed the mapping and both loops. The clone's hash
tree was then replaced with a one-byte-corrupted tree of the same size and
mode. The opener returned 1 at its signed tree-digest check before creating
a mapping. The final **automatic** UKI was booted against that corrupted
clone too: its pre-mount hook printed the tree-digest failure, called
Dracut's fatal path, left the verity mapping inactive and never mounted
`/sysroot`. The pristine positive disk and its UKI were not changed.

Every new VM had one vCPU, no network, nice level 10 and host CPU affinity
4–5. Only disposable trial VMs were shut down; all five pre-existing Gentoo
QEMU processes remained live.

## Remaining boundary

The verified ext4 image contains only two probe files. It is **not** a
Gentoo root, so this UKI intentionally never pivots. The normal A/B UKIs
still boot mutable Btrfs roots; they do not inherit this protection. The
probe shell runs before strict SELinux policy loading. `status: verified`
means blocks read so far were good; dm-verity checks further blocks when
read, rather than authenticating the whole image at mapping creation. The
copied OVMF enrollment and signing key are VM test identities, not physical
machine enrollment. The design still needs a complete root image, verified
policy load, separate writable state, normal boot and rollback tests,
hardware support, and an anti-rollback decision.
