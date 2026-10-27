# Own-key physical-profile dm-verity NVMe probe · 2026-10-27 UTC

## Scope and trust inputs

This isolated trial connects the physical-only AMD/NVMe kernel, a
`physical-file-v1` manifest, a signed UKI, encrypted Btrfs image storage,
dm-verity, and strict SELinux **before pivot**. The probe deliberately stops
before normal init. It is not a production physical install or a verified
service boot.

The stopped 64 GiB LUKS2 raw disk and 256 MiB GPT ESP from the VM A/B trial
were reflinked to a new private directory on encrypted host Btrfs. QEMU used
only those clones as two emulated NVMe drives. The original VM and raw files
were not stopped or written. The cloned root's LUKS header alone received a
temporary printable console passphrase, because the original correct key is
binary and cannot be sent through the emulated UART. Both keys passed
`cryptsetup open --test-passphrase` against that **cloned** header, whose LUKS
UUID remained `391b7412-33d0-4387-a894-960de0ccd888`. The printable key
never entered a command line, repository file, serial log or public report.

The physical-only kernel SHA-256 was
`a42ab05869863bca3ba34eae0a0c5079ec59cb53dc36299acdab622097c10608`;
its embedded config SHA-256 was
`39551a324c2bf677068230d0ff497045d3bb2e173f492bb8a3de83830c3e1ae1`.
The reviewed normal physical Btrfs initrd SHA-256 was
`54ea5610b549897b1d0c8139895ee2f1cf7976548e67347d492b68de3bc87bf1`.
The tool source was the separately pinned VM service-v2 initrd
`9d59a72448a49ce3534a5419054f625ed8268df96f25a941929cabac4a205d07`.
The derivation copied only `veritysetup`, `sha256sum`, `blockdev` and `grep`;
all shared libraries in the tool source were already byte-identical in the
physical base. No VM hook, module, key or policy file was copied. The result
had 998 members, compared with 989 in the base. The roughly 30 MiB expanded
archive and all old member payloads were checked before signing.
After the builder gained explicit base-policy and manifest-grammar checks,
the same pinned inputs regenerated an archive byte-for-byte identical to the
signed positive `.initrd` payload.

The manifest SHA-256 was
`ede70a5cd56a8c417f91089443269ed47933f415ed832157dc41d0a7498542ef`.
It selected slot B, the above LUKS UUID, Btrfs store UUID
`8a1f76df-b194-4dc9-a884-f2bec8789d1c`, read-only
`@verity-service-v2`, ext4 image UUID
`497928fe-b2c8-4dbf-92de-a698ecdc6e66`, 34,359,738,368 data bytes,
270,553,088 hash-tree bytes and dm-verity root hash
`4621f49468f62ac5c38dcdb7fcafaabd4e0f8842df4b8743cd6a5dc6bb58a441`.
An independent host reflink view of the B image reported ext4 with that UUID,
the exact declared sizes, and tree SHA-256
`1779e3808ad6cbf0a87dff204a29c2512e0c4dd885413ac284493c433a96de2c`.
This view did not itself prove the live NVMe clone's slot contents; the boot
probe below checked the live slot and mapping.

Three separate disposable RSA-4096 PK/KEK/db keys were made in owner-only
tmpfs with distinct subjects. The OVMF varstore was enrolled with only those
certificates, `--no-microsoft --microsoft-kek none --sb`. Its independent
public certificate gate passed before and after both boots. DER SHA-256 pins:

| Certificate | SHA-256 |
| --- | --- |
| PK | `a4033c2dcb35c267d5f5e9b3b3a29c6d84c97e3e79b4fa8d5c6aef90af86bf37` |
| KEK | `61c12a3e141ed453fb05a3edc53de9d601fc916958cabb8eb718cf230048abe7` |
| db | `a627d9de74888ad708aeb814e809a5b9539bde82f4dfa7a9151fb03b496113a4` |

The OVMF Secure Boot code SHA-256 was
`cc150d941d4f1d39e596dedc545384a66ccfb3c9ba5cf9bc3a54d8d427d4d88f`.
The physical-profile signer enforced `--verified-root-backing files` kernel
requirements, exact fail-closed `rootfstype=ext4 rootflags=noload` command
line, independent kernel/initrd/db/manifest pins, and exact initrd hook
bytes. It produced UKI SHA-256
`b84cb171ad54e34a3ab90c36399d27d9ac548ed60f19e1248f995117c2885025`.
A separate reflinked copy passed the postcopy PE signature, payload-section,
kernel-config, command-line and manifest checks.

## Positive and negative boots

The positive clone's ESP fallback was replaced only after its copied UKI
hash matched the signer output. QEMU used 2 guest vCPUs, 4 GiB RAM, host
affinity CPUs 10–11 and nice 10. QMP reported precisely the cloned root and
ESP paths, with no Virtio disk or network. After a private serial unlock,
the physical pre-mount hook emitted `Physical verified root slot B: ...;
mapping ready`. The pre-pivot hook then emitted
`PHYSICAL_VERITY_PROBE_PASS`: it had checked `/sysroot` on read-only ext4 from
the physical dm-verity mapper, a healthy mapping, the verified root's
`SELINUX=enforcing` and `SELINUXTYPE=strict` settings, and live SELinux
`enforce=1`. The hook then intentionally stopped before normal init. The
observer printed only these recognized marker labels, never raw serial
bytes. This is a pre-pivot result, not a postboot audit or service result.

The negative manifest changed only the first nibble of the trusted root
hash. It was independently pinned as
`e60ff4434647d4bd1dedf65a1d279c8446c6016811b0792f2f63b7c4a7e760ed`;
the resulting initrd SHA-256 was
`41767c56a2c48ce7f3cb392e419774d4cd208f6c4f6434d81000cbb703555707`.
The same physical signer and db key produced a distinct wrong-hash UKI
`e07e9add5cffbd1e30f6905b2f6cb4754206eddd1a383a40cbac7971f3e1eeb0`.
Only stopped positive **clones** were reflinked for this branch. The first
negative launch changed the emulated NVMe serial while copying a varstore
with a stale Boot entry, so firmware tried PXE; it provided no root-hash
evidence. After replacing that branch's varstore with the original enrolled
template and restoring the working NVMe serial, the guest reached the LUKS
prompt. The same printable key unlocked the separate clone, then the physical
opener reported rejection. Neither the mapping-ready nor the probe-pass
marker appeared. The one-nibble trusted root-hash change is the intended
cause; raw veritysetup diagnostic bytes were not retained, so the record
does not assert a specific kernel error string.

QMP showed each trial's exact clone paths and CPU affinity before its own
process was stopped. No QEMU process held either trial image afterward.
Both postboot varstores passed the exact public own-key certificate gate;
read-only `fsck.fat -n` passed on separately extracted ESP partition copies.
Their full ESP SHA-256 values after boot were
`0b1b48399c9713787088a5837e81186cb24e20fe391e635d531ae6553ba596ec`
and
`13c651c0dde201d00bba3da80b7103185cd6e7e57979065a8efa5cf9ed790597`.
After both trial QEMU processes stopped, all three disposable private signing
keys and the temporary printable console passphrase were unlinked from tmpfs.
Public certificates, signed UKIs and ignored trial artifacts remain.
The later [service follow-up](physical-verity-service-own-key-nvme-20261027.md)
also removed that disposable LUKS keyslot from both stopped probe clones and
confirmed the original binary key still works.

## Remaining boundary

The host candidate checker is a separate offline gate; this trial signer
does not automatically consume its result or prove release content and
SELinux labels. The initrd pre-pivot probe blocks normal init, so writable
state, network, services, a physical GPU, real hardware, enrolled production
keys, a production A/B transaction and rollback remain unproven. The reused
VM B image is a test fixture, not a physical release. Firmware keys were
checked from the stopped varstores, while this probe did not inspect live
EFI certificate variables or Secure Boot state inside the guest.
