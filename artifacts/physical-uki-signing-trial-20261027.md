# Physical-profile UKI signing and postcopy trial · 2026-10-27 UTC

The actual [HVZ physical-only kernel build](physical-verified-root-zstd-firmware-build-20261027.md)
and [Btrfs/LUKS initrd candidate](physical-initrd-hvz-build-20261027.md)
were joined into a private six-input export. All files and its six-line
`SHA256SUMS` were mode `0600` under a `0700` directory. A normal Btrfs
command line was rendered from the reviewed template with **random test-only**
LUKS and filesystem UUIDs, selecting `@`. This UKI was never copied to an ESP.

A first disposable P-256 db signing key was generated in `/run/user/1000` tmpfs with
a subject distinct from the VM test identity. The physical signer was given
its certificate DER SHA-256 pin and the separately recorded exact initrd
SHA-256. The db pin in this trial was derived from the same temporary
certificate during setup: it exercises the comparison code, but is **not**
an independently held physical firmware-enrollment record. The tmpfs private
key and temporary directory were removed after the signer exited; only its
public certificate remains in the ignored private trial runtime. No firmware
variable, enrolled key, physical disk, or NVRAM entry was changed.

`build-exported-uki.sh --physical-profile --root-fs btrfs --root-subvol @`
with NVMe, USB, AMD GPU, R8169, Realtek vendor, AMD host KVM, nft NAT and
zstd-only firmware gates exited 0. The builder checked the embedded bzImage
config/release, the independent initrd pin and its zstd/newc contents, and
the db certificate. `build-uki.sh` verified the PE signature and compared
each signed payload section to its export; it specifically compared the
signed `.initrd` hash to the independent pin before publishing.

| Private trial output | SHA-256 / result |
| --- | --- |
| Signed UKI, 23,805,968 bytes | `20ca4c21e1859d0f5d648bd115ad8de30b45970e235d8758d5fbc005036a19c9` |
| Kernel `.linux` section | `a42ab05869863bca3ba34eae0a0c5079ec59cb53dc36299acdab622097c10608` |
| Compressed `.initrd` section | `54ea5610b549897b1d0c8139895ee2f1cf7976548e67347d492b68de3bc87bf1` |
| Disposable db public certificate PEM file | `be40abbaafbf3faba8c52255ed8c42d8ec0e656b8bce6772b3f3e5185fa7dc98` |
| Same certificate DER identity | `6e373c6b8f23f36a210a742ceadc2006fc13751400407474863b08040e889c08` |
| Private signing log | `73ac383f3ba5970f5d2098b28f3d138f3cd26d7c4ea17667686263ed9d82ec61` |

The UKI was reflinked to a separate private `postcopy.efi` inode. Its bytes
and SHA-256 matched the signing output. `verify-signed-uki.py` accepted the
copy with both certificate pins, the UKI pin, the independent initrd pin,
both test UUIDs and the exact six export inputs. It rechecked the physical
initrd archive and the bzImage's embedded config. Three negative checks
failed as intended:

- Wrong independent initrd pin: rejected before PE signature inspection.
- One-byte modified copy with the original UKI pin: rejected by the UKI
  SHA-256 comparison.
- The same modified copy with its **new** matching UKI pin: rejected by PE
  signature verification.

## Exact kernel-binary pin follow-up

The physical profile was then strengthened to require the independently
recorded bzImage SHA-256 as well as the initrd SHA-256. The signer checks
the exported kernel before building and both `.linux` and `.initrd` sections
of the signed UKI before publishing. The postcopy gate checks both pins
against stable input snapshots and the extracted signed sections. The
physical release-pair gate now requires and forwards both pins.

A **new** disposable tmpfs db key signed the same six-input export with
`--kernel-sha256 a42ab05869863bca3ba34eae0a0c5079ec59cb53dc36299acdab622097c10608`
and the prior exact initrd pin. The new signed output and a separate reflink
postcopy inode both passed the independent UKI verifier with **both** pins.
The wrong kernel pin was rejected before PE inspection. The private key and
tmpfs directory were again removed after signing.

| Kernel-pinned follow-up output | SHA-256 / result |
| --- | --- |
| New signed UKI and postcopy, 23,805,984 bytes | `d5e98a7eecab5eb21d2bfb5a28731d66f9831ef118c1a2ccc15103a0af6fdadf` |
| New disposable db public certificate PEM file | `3fd331456284ab2ff5a0b20c5f07acbb46ae326cf163804fc93fba5ad18d7e4e` |
| Same certificate DER identity | `9d8246af918c2818fe656e3d77cc890a358f7a25acd8ea8e32020e9ba6a` |
| New private signing log | `a485974f4c8599d059c80609f2a255b6ebe574f9581b8717f97a404ecc170dee` |

This is an end-to-end **signing pipeline** trial. The test key is not enrolled
in real firmware, the random UUIDs name no reviewed target root, the UKI
was not installed, and the physical-only kernel cannot be proven bootable by
the Virtio boot of the build VM. The physical release-pair, ESP, GPU, LUKS
unlock, recovery and strict SELinux runtime gates still require a real target
and independently retained production keys and identities.
