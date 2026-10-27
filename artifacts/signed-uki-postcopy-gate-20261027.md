# Signed UKI postcopy gate trial · 2026-10-27 UTC

The new read-only [normal UKI verifier](../scripts/verify-signed-uki.py)
snapshots a signed PE image, public db certificate and six reviewed export
inputs from open file descriptors. It requires independent SHA-256 pins for
the UKI and certificate before `sbverify` checks the PE signature. It extracts
`.linux`, `.initrd`, `.cmdline`, `.osrel` and `.uname` from a disposable copy,
compares each with the reviewed input, and checks that the extracted bzImage's
embedded config and release match the reviewed config and release. The
normal boot command line must name one encrypted root and cannot contain a
recovery break, writable root, alternate init or SELinux override.

The preserved `qemu-run/modular-luks-trial-20261026/PAMD4.efi` and its matching
export passed with the separately retained public db certificate and the trial's
root LUKS/EXT4 UUIDs (`506514ef-8692-449b-9ee6-6d6114f2160e` and
`7562d444-b585-4afb-9228-09dfa5e1965f`). The result
reported UKI SHA-256
`94117f2e4065628c1c84d1a9cbf74fd111860a070f3d5a0b1f522ed3661561d5`,
certificate SHA-256
`41ebc2a6b853f447ed53db2e8e47187ba6d013524443a92ca0812f306fe1b24e`,
embedded config SHA-256
`d63de391812e9986c149d7d5477773bb93011b4b95fd50bb78997d5dc27de8cb`,
and release `7.3.0-gentoo-u20261026PAMD4-strict`.

Two negative invocations failed with exit 1: replacing the reviewed config
with the separate module-free O kernel's config produced `embedded kernel
config differs from exported config` after the PE signature check, and an
incorrect UKI hash was refused before tool invocation. Focused tests exercise
the exact ext4 and Btrfs command-line templates, duplicate or split boot
identities, SELinux/recovery bypasses, and hidden NUL or extra lines.

This verifies one saved VM UKI and expected inputs, not a physical firmware
boot. For a physical candidate, retain both pins outside its ESP and candidate
disk, run the physical kernel-config and PCI-alias gates, and re-run this
verifier on the **ESP copy** before trial boot. The gate cannot prove device
firmware support, UEFI key enrollment, LUKS prompt input, or anti-rollback
state. No VM, ESP or block device was modified for this trial.
The [later enrolled-db DER bridge](db-enrollment-bridge-20261027.md)
additionally identifies the one PEM certificate by its DER digest, so a
physical postcopy run can use the same pin as the firmware db gate.
