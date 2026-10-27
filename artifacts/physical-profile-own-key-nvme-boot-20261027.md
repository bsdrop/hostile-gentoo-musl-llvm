# Physical-profile signer to own-key OVMF/NVMe boot · 2026-10-27 UTC

## Why this trial exists

The earlier [physical-profile signing run](physical-uki-signing-trial-20261027.md)
used a disposable db key but did not boot its UKI. The later
[OVMF/NVMe boot](physical-only-uki-nvme-secureboot-20261027.md) used the VM
test db key and signed through the lower-level builder. This trial joins
those paths: the **physical-profile export signer** produced the UKI, and a
separate, locally enrolled PK/KEK/db OVMF instance enforced that signing
identity during an NVMe/LUKS/strict-SELinux boot. No physical motherboard,
production key or host ESP was touched.

## Private signing inputs and trust anchors

A private `0700` six-input export with `0600` files held the already built
physical-only `7.3.0-gentoo-u20261027PAMD4HVZ-strict` bzImage, matching
config and ext4/LUKS physical initrd. The signer received the exact
independently recorded kernel SHA-256
`a42ab05869863bca3ba34eae0a0c5079ec59cb53dc36299acdab622097c10608`,
initrd SHA-256
`53bd2c0c599e886095bb8ea402c179fea25d1a47e7673e9ffa54d2a80d2e6393`,
LUKS UUID `506514ef-8692-449b-9ee6-6d6114f2160e` and ext4 root UUID
`7562d444-b585-4afb-9228-09dfa5e1965f`. The explicit hardware profile
selected NVMe, USB input, AMD GPU, R8169/Realtek NIC, AMD host KVM, nft NAT,
the exact Kconfig module allowlist and zstd-only firmware loading.

Three distinct disposable RSA-4096 PK, KEK and db private keys were created
in owner-only `/run/user/1000` tmpfs. The PK/KEK certificates carried CA
key-signing constraints; db carried code-signing usage. The signer was given
the db DER pin and a key directory distinct from the VM test identity.
`virt-fw-vars` enrolled the public certificates into an empty OVMF template
with `--no-microsoft --microsoft-kek none --sb`. The public certificates were
copied to an ignored private runtime; **all three private keys and their
tmpfs directory were unlinked after signing**. This is logical disposal of
test keys, not a claim about production hardware key custody.

| Public or signed object | SHA-256 |
| --- | --- |
| PK DER | `826f913291782779f8696844c1edd447e8c2b38a755581687ab5a76306701001` |
| KEK DER | `ec10133db67b8142ad37a0803cf5218e04c97d9eabe14c5ea135ddf18e66dc1c` |
| db DER | `ec9a726b8db9217f962fa240f4fd57c0f901e0ed00a9f735f60326d330527389` |
| Fresh own-key OVMF varstore | `483f5caf02787c50d3108957e382c6f2fd0831a6470fab3ae5842e864f8f9516` |
| OVMF Secure Boot code | `cc150d941d4f1d39e596dedc545384a66ccfb3c9ba5cf9bc3a54d8d427d4d88f` |
| Physical-profile signed UKI | `d2600536f89caa5e517bfde486bac8b9c5e73d7ca8c0afd2bbe1ca9670f11c03` |
| Private signing log | `8d28b66cd80a58b871151a8526d29aeda796d8dcca4a9a097d4190cc9887a42e` |

The [varstore gate](../scripts/verify-secureboot-vars.sh), pointed at the
three new public certificates, accepted the varstore before and after boot.
The [independent UKI verifier](../scripts/verify-signed-uki.py) accepted a
separate reflink copy with the UKI, db PEM/DER, kernel and initrd pins,
UUIDs, config and all five signed payload sections. `sbverify` with the
**old VM db certificate** rejected this UKI.

## Firmware rejection and positive boot

A stopped encrypted qcow2 was reflinked into private positive and negative
branches. The negative branch retained the **VM-db-signed** fallback UKI
(`fc90cd0c76a152971caf5c09103d946b08091e5bc5418769fcfb3c540bfbc173`)
while OVMF trusted only the new physical-trial db. With the disk exposed as
NVMe, OVMF showed `Access Denied -- rejected probably by Secure Boot`, then
`No bootable option or device was found`. No LUKS prompt appeared. Its
private screenshot PNG SHA-256 is
`25e0725dd8ec2ecdd4c6aa0ed175417fac1c83c4b41edf7d4338b1f25f7ebd8d`.
This is an actual firmware rejection, not just an `sbverify` failure.

The positive branch first booted with the old VM UKI under its own matching
varstore, solely to copy the new physical-profile UKI onto its private ESP.
The guest was SELinux Enforcing and used a pinned SSH host key. It backed up
the previous fallback, staged the new UKI under a temporary ESP name,
verified the exact signed SHA-256, renamed it to
`EFI/BOOT/BOOTX64.EFI`, and shut down cleanly. The existing private OpenRC
boot-state probe remained installed. A second disposable probe included the
repository's [read-only physical firmware gate](../scripts/verify-physical-secureboot.py)
and three public certificates. Its installed gate script SHA-256 was
`2eb0cb2d8a8ddbc14a744921d77f657022b5b6cd75084a01af8754a045421313`.

The positive QEMU ran with **one NVMe root disk, no Virtio disk or network**,
an xHCI USB keyboard and standard VGA. The host admission gate limited it
to 2 guest vCPUs, 4 GiB RAM, host CPUs 10 and 11, and nice 10. A separate
copy of the fresh physical-trial varstore was attached. A launcher-side
serial-socket naming mismatch initially left the unlock helper waiting;
after connecting it to the existing private socket, the helper submitted
the private LUKS test passphrase. No passphrase or raw serial stream was
printed or saved.

The post-pivot guest emitted a small, sanitized report. The private report
JSON SHA-256 is
`20041e3d232a3027b887f55f71507cecddc91522901e9cddba57390619eb15b0`:

| Guest observation | Result |
| --- | --- |
| Running release | `7.3.0-gentoo-u20261027PAMD4HVZ-strict` |
| `SecureBoot`, `SetupMode` | `1`, `0` |
| SELinux mode, loaded policy | `Enforcing`, `strict` |
| Root | `/dev/mapper/cryptroot`, ext4 |
| LUKS2 UUID | `506514ef-8692-449b-9ee6-6d6114f2160e` |
| Audit enabled, lost, backlog | `1`, `0`, `0` |
| `verify-physical-secureboot.py` | `PASS`, exit 0, exact active PK/KEK/db DER hashes shown above |

The strict-policy OpenRC probe's `blkid` of the mapped root returned no
post-pivot filesystem UUID. The signed command line and pretrial guest
inventory both named the expected ext4 UUID, while the live report proves
the mapper/root type; a separate post-pivot UUID read remains unproven.
The disposable guest did not initialize the actual AMD GPU, R8169 NIC,
firmware, physical keyboard, TPM, recovery path or dm-verity root. The
certificate pins in this trial came from its own key-creation setup, not an
independently retained motherboard enrollment record.

ACPI powerdown did not stop the minimal positive VM, so the disposable QEMU
process was exited through QMP after observation. Both qcow2 containers
passed `qemu-img check` afterward; that checks qcow2 structure, not the
ext4 filesystem after an abrupt exit. The positive varstore still passed
the exact-certificate gate. The pre-existing libvirt VM continued running.
