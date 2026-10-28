# Physical service A initrd bootstrap · 2026-10-28 UTC

The [physical A/B contract](../docs/20-physical-verity-ab-transaction.md)
requires a booted A recovery slot before staging a changed B release. The
current signed service B initrd and its hook bytes are pinned, so this
experiment **did not edit those B hook files**. It added separate A resolver
and state-mount hook sources, which require `slot=A` together with
`subvolume=@physical-service-A`. The existing opener, pre-mount and
strict SELinux pre-pivot hooks remain the same. The derivation and verifier
select the A sources only under an explicit A bootstrap profile. The
physical service signer's **B trial profile** still refuses A; a separate
A profile requires its own sealed host audit.
An exact source comparison requires the two A hooks to differ from their B
counterparts only in the slot/subvolume condition and header comment.

From the reviewed physical B manifest SHA-256
`d4073344b6484f97e96b9c14cf2d88d03e42aa986d0f8eeba7fa8e0489af7df3`,
an owner-only private manifest changed only `slot=B` to `slot=A` and
`@physical-service-B` to `@physical-service-A`. Its SHA-256 is
`ba5145e7b5d3a23897a998aabdae3fd21ac6969dac6a3715029bcb9e010912b3`.
It deliberately points to the **same reviewed ext4 data and tree bytes**
as physical B, with root hash
`e35b193c9e0ec37b100f2634da56b717a591057f159eff032628b116a4656e3c`.
This bootstraps a recovery slot from the already reviewed content; it is
not a new userspace release or a proof of state rollback.

The A initrd was derived from physical base SHA-256
`54ea5610b549897b1d0c8139895ee2f1cf7976548e67347d492b68de3bc87bf1`
and tool archive SHA-256
`9d59a72448a49ce3534a5419054f625ed8268df96f25a941929cabac4a205d07`.
Its compressed SHA-256 is
`8c1581d0dafe94fa8f0e65a2533fb129390b531fb8b92f6a68b1b1a8d48aae3f`;
the expanded archive SHA-256 is
`63a0feb3e121f144e863bfa7c49cd465cd5ec545ae9be1ebde39403dae9567aa`.
The complete 1,001-member verifier accepted the A manifest, both A hooks,
the selected tooling and all previously reviewed base members. The same
archive was rejected in B service mode, probe mode and with a wrong
manifest pin. A synthetic archive with an added byte in the A state hook
was also rejected after its complete archive digest was recomputed.
A separately rehashed manifest that claimed A while selecting the B
subvolume was rejected by the derivation tool before it created an output.

As a compatibility check, the edited derivation code regenerated the
existing B service archive from its original pinned inputs. `cmp` found it
byte-for-byte identical to the previously signed B initrd, SHA-256
`7b39d4911d4300b8132da3a8e05189f1df494fdbf7c92180fa609df5ee6bcccc`.
The B verifier still accepted that original archive under the original B
manifest. The signer's B trial now explicitly rejects `--verity-slot A`
before inspecting an export or reaching the signing key.

The A manifest and initrd are private, unsigned inputs under ignored
`qemu-run/`. No `@physical-service-A` subvolume was installed, no A UKI was
signed, and no A boot or fallback was claimed. Those steps require an
export of the VM's installed A bytes through the new A host pre-sign gate,
own-key UKI signing, live A verification and an actual A reboot before using it as a
known-good recovery slot.

A stopped copy of the physical B service VM's `root.raw`, `esp.raw` and
own-key `OVMF_VARS.fd` was reflinked to a separate private encrypted Btrfs
subvolume for the next trial. The three source files were mode `0600`, owned
by the operator, unused by QEMU and unmounted. The new subvolume is mode
`0700`; its OVMF copy has the source SHA-256
`a81099bcd91aa65c1312bcc9e403be01dd7a5668d680dbb48da70426ed9ac637`.
A separate `0700`, `ro=true` Btrfs snapshot preserves the stopped baseline.
The clone has not been booted or changed inside its LUKS store yet.

A private `0700` **unsigned UKI export** now contains the six reviewed
physical-service inputs. Five files were copied from the existing B export;
only `initramfs.img` was replaced by the A bootstrap archive. The exact
six-line `SHA256SUMS` has SHA-256
`2e9345c8b800f5e8dc7a2de271a95f17d86d4cc7aaa8c598d3240b0a4d58edaa`
and passed `sha256sum --check --strict`. All six files and the manifest are
operator-owned mode `0600`. The bzImage's embedded config matched the
exported config, SHA-256
`39551a324c2bf677068230d0ff497045d3bb2e173f492bb8a3de83830c3e1ae1`.
The physical NVMe/AMD/Realtek file-backed dm-verity Kconfig gate passed.
This validates staged inputs, not an A signature or an installed A root.

The A signer gate is now fixed to this manifest and the audited B data/tree
digests. It requires an encrypted, private read-only Btrfs bundle with only
`root.ext4` and `root.hash`, fs-verity on the tree, and two complete data
SHA-256 plus dm-verity passes. A trial bundle was reflinked from the sealed
B host inputs, protected with fs-verity and snapshotted read-only for a
**gate-code fixture**; this is not an export from the VM's future A store.
The real six-input A export passed the kernel, embedded config and initrd
checks, then the signer rejected a missing A bundle before creating a UKI.
The B signer path likewise still reached its pinned initrd gate and rejected
a missing B bundle. Both probes used public certificates only, with no
signing key. The postcopy UKI verifier has an A profile that requires the
same fixed A manifest pin. The live physical-service checker also accepts
A only with that manifest/root pin and an A.efi BootCurrent path; its A
mode has synthetic entry and pin tests but no boot result. No signed A UKI
exists yet to run through either full checker.

The sealed **gate-code fixture** passed the final `python3 -I` A host
auditor. It matched data SHA-256
`e28118aabd66bbc5a45e8e2d398bb35f3dba867e9a3cf0d158c3daf668621104`,
tree SHA-256
`30c584daacf45e15fe17055cf35a78782e43032f63b5162de5c5f444860f623f`,
and tree fs-verity measurement
`49665d587b5829f7c0200e9853e1def8ff91cc5c41932d7d285288e250f3c98a`.
It completed two full 32 GiB data SHA-256 and dm-verity passes, then
remeasured the tree and confirmed both input subvolumes remained `ro=true`.
Its private JSON report SHA-256 is
`3ca585bd71bd8fd3e4b249b77ad1e8af2aa0b65f8180b0ecdab1889419ae88a3`;
the error log is empty. These inputs were copied from the reviewed B host
bundle, not exported from the not-yet-created A slot in the VM. The same
gate must run on that later export before signing an A UKI.

A separate negative control copied the same two files through a writable
Btrfs snapshot, changed **one byte at offset 4 MiB** in only its ext4 data
file, then sealed a read-only snapshot. Its tree still had the expected
fs-verity measurement. The A host auditor exited 1 with `A root image
differs from reviewed B bytes` at the full data SHA gate; it produced no
success report and never reached dm-verity for that changed image. Both
negative-control subvolumes and files were removed. The positive A fixture
remained `ro=true` with exactly its two original files.
