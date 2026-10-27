# Physical-only kernel UKI on own-key OVMF and NVMe · 2026-10-27 UTC

## Scope and signed input

This is a **VM own-key Secure Boot** trial of the physical-only
`7.3.0-gentoo-u20261027PAMD4HVZ-strict` kernel. It extends the earlier
[direct NVMe boot](physical-nvme-direct-boot-20261027.md), which bypassed
UEFI. The UKI used the same exact bzImage SHA-256
`a42ab05869863bca3ba34eae0a0c5079ec59cb53dc36299acdab622097c10608`
and the ext4/LUKS physical-profile initrd SHA-256
`53bd2c0c599e886095bb8ea402c179fea25d1a47e7673e9ffa54d2a80d2e6393`.
The signed command line used the reviewed ext4 template with LUKS UUID
`506514ef-8692-449b-9ee6-6d6114f2160e` and root UUID
`7562d444-b585-4afb-9228-09dfa5e1965f`.

The UKI was built by `build-uki.sh` with explicit kernel and initrd pins and
the existing **VM test db key**. The physical export signer intentionally
rejects that VM identity; the separate
[physical-profile signing trial](physical-uki-signing-trial-20261027.md)
exercises that signer with disposable distinct keys. This run tests firmware
execution and the kernel/root runtime, not production physical-key enrollment.
The read-only `verify-signed-uki.py` gate accepted the host output with its
exact UKI, VM db PEM/DER, bzImage and initrd pins, both UUIDs and all expected
payload sections before installation.

| Input or result | SHA-256 / value |
| --- | --- |
| Signed UKI installed as ESP `EFI/BOOT/BOOTX64.EFI` | `fc90cd0c76a152971caf5c09103d946b08091e5bc5418769fcfb3c540bfbc173` |
| Private signing log | `32d13a9b9d590ab2a05627115fa0cde5b7ae6db2095b77c93557300f9081038e` |
| VM db public certificate DER | `34c2ece77113299ee7559664b2c46f30caaa333c75f091c6b6ec6183c95917b5` |
| OVMF Secure Boot code | `cc150d941d4f1d39e596dedc545384a66ccfb3c9ba5cf9bc3a54d8d427d4d88f` |
| Fresh, own-key OVMF varstore before boot | `bfb2a00411f06ca38d99a6a40a3b9602c4bcd788415d740f93fc85d4439357d1` |

## Isolated ESP preparation and NVMe launch

A stopped encrypted ext4-root qcow2 and OVMF varstore were reflinked into a
private runtime. It first booted through its old Virtio UKI under strict
SELinux Enforcing so the host could use a pinned SSH key to install the new
UKI. The guest backed up the old fallback EFI file, copied the new file into
the ESP through a temporary name, verified its exact SHA-256, renamed it to
`EFI/BOOT/BOOTX64.EFI`, and shut down cleanly. A disposable OpenRC `local`
probe was installed with the normal `etc_t` label; it runs only for the new
release, prints a small whitelist of boot state to serial after a delay, and
does not contain or log any key.

A **fresh** OVMF variable store was then created from an empty template with
one VM-owned PK, KEK and db and no Microsoft certificate or hash allowlist.
The repository's exact-own-key varstore gate passed before and after boot.
QEMU exposed the only root disk as PCI NVMe, plus xHCI USB keyboard and
standard VGA; there was no Virtio disk, network device, host passthrough or
host firmware write. The VM ran with 2 guest vCPUs, 4 GiB RAM, host CPU
affinity 10,11 and nice 10. OVMF discovered and executed the signed fallback
UKI from the NVMe ESP, reaching the LUKS serial prompt.

The first serial key submission was rejected; the same helper's next
submission was accepted. The passphrase and raw serial stream were never
printed or stored. The guest subsequently reached normal OpenRC services.
A first probe showed strict SELinux Enforcing and the ext4 root; a separate
reflink replay with another fresh own-key varstore captured the full set of
security flags. Its private, sanitized JSON report has SHA-256
`28a853efbab4b2bba6718d59a01759c40589e4e1c425cacbe3ed830dcc223a6c`:

| Guest observation after pivot | Result |
| --- | --- |
| Running kernel release | `7.3.0-gentoo-u20261027PAMD4HVZ-strict` |
| `SecureBoot`, `SetupMode` efivars | `1`, `0` |
| SELinux mode, loaded policy | `Enforcing`, `strict` |
| Root mount | `/dev/mapper/cryptroot`, `ext4` |
| LUKS device UUID | `506514ef-8692-449b-9ee6-6d6114f2160e` |
| Audit enabled, lost, backlog | `1`, `0`, `0` |

The probe's direct `blkid` of `/dev/mapper/cryptroot` produced no root UUID
value in its OpenRC context. The signed command line and earlier source-guest
inventory agreed on the root UUID, but this replay did **not** independently
read it after pivot. The probe also did not load AMDGPU, R8169, firmware or
other real host peripherals. The VM uses its test key, so this is no evidence
of motherboard enrollment, physical GPU operation or physical recovery.

The minimal NVMe QEMU did not shut down in response to an ACPI powerdown
request. Both disposable runs were exited through QMP after observation; the
source, first trial and replay qcow2 **container** checks passed afterward.
`qemu-img check` does not establish the ext4 filesystem's state after an
abrupt exit. The pre-existing libvirt VM was not stopped or modified.
