# Gentoo RX 9060 XT firmware in the encrypted B root · 2026-10-26 UTC

## Boundary and inputs

This follows the [PAMD5D signed UKI trial](pamd5d-zstd-firmware-20261026.md).
The disposable Btrfs VM booted PAMD5D from encrypted `@trial`; A's PAMD5B
root `@` stayed first in BootOrder. The three QEMU processes remained running
with two vCPUs, host CPU affinity 4–5 and nice 10. No physical disk,
motherboard UEFI variable or actual RX 9060 XT was changed or exercised.

The local Gentoo `sys-kernel/linux-firmware-20261019` ebuild and the
[Gentoo package listing](https://packages.gentoo.org/packages/sys-kernel/linux-firmware)
both expose `savedconfig` and `compress-zstd`. Only B received the
[zstd USE line](../config/hardware/rx9060xt-linux-firmware-zstd.package.use)
and [14-name savedconfig](../config/hardware/rx9060xt-amdgpu-firmware.paths).
Their SHA-256 hashes were, respectively,
`30ad0f72f51220388b15bedbf2ab0ac0e5ee4ce6f67d9552a0f0a98e42d89411`
and `097d1a79e5f57dc14e99fc1d825312433e05b20a22804f7f703f6ab12f51d2a6`.
Both were root-owned, mode 0644, correctly labeled `portage_conf_t` and
matched the repository originals. The resolver selected exactly one package
with `savedconfig compress-zstd -compress-xz -initramfs -deduplicate`.

Portage downloaded the 672,694,092-byte upstream distfile and passed its
Manifest BLAKE2B, SHA512 and size checks. Its additional SHA-256 is
`a10d1ab5baf2c74ba92e8c7cf313e691696c26bddfa6df00db795e48d70cd4ca`.
The command-scoped `ACCEPT_LICENSE="@FREE linux-fw-redistributable"` allowed
this exact VM experiment; `/etc/portage` was not changed to accept the
license globally.

## Portage kernel check and selected files

The first merge exposed a real workflow trap: Gentoo's `linux-info.eclass`
looked at `/usr/src/linux`, which still pointed to an older PAMD4 object tree,
and warned that zstd firmware loading was disabled. Passing only `KERNEL_DIR`
selected PAMD5D **source** but still selected PAMD4 **objects**, because the
eclass searches the base `7.3.0-gentoo` module build link. The final remerge
explicitly set both `KERNEL_DIR` and `KBUILD_OUTPUT` to the versioned PAMD5D
tree. Its log reported the exact PAMD5D source, object directory and release,
and its `CONFIG_FW_LOADER_COMPRESS_ZSTD` check returned `[ok]`. The cached
distfile meant no second download. Both intermediate merges completed, but
only the final merge supplied a clean package-side kernel check.

The ebuild generated a version-specific savedconfig containing the 14 output
`.bin.zst` paths. Normalizing those suffixes reproduced the original 14
source names exactly. The final installed firmware directory contained
**exactly 14 regular files**, no symlinks, about 1.4 MiB total. Each was
root-owned, mode 0644 and verified against its `lib_t` SELinux context.
The package USE record contained `compress-zstd redistributable savedconfig`,
with XZ, `initramfs` and deduplication disabled. Its dracut drop-in said
`early_microcode=no`; the ESP file list and both signed UKI hashes were
unchanged. The package created no pending `._cfg*` savedconfig file.

The [Gentoo installed-byte hashes](rx9060xt-gentoo-firmware-20261026.sha256)
pin all 14 compressed files; the manifest SHA-256 is
`7aa55ddc45404292d0a3d99a0541c78afab44ffe1f712145e2e7132d2e6055d2`.
The [raw firmware hashes](rx9060xt-firmware-raw-20261026.sha256) are the
SHA-256 values after zstd decompression. All 14 raw values matched the host's
Arch `linux-firmware-amdgpu 1:20261019-1` files, even though the compressed
file hashes differ. No firmware blob was added to Git.

[`verify-firmware-set.py`](../scripts/verify-firmware-set.py) checked the
installed files against the actual signed PAMD5D `amdgpu.ko`, its exact
kernel release/config, the original 14-name manifest, Gentoo compressed
hashes, zstd stream integrity and root-owned non-writable paths. All 14
passed. The B secure-guest and hardware-candidate verifiers reported zero
failures, all 13 installed modules passed PKCS#7 verification, kernel taint
was 0 and audit loss/backlog were both 0.

## Reboot and rollback check

An ordinary reboot returned to A, PAMD5B and `@`. A had neither the B-only
Gentoo firmware directory nor the PAMD5D module tree. One-shot BootNext then
booted B again. PAMD5D, the package record and all 14 hashed firmware files
persisted; the firmware, secure-guest, hardware-candidate and 13-module
signature checks passed again with audit loss/backlog 0. The next ordinary
reboot returned to A. The final A secure-guest check reported zero failures,
BootOrder still began with A and the A/B UKI SHA-256 hashes stayed pinned at
`f6a7a709753e0b904920b04864b5eb4d7cb01aed5b65ab60eeff99e13f335646`
and `43b83fd947ae326914841d251fdedfb87f1d7e02efcccc70a573e8edb081fc3e`.

## What remains

The VM has no physical AMD GPU. File identity and a successful PAMD5D boot
cannot show that the RX 9060 XT initializes, drives the display or supports
accelerated userspace. At the end of this B-only run, the A test root lacked
AMD firmware. A [later A fallback run](rx9060xt-a-fallback-firmware-20261026.md)
installed the same 14 raw payloads as plain files for PAMD5B and verified an
A→B→A sequence. Neither run validates a physical GPU fallback. A physical install
must provide each slot with firmware compatible with its own kernel, then
test the real LUKS prompt, GPU, NIC, input and recovery path before relying
on rollback. The package's proprietary device code remains opaque even with
exact source-package and byte hashes.
