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
`@physical-service-B` (`ro=true`), writable `@verity-state-v1`, and writable
`@swap`. The B image and tree are owner-only `0600` files labeled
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
