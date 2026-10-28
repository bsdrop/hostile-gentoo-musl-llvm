# Physical service A initrd bootstrap · 2026-10-28 UTC

The [physical A/B contract](../docs/20-physical-verity-ab-transaction.md)
requires a booted A recovery slot before staging a changed B release. The
current signed service B initrd and its hook bytes are pinned, so this
experiment **did not edit those B hook files**. It added separate A resolver
and state-mount hook sources, which require `slot=A` together with
`subvolume=@physical-service-A`. The existing opener, pre-mount and
strict SELinux pre-pivot hooks remain the same. The derivation and verifier
select the A sources only under an explicit A bootstrap profile. The
physical service signer still refuses A under its fixed B trial profile.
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
signed, and no A boot or fallback was claimed. Those steps require a
separately reviewed A host pre-sign gate, a stopped VM clone, own-key UKI
signing, live A verification and an actual A reboot before using it as a
known-good recovery slot.

A stopped copy of the physical B service VM's `root.raw`, `esp.raw` and
own-key `OVMF_VARS.fd` was reflinked to a separate private encrypted Btrfs
subvolume for the next trial. The three source files were mode `0600`, owned
by the operator, unused by QEMU and unmounted. The new subvolume is mode
`0700`; its OVMF copy has the source SHA-256
`a81099bcd91aa65c1312bcc9e403be01dd7a5668d680dbb48da70426ed9ac637`.
A separate `0700`, `ro=true` Btrfs snapshot preserves the stopped baseline.
The clone has not been booted or changed inside its LUKS store yet.
