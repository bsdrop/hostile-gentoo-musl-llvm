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
`qemu-run/`. The A subvolume has since been staged and exported from a
disposable VM clone, and a new-key A UKI was signed and independently
verified. No A boot or fallback was claimed. Live A verification and an
actual A reboot remain before A can be used as a known-good recovery slot.

A stopped copy of the physical B service VM's `root.raw`, `esp.raw` and
own-key `OVMF_VARS.fd` was reflinked to a separate private encrypted Btrfs
subvolume for the next trial. The three source files were mode `0600`, owned
by the operator, unused by QEMU and unmounted. The new subvolume is mode
`0700`; its OVMF copy has the source SHA-256
`a81099bcd91aa65c1312bcc9e403be01dd7a5668d680dbb48da70426ed9ac637`.
A separate `0700`, `ro=true` Btrfs snapshot preserves the stopped baseline.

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
This input gate alone did not prove an A signature or successful A boot;
the later signature check is recorded below.

The A signer gate is now fixed to this manifest and the audited B data/tree
digests. It requires an encrypted, private read-only Btrfs bundle with only
`root.ext4` and `root.hash`, fs-verity on the tree, and two complete data
SHA-256 plus dm-verity passes. A trial bundle was reflinked from the sealed
B host inputs, protected with fs-verity and snapshotted read-only for a
**gate-code fixture**; this is not an export from the VM's actual A store.
The real six-input A export passed the kernel, embedded config and initrd
checks, then the signer rejected a missing A bundle before creating a UKI.
The B signer path likewise still reached its pinned initrd gate and rejected
a missing B bundle. Both probes used public certificates only, with no
signing key. The postcopy UKI verifier has an A profile that requires the
same fixed A manifest pin. The live physical-service checker also accepts
A only with that manifest/root pin and an A.efi BootCurrent path; its A
mode has synthetic entry and pin tests but no boot result. The independent
postcopy result for the signed A UKI is recorded below.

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
bundle, not exported from the A slot in the VM. That fixture alone did
not authorize signing; the actual VM export was audited separately below.

A separate negative control copied the same two files through a writable
Btrfs snapshot, changed **one byte at offset 4 MiB** in only its ext4 data
file, then sealed a read-only snapshot. Its tree still had the expected
fs-verity measurement. The A host auditor exited 1 with `A root image
differs from reviewed B bytes` at the full data SHA gate; it produced no
success report and never reached dm-verity for that changed image. Both
negative-control subvolumes and files were removed. The positive A fixture
remained `ro=true` with exactly its two original files.

## Actual A store staging and export

The stopped physical service disk was booted twice with its own-key OVMF
and signed B UKI, on 2 vCPUs pinned to host CPUs 10–11. It had no guest NIC
or Virtio storage. A temporary printable LUKS keyslot 3 was added **only to
the writable clone** for serial input; the source and read-only baseline
still showed slots 0–2, and both the original binary key and temporary
key passed a clone-only test unlock. The key lives in owner-only tmpfs and
was never printed, placed in QEMU arguments or written into the guest.

Both boots reached `BootCurrent=0004`, strict SELinux Enforcing, a confined
`sysadm_u:sysadm_r:sysadm_t` login and the B dm-verity root. From that
running B, a separate temporary writable top-level Btrfs mount created
`@physical-service-A` as a **read-only snapshot** of
`@physical-service-B`; it was then unmounted. A had the expected root-owned
mode-`0600` 32 GiB image and 270,553,088-byte tree, tree SHA-256
`30c584daacf45e15fe17055cf35a78782e43032f63b5162de5c5f444860f623f`,
and passed a complete guest `veritysetup verify` against root hash
`e35b193c9e0ec37b100f2634da56b717a591057f159eff032628b116a4656e3c`.
After the writable mount was removed, the normal read-only store exposed
the A snapshot as `ro=true`, while the running B mapper kept its reviewed
root hash. The guest shut down normally; the clone's OVMF varstore still
passed the exact own-key certificate gate. A first console recheck failed
only because the check script assumed one space after `root hash:` in
`veritysetup status`; a whitespace-aware check then passed without changing
the VM's verified mapping.

A fresh 48 GiB sparse ext4 disk, UUID
`a5e1b3e8-94ac-48b0-87f2-1dc6b07efb09`, was attached as a third NVMe
for the second B boot. The guest confirmed A was read-only, copied only
its image and tree, checked their lengths and tree digest, synchronized the
files, unmounted the transport disk and shut down. The host opened that
transport disk through a **read-only loop and ext4 superblock**, with no
other visible mount alias. The copied tree SHA-256 matched the value above;
the complete exported A image SHA-256 was
`e28118aabd66bbc5a45e8e2d398bb35f3dba867e9a3cf0d158c3daf668621104`,
identical to the reviewed B bytes. The transport disk is not a trust anchor:
the host copied its files to encrypted Btrfs for separate sealing and audit.

The host staged exactly those two exported files in a private `0700`
encrypted-Btrfs subvolume, enabled fs-verity on the tree, set both files to
mode `0400`, and created a `ro=true` snapshot. The tree's fs-verity
measurement was
`49665d587b5829f7c0200e9853e1def8ff91cc5c41932d7d285288e250f3c98a`.
The export ext4 mount was read-only at both the VFS and superblock layers,
with no other mount alias; the transport loop was unmounted and detached
before the sealed-bundle audit. The auditor then made **two complete 32 GiB
data SHA-256 and dm-verity passes** over the actual A export, remeasured
fs-verity and rechecked the subvolume's read-only property. It exited 0,
with an empty error log and report SHA-256
`3ca585bd71bd8fd3e4b249b77ad1e8af2aa0b65f8180b0ecdab1889419ae88a3`.
The report matches the earlier B-byte fixture exactly because both bundles
contain the same reviewed image and tree bytes under the same A manifest.
This proves the exported A candidate's bytes before signing, not that an
A UKI has booted or that state rollback works.

## Separate own-key A/B signing trial prepared

The original service VM's signing private keys were disposed of after its
B trial. A **new disposable** RSA-4096 PK, KEK and db hierarchy was made
under owner-only `/run/user/1000` tmpfs for an A/B VM trial. The private
keys never entered the repository, guest disks or ESP. Public certificate
DER SHA-256 pins are PK
`96e493832d556593436a56f0b9c2a1aeed2b563f98026b1c9a35dee42a0f3dfa`,
KEK
`b8a65d8eab92ff5fe241b482efc7734bba7156580a1726ac58d772e22b664dde`,
and db
`68bfb03f00145353438dce03ae4be5c6285d6494c388d7f0cd2d23975c5ed983`.
Each private/public pair matched and files were mode `0600`. Public-only
copies were retained separately from the private keys.

A fresh blank OVMF template enrolled only those three certificates, with
Microsoft trust disabled. The new varstore SHA-256 was
`a1488e12f35a33f55cd0d0682c6a1138690112a1cf6033a735f5738a1a95a30d`;
the exact own-key varstore verifier passed using only the public copies.
An additional encrypted-Btrfs disk subvolume reflinked the stopped clone's
A-containing LUKS root and ESP and holds that new varstore. It has not
booted. Before a new-key A/B trial, **both** B and A UKIs must be signed
under this same db key after their separate host pre-sign gates. The old B
UKI in the copied ESP is signed by the earlier disposable key and cannot
serve as a known-good boot under the new varstore.
The candidate's public input pins were also saved in an owner-only host
JSON file outside the guest root and ESP, SHA-256
`d18a44f64c46b8ab9c2b9b0f8294c213d5300dcc708ac466938c3624d8fe3f9d`.

The A signer **repeated the full sealed-host A audit before signing** and
created a mode-`0600` UKI with SHA-256
`537997766e41ca899f44c4d5e281b4ff7cd1d6a52555083a2701d13650bb81c6`.
Its `.linux` hash was the pinned physical kernel
`a42ab05869863bca3ba34eae0a0c5079ec59cb53dc36299acdab622097c10608`;
its `.initrd` hash was the A bootstrap
`8c1581d0dafe94fa8f0e65a2533fb129390b531fb8b92f6a68b1b1a8d48aae3f`.
The separate [`verify-signed-uki.py`](../scripts/verify-signed-uki.py)
postcopy gate then accepted the new db PE signature, every UKI section,
the fixed A manifest and root hash using the public db certificate and
independent host pins. Its JSON report SHA-256 was
`130f0836e4996f671c65a57ae0ace66d17c9d62ca574c8f340a67fea30fa1b05`;
its error log was empty. This UKI is still only a private host output: it
has not been placed on an ESP or booted, and the same new-key B UKI is not
yet signed.

A one-byte-changed **copy** of the A UKI had SHA-256
`7506cc8ee475baf60144244694eaa7c7bf5354257f915ccbb916ae1211466026`.
Even when that altered digest was supplied as the expected whole-file pin,
the independent postcopy verifier rejected the PE signature with `Hash
doesn't match image` and produced no success report. The changed copy was
removed; the original A UKI still hashed to
`537997766e41ca899f44c4d5e281b4ff7cd1d6a52555083a2701d13650bb81c6`.
