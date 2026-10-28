# New force-off B candidate in an encrypted store · 2026-10-28 UTC

This is a **test-only, unsigned** B candidate for the clean physical kernel
`7.3.0-gentoo-u20261028PAMD4HVZC-strict`. It extends the
[own-key normal-root boot](physical-forceoff-ownkey-uki-boot-20261028.md),
whose mutable ext4 root does not test dm-verity. The new candidate has not
booted through a signed B UKI. There is no newly booted A recovery slot.

## Content and storage identity

The source was the retained read-only physical service B image. Its old
32 GiB data SHA-256 was
`e28118aabd66bbc5a45e8e2d398bb35f3dba867e9a3cf0d158c3daf668621104`.
A disposable strict-Enforcing VM changed the image to install the new
release's exact 13 signed in-tree modules and public build certificate and
to set the B trial release markers. The module mode/inventory gate passed
against Gentoo's relative `/lib -> usr/lib` layout. The later whole-tree
offline gate also passed: it checked the exact 13-path allowlist, the text
and binary dependency indexes, consistent vermagic and all 13 PKCS#7
signatures against the independently pinned public build certificate
(`ccdf67044a4c90e0b9e2f3aab35441dc5eb0c6e9fddc53c39f31ba7d3f96db25`).
There were zero external modules. The candidate's ext4 UUID remains
`dab50f26-7014-4a96-8ae2-310b0552af8e`. `e2fsck -fn` passed after the
update. The source and the candidate on the external drive remain separate
read-only Btrfs subvolumes.

| Reviewed value | New candidate |
| --- | --- |
| Ext4 image | 34,359,738,368 bytes; SHA-256 `78391e152575faf3bba9e43f542f27991e5fa5e4bd2dfa2f670af39133f1c0ee` |
| Hash tree | 270,553,088 bytes; SHA-256 `e66c84cee881d085f75ed674bff682e2a5352ec228a1223961d055df8c45f1bc` |
| Verity | SHA-256, 4 KiB blocks, 8,388,608 data blocks; salt `8de12966e1d971edb02018352c728a6d6fcc22c7ce74bcc79f50a6fc59028396`; root hash `c34c00895e3bd0e0ed3434e3ecef14d726ace4c7b7a975b0bda853cdca62318a` |
| LUKS2 store | UUID `2ac1c163-1179-4d20-ab6c-59f697217193`; 64 GiB raw test disk on the external encrypted Btrfs drive |
| Btrfs inside LUKS2 | UUID `89abecec-f409-415b-987e-005877a0ec41`; one device |
| Candidate manifest | `physical-file-v1`, slot B; SHA-256 `586b20801493c61818184c535f21f03184feed33751051e0b0060d76d12ce240` |

The new store was formatted inside a disposable Gentoo VM with AES-XTS-512
LUKS2 and Argon2id. Its distinct 64-byte test passphrase exists only in
owner-only host tmpfs while trials continue. No private key or passphrase is
in the candidate, manifest, repository, or VM disk. The store currently has
`@physical-service-B` and `@physical-service-A` (`ro=true`), writable
`@verity-state-v1`, and writable `@swap`. The B image and tree are owner-only `0600` files labeled
`system_u:object_r:lvm_var_lib_t`; the B subvolume is `0700` and
`system_u:object_r:mnt_t`.

The state subvolume was populated from the verified ext4 image: `/var`
contained 5.6 GiB and `/home` 84 KiB. An empty transient dracut directory
was omitted; an empty swap mountpoint was recreated with the reviewed label.
The state root is `0700`/`mnt_t`, `/var` is `0755`/`var_t`, `/home` is
`0711`/`home_root_t`, and the copied DNS file is `0644`/`net_conf_t`.
The separate `@swap` is `0755`/`var_lib_t` with a 2 GiB `0600`/`swapfile_t`
NOCOW swapfile; `btrfs inspect-internal map-swapfile` succeeded. The swap
has not yet been activated in a B service boot.

## Verification and limits

Provisioning and inspection used at most two host CPUs (10–11), 4 GiB guest
RAM and nice 10. The Btrfs-capable PAMD5D kernel was used **only to prepare
and inspect** the store; it is not the new B release kernel. Gentoo strict
SELinux stayed Enforcing and the audit counters were enabled with zero lost
records. After the sparse image transfer, both entire file SHA-256 values
matched their independent pins and `veritysetup verify` accepted all
8,388,608 data blocks. GNU tar's sparse mode miscopied the fs-verity-enabled
hash tree once; that partial copy was replaced with a direct byte stream and
the full digest and verity checks passed. Do not use a successful tar exit
alone as evidence for this tree.

The final gate reopened the store with a **read-only LUKS mapping** and
read-only top-level Btrfs mount, bound it to the stable
`/dev/disk/by-id/virtio-FORCEOFFSTORE01` alias, checked the separately pinned
manifest and UUIDs, the sealed B subvolume, both whole-file digests,
the ext4 superblock, complete dm-verity, and unchanged files and device chain
after verification. It returned
`complete-data-tree-and-readonly-luks-store` with the values above. The VM
then unmounted, closed the mapper and shut down cleanly.

The separate module gate initially could not find the offline tree because
strict SELinux forbids `kmod_t` from traversing the `/mnt` mountpoint type.
The same byte-identical module tree resolved on the host. The verifier now
copies the reviewed module and index bytes into an owner-only temporary
loader view, labels only that view for `kmod_t`, rejects paths outside the
reviewed set, and compares the copied module hashes with the bytes used for
PKCS#7 verification. In the strict-Enforcing VM, the final script SHA-256
`ffcf779c4e4e0944caf679b31bdc747271cc5100270ca389c40d56c27f4dcbc7`
reported `Verified PKCS#7 signatures on 13 installed modules` for the
sealed candidate. Audit was enabled with zero lost records. The VM was
unmounted and shut down cleanly after this gate too.

Strict SELinux prevented `blkid` in `fsadm_t` from reading the more narrowly
labeled raw image, although `veritysetup` in `lvm_t` could. The candidate
gate now reads ext4 magic, extents feature, geometry and UUID directly from
the already pinned image. Tests reject changes to those fields. This avoids
broadening the image label merely to run the audit.

The next release gate must audit the changed root against the retained
source, sign a matching B UKI,
boot it with the encrypted state and its live checker, and establish and boot
a known-good A before any B promotion or rollback claim. Real Intel, AMD,
NVIDIA and motherboard tests remain open.

## New-generation pre-sign audit preparation

A later strict-Enforcing guest compared the previous physical B image with
this B candidate on separate read-only ext4 devices. The preserved-label
mounts correctly denied a direct content read of `shadow_t`; the same
devices were remounted `ro,noload,nosuid,nodev,noexec` with temporary
`context=system_u:object_r:mnt_t` for the **complete** content comparison.
`diff -qr --no-dereference` exited 1 with no diagnostic and exactly two
lines: only the new kernel release tree was added, and `usr/lib/os-release`
changed. Its output SHA-256 was
`8fbb7d2465fe578f037291808dc3618d6467f1880e3f748a1f61dab4660a568f`.
On preserved-label mounts, `rsync -aHAXn --delete --numeric-ids` exited 0
without diagnostics. Its 50 lines were exactly the 47 new module archive
entries plus the changed `usr/lib/`, `usr/lib/modules/` and `os-release`
timestamps; output SHA-256 was
`e3345d77f95ac4e20e3d3364c6f521f70f4a9983d0a80049287a402ce2d9064c`.
The complete common-entry walk accepted **742,199 entries**, including
owners, modes, ACL/SELinux xattrs, symlinks and hardlink topology. The
guest's audit was enabled with zero lost records, and the VM shut down
after unmounting both views. These guest checks do not replace the separate
host pre-sign gate.

An owner-only `0700`, `ro=true` Btrfs audit bundle on the external encrypted
drive now holds exact `0400` files `old.ext4`, `old.hash`, `new.ext4`,
`new.hash`, `modules.tar`. The image/tree files reflink the separately sealed
sources; the bundle's exclusive usage was 28.64 MiB. The 30,033,920-byte
module archive has SHA-256
`fe58a32be0576ac5b16522f80a446f2069e4b7e35cfe428b407efffe19e0c307`
and exactly 47 root-owned entries, including 13 `.ko` files and one public
certificate. `tar --compare` passed against the sealed candidate. The
fs-verity measurements are `49665d587b5829f7c0200e9853e1def8ff91cc5c41932d7d285288e250f3c98a`
for `old.hash`, `7e7d413687b5182d9a7729702a1620dafc984aba2f7f18e142017cf36abbce32`
for `new.hash`, and
`db7c46b757ae8db9b4068a764abef6f87ced998842287e21e17f7fd63ef885ae`
for `modules.tar`.

The fixed [new host pre-sign gate](../scripts/audit-physical-forceoff-b-host-presign.py)
checks these pins, both complete 32 GiB data/tree pairs before FUSE review,
the full file and metadata delta, and both verity pairs again afterward.
Its first live run failed closed with EIO. The replacement-bundle run
completed with exit code 0 and an empty error log. Its host-retained JSON
report SHA-256 is
`c61ecdb11852eae7a8b8fa0011984847263e28befd7d2f0846bfd4e7c185db80`:
742,199 common entries, the exact one-file `os-release` change, the new
13-module tree and 47 archive entries, both complete 32 GiB data/tree
verity pairs before and after the FUSE inspection, and the reviewed new
data/root hashes. Both temporary FUSE mounts and the reflink inspection
view were removed. **No B UKI has been signed or booted from this result.**
The [physical UKI signer](../scripts/build-exported-uki.sh) now requires
that gate for the new `--physical-forceoff-b-trial` profile and rejects the
old B manifest pin.

### fs-verity read failure and replacement inputs

The first sealed host bundle's `new.hash` returned EIO during the host gate.
The original external candidate's fs-verity-enabled `root.hash` later did
the same. Both files' fs-verity-free reflink copies read completely and had
the pinned tree SHA-256 listed above; Btrfs device error counters remained
zero. This points to the fs-verity read path, but does **not** establish the
kernel root cause. The first bundle and candidate are retained as failed
evidence and must not be used for signing or boot preparation.

A fresh candidate Btrfs snapshot replaced only `root.hash` with an
independent **bytewise copy** of the matching tree. Its 32 GiB ext4 image
still shares the previously verified extents. The replacement hash file was
fs-verity enabled, matched the same fs-verity measurement
`7e7d413687b5182d9a7729702a1620dafc984aba2f7f18e142017cf36abbce32`,
and passed repeated full reads after cache-drop hints. The new candidate is
`physical-forceoff-b-candidate-v2-20261028`, `ro=true`, with the unchanged
data/tree digests and root hash above.

The second sealed host bundle,
`physical-forceoff-b-audit-sealed-v2-20261028`, reflinks only the two large
ext4 images. Both 258 MiB hash trees and the 30 MiB module tar were copied
bytewise before fs-verity was enabled. All three passed two full cold-read
rounds with their original content digests and fs-verity measurements; the
bundle is `ro=true` with five owner-only `0400` files. A second full host
pre-sign run is now active against this replacement bundle. Its result is
pending. The encrypted B service store contains its own separately copied
hash file, without fs-verity; its prior full read-only LUKS/Btrfs candidate
gate passed, but live B boot remains untested.

### Unsigned B boot inputs

During the second host audit, a disposable strict-Enforcing Gentoo VM
built a new-release Btrfs/LUKS base initrd with Dracut 112. It included
`crypt`, `btrfs`, `selinux` and `rootfs-block`, omitted VM/resume/systemd
modules, and passed the independent 989-member physical Btrfs initrd gate.
Its SHA-256 is
`f754c35114e8c785d50f1c5619b47c3da17a455317d473848321f3398b97d187`.
The guest audit was enabled with zero lost records and no recent AVC; its
private build log had no warning/error/failure match. The guest shut down
normally after exporting the public initrd bytes.

The pinned older tool archive
`9d59a72448a49ce3534a5419054f625ed8268df96f25a941929cabac4a205d07`
was used only to derive four reviewed binaries and the fixed physical
verity/state hooks. The resulting **unsigned** B service initrd has SHA-256
`44f7bef321924dca9bb6ff7423dc1aaffb3ad094f0618af66ab78258892ee257`,
expanded archive SHA-256
`24f3819007a9b9e65a371578af1ff6543b67f8c567cd14bd95cbf1037bc75c17`
and 1,001 members. `verify-physical-initrd.py` accepted its B manifest,
LUKS/store/ext4 UUIDs, root hash, selected hooks and full archive.

The private six-file UKI export has SHA256SUMS digest
`bdc9460c5d88e7e969992b2ab8615fdd7a5a851e9d99ecaf07a472247670e35a`.
It binds the clean physical kernel SHA-256
`e9a5fb2a224bfb627e311804984f750f9c286287199ab37cce19306bfca8484e`,
the B service initrd, exact signed storage command line, candidate
`os-release`, kernel config and release. It is a prepared input, **not a
signed UKI or boot result**.

A separate **test-only** RSA-4096 PK/KEK/db hierarchy was generated in
owner-only host tmpfs for the pending A/B UKIs. The public DER SHA-256 pins
are PK `21d2db589283a18b505662d9238fff992e8c7a23e70ced8d2aa5640cfc61f62d`,
KEK `c9a002439033fc173db01620660ea53540d6823d8f99600a8dc3e0395ee96e0b`,
and db `7e169606f89476b7d9e6ad6b8f910e848d67d84e6ad17aa3e4b54e3982597d55`.
An empty OVMF template was enrolled with those exact three certificates,
Secure Boot enabled and no Microsoft trust; its preboot varstore SHA-256 is
`311bed303ae3dd9ca993667ebc5d383d72e9dc561866edf3755ea3fa5dfefce0`.
Independent verification passed using only retained public certificates.
PK and KEK private keys were then retired from tmpfs. The db private key
remains only in owner-only tmpfs until both reviewed UKIs can be signed;
no UKI has been signed from this hierarchy yet.

The fresh test ESP is a private 256 MiB GPT disk with one 128 MiB FAT32
EFI System Partition at LBA 2048, PARTUUID
`0b07d76c-2d8a-43be-975e-0c10a77f8efa`. Its FAT UUID is `643F-16EC`.
`sfdisk`, `parted`, `blkid` and a complete partition-image byte comparison
agreed on the layout. The blank pre-UKI ESP SHA-256 is
`349210a9d66477846fac8a064c983cef1d8d2219bf606b671a08642751ac5896`;
it contains no signed UKI yet.

Both real six-file exports were passed to the physical UKI signer with this
db certificate and an intentionally absent audit bundle. B and A each
passed the new physical kernel configuration, embedded bzImage config and
complete 1,001-member service initrd checks, then failed closed at the
missing host audit input. Neither negative control created an output UKI.
The B and A private negative-control logs remain in ignored runtime storage.

### Provisional A bootstrap inputs

An A manifest was derived from the same B image/tree identity by changing
only `slot=A` and `subvolume=@physical-service-A`. Its SHA-256 is
`8bebe206b93fa50d011fb718daf29afc887dcf580fd31463aa8850b866941d28`.
The A-specific initrd, derived from the same 989-member base and pinned
tool archive, has SHA-256
`a76509d13178ebf85c8b2640f5bb35879c62437c435012083bc69bc011445b8d`
and 1,001 members. The complete A bootstrap initrd gate accepted its own
manifest, storage UUIDs and the same verity root hash. The six-file
**unsigned** A export SHA256SUMS digest is
`31d7a733fe0d065ff473ceea44305e640fd0b0a26c120e9c914a88f6caf2a1c7`.
The encrypted store now has `@physical-service-A`, made as a read-only
snapshot of its sealed B subvolume. A has exactly two owner-only `0600`
files, retains the `system_u:object_r:mnt_t` subvolume and
`lvm_var_lib_t` file labels, and its tree SHA-256 matches the A manifest.
The guest was strict Enforcing with zero lost audit records and shut down
cleanly after closing the LUKS mapper. At this staging point A was not
signed or booted; the snapshot alone was not a known-good recovery baseline.

The new [A host auditor](../scripts/audit-physical-forceoff-a-bootstrap-presign.py)
and `--physical-forceoff-a-bootstrap` signer route are separate from the
older A trial. A private encrypted-Btrfs A audit bundle now contains only
mode-`0400` `root.ext4` and `root.hash`: the large image reflinks the new B
candidate, while the tree is an independent bytewise copy with fs-verity
measurement `7e7d413687b5182d9a7729702a1620dafc984aba2f7f18e142017cf36abbce32`.
The bundle is `ro=true`; two full cold reads of its tree and the new A
auditor's manifest, storage and fs-verity preflight passed. The full A host
audit then exited 0 with an empty error log and an owner-only JSON report,
SHA-256
`e8ea0f79ec4f77c925e83f5b2b82a6d5fb8d79674d39333cf78a688bbc554ff9`.
It records two complete 32 GiB SHA-256 and dm-verity passes, the pinned A
manifest, data/tree SHA-256, root hash and tree fs-verity measurement. The
bundle remained `ro=true`. This audit preceded the A signature below;
it did not itself prove an A boot.

### Prepared postcopy and live gates

The independent signed-UKI verifier now has force-off A/B profiles that
require their respective new manifest pins; the live boot gate has a
separate force-off mode requiring those pins, the new root hash and exact
`B-20261028` content marker. The old A bootstrap mode remains separate.
The host suite passed 226 tests after these changes. The A and B signed
UKIs subsequently passed separate postcopy gates below.

A private 16-file read-only ISO was staged for the later VM live gate. It
contains the current verifier scripts, both manifests, exact module path
allowlist, boot command line and the new public PK/KEK/db certificates.
Its internal `SHA256SUMS` digest is
`3d4e7eb06c9e0faa9ed0d32c7986a89eff9b3e83dbb0083bfe213d1c700c5acb`;
the complete ISO SHA-256 is
`ed9a0fd590baa0236ba8f542d6d99d8fc58945acd87b106660d4c92d31166cb0`.
Rock Ridge lists exactly 16 root-owned regular files, and every extracted
file matched the staged bundle byte for byte. A and B invocations reached
the expected non-root refusal on the host after their internal checksum
checks. The ISO still needs full guest hash verification before mounting
and an actual live A/B boot result.

### A own-key UKI and postcopy rejection

With the A host audit complete, the A signer repeated both full 32 GiB
SHA-256/dm-verity passes and accepted the same A manifest, tree measurement
and root hash before signing under the disposable own-key db. It exited 0;
its private log SHA-256 is
`a9b04f4024914a1ad14dcae6a22682f206a7ffb771a6157f4112cab5b2e3c841`.
The owner-only signed `A-forceoff.efi` is 24,001,920 bytes with SHA-256
`17c4e2662dea205f3651b8c03139e2833562f7bebf3dd06c86706a122b07f678`.
The separate postcopy gate accepted its PE signature, exact kernel/initrd
sections, current db DER pin, A manifest and verity root; its JSON report
SHA-256 is
`5fa16451057e9c0192951f02aebffa6d381e5586f488b6dbca06d517a250f8ba`.

A one-bit change at offset `0x30000` in a reflinked copy's PE `.linux`
section gave the copy SHA-256
`479647c05941fb3474b088ef3eb317d09b84d66124a215d37f83e50eab4f76da`.
Even with that new whole-file digest supplied as the expected pin, the
same postcopy gate rejected it at PE signature verification. The changed
copy was removed after checking that the original A UKI digest remained
unchanged. At this point the db private key remained in tmpfs for B; A was
not yet on the ESP or booted.

### B own-key UKI and postcopy rejection

The B signer ran as a two-core-limited detached user service after an
earlier API session ended unexpectedly during FUSE comparison. It repeated
the complete sealed-host B audit: both old/new 32 GiB SHA-256 and dm-verity
passes before inspection, full FUSE `diff` and `rsync`, 742,199 common
file/label/metadata entries, the 47-entry signed-module archive, then full
old/new dm-verity passes again. Its audit JSON matched the independently
completed host audit exactly. The signer service exited 0; its log SHA-256
is `7cda66c5197fa00102b1d6cc6424dff1189c8c6e238abdbf0e31121a225de214`.
Both FUSE mounts and their reflink views were removed before completion.

The owner-only signed `B-forceoff.efi` is 24,001,920 bytes with SHA-256
`ac211785aedd3e4a69bb6072f05dc7cdc479d335838f9404731bf83ed1674039`.
The independent postcopy gate accepted its PE signature, exact bzImage and
initrd sections, own-key db DER pin, B manifest, image UUID and dm-verity
root hash. Its JSON report SHA-256 is
`75746d64bb70d26aac9f212ed7837cd134788331125915120e74e462a4c98e95`;
the error log is empty. A one-bit change at offset `0x30000` in a reflinked
copy gave SHA-256
`51afc8170782567c0ce6a1627e9060d0cbdde120573e3bc71664ff32e24fa5e1`.
Even with that altered whole-file hash supplied as the expected pin, the
verifier rejected its PE signature. The changed copy was removed and the
original B hash rechecked. A mode-`0400` reflink baseline preserves the
signed B bytes with zero exclusive extents.

Both force-off UKIs are now signed and host-verified under the same disposable
db. The publication and key retirement below preceded any VM boot.

### Stopped ESP publication and private-key retirement

The two-UKI retirement preflight accepted both signed UKIs and the exact
own-key OVMF varstore without deleting any key. The first publication
attempt failed before copying a UKI because unprivileged host `blkid`
returned no FAT UUID for its UDisks loop, while `lsblk` reported the pinned
`643F-16EC`. The loop detached and the trial ESP still matched its blank
baseline SHA-256
`349210a9d66477846fac8a064c983cef1d8d2219bf606b671a08642751ac5896`.
The private publisher now reads that UUID through `lsblk`, while retaining
the whole-disk hash, PARTUUID, partition geometry and mounted FAT checks.

Publication installed exactly `EFI/Gentoo/A.efi`, `EFI/Gentoo/B.efi` and
the B `EFI/BOOT/BOOTX64.EFI` fallback. The stopped ESP SHA-256 became
`05b3fb75b696da92c2903bd1e93ebebb7ee3811490d0e2d55c21185621285fdc`.
The first read-only inspection reached a host permission refusal from
`blockdev --getro`; kernel sysfs reported both loop and partition read-only.
After switching that private check to sysfs, the independent read-only
inspection accepted the exact GPT/FAT identifiers, three-file inventory,
A/B/fallback hashes and both PE signatures and payloads. It unmounted and
detached the loop, and the whole ESP digest stayed unchanged. A mode-`0400`
preboot reflink of this **published** ESP matches the digest with zero
exclusive extents.

The actual retirement gate then repeated both UKI and OVMF checks and
deleted only this trial's private signing directory from owner-only tmpfs.
The directory is absent; public PK/KEK/db certificates remain. The separate
temporary LUKS unlock key is still in tmpfs for the VM trial. Neither slot
has booted under this new A/B varstore yet.
