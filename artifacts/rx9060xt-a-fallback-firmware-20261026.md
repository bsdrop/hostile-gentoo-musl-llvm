# Plain RX 9060 XT firmware in the encrypted A fallback · 2026-10-26 UTC

## Why A needed a separate install

The [B-root install](rx9060xt-gentoo-install-20261026.md) supplied 14
`.bin.zst` files to PAMD5D. The default A root still booted PAMD5B with
`CONFIG_FW_LOADER_COMPRESS=n` and had no AMD GPU firmware. Sharing B's files
would leave A unable to load them. This run installed the same upstream raw
payloads as **plain `.bin` files** into A's encrypted `@` root. The physical
RX 9060 XT was not present in the VM, so this is a format-compatible fallback
candidate, not a proven display recovery path.

The work stayed inside the disposable Btrfs/LUKS VM. All three QEMU
processes remained running, at nice 10, with two vCPUs and host affinity
CPUs 4–5. No host disk, host firmware variables or UKI was modified.

## Snapshot, reflink and package selection

Before merging, a read-only Btrfs snapshot of the mounted A root was made at
`@snapshots/pre-rx9060xt-firmware-a` (subvolume ID 261, UUID
`0d26c05c-48e6-a843-ad24-6973ef52b4a4`, `ro=true`). This preserves the
pre-install A root for manual recovery. It does not include the shared ESP or
`@swap`, and its online creation did not coordinate application databases.

The already Manifest-verified 672,694,092-byte
`linux-firmware-20261019.tar.xz` in B's `@trial` Portage cache was copied to
A's cache with `cp --reflink=always` through a temporary top-level Btrfs
mount. Both roots are subvolumes of the same encrypted filesystem, so this
shared the unchanged file extents. The SHA-256 remained
`a10d1ab5baf2c74ba92e8c7cf313e691696c26bddfa6df00db795e48d70cd4ca`;
Portage reported 0 KiB to download and passed the distfile Manifest BLAKE2B,
SHA512 and size checks. A reflink is not an independent backup.

The first merge failed at unpack because the SSH shell's `umask 077` made the
new cached tarball mode 0600, unreadable by Portage's build user. The file
was restored to mode 0644 without changing its root ownership, SELinux
label or SHA-256, and the next merge completed. This is a concrete reminder
to check destination permissions after a reflink copy into Portage's cache.

Only A received the
[plain USE line](../config/hardware/rx9060xt-linux-firmware.package.use)
(SHA-256 `e23decb526035516ae482fc9a3bde47d6830df1d07c36ab9b5ba266c11314a88`)
and the [14-name savedconfig](../config/hardware/rx9060xt-amdgpu-firmware.paths)
(SHA-256 `097d1a79e5f57dc14e99fc1d825312433e05b20a22804f7f703f6ab12f51d2a6`).
The installed configuration files were root-owned, mode 0644 and matched
`portage_conf_t`. The command-scoped
`ACCEPT_LICENSE="@FREE linux-fw-redistributable"` selected only
`sys-kernel/linux-firmware-20261019` with `savedconfig redistributable`,
`-compress-xz -compress-zstd -initramfs -deduplicate`. No persistent global
license allowance was added. `KERNEL_DIR` and `KBUILD_OUTPUT` both named
`/usr/src/linux-7.3.0-gentoo-u20261026PAMD5B-strict`, so Portage checked
the actual A source/object tree rather than the generic `/usr/src/linux`.

## Installed bytes and boot checks

The package installed exactly 14 regular `.bin` files under
`/usr/lib/firmware/amdgpu`, with no symlinks or compressed variants. Its
generated version-specific savedconfig listed the same 14 names. The
[raw-byte manifest](rx9060xt-firmware-raw-20261026.sha256) passed
`sha256sum --check` for every file. The exact release/config and actual
signed PAMD5B `amdgpu.ko` passed
[`verify-firmware-set.py`](../scripts/verify-firmware-set.py) with the
14-name manifest, SHA-256 manifest and root-owned path requirement. All
files were root-owned, mode 0644, `lib_t` and matched their SELinux labels.
The package's dracut drop-in said `early_microcode=no`; no `._cfg*` file was
pending. All 13 installed A modules passed PKCS#7 signature verification.

The pre-reboot A secure A/B verifier and hardware-candidate verifier both
reported zero failures; kernel taint and audit loss/backlog were 0. An
ordinary reboot returned to A, PAMD5B and `@`; the package, 14 hashes,
firmware gate and complete secure A/B verifier passed again. A guarded
one-shot BootNext then booted B, PAMD5D and `@trial`. B retained exactly its
14 `.bin.zst` files, their [compressed-byte hashes](rx9060xt-gentoo-firmware-20261026.sha256),
package record and a zero-failure secure A/B verifier. A second ordinary
reboot returned to A; its plain firmware gate and full secure A/B verifier
again passed. Audit loss and backlog stayed at 0 on these boot checks.

BootOrder stayed `0007,0008,...` with A first. The A, B and fallback UKIs
retained SHA-256 values
`f6a7a709753e0b904920b04864b5eb4d7cb01aed5b65ab60eeff99e13f335646`,
`43b83fd947ae326914841d251fdedfb87f1d7e02efcccc70a573e8edb081fc3e`
and the A value, respectively. The final running root was A.

## Exact directory follow-up

The firmware gate now has an optional `--exact-vendor-directories` mode. With
the pinned hash manifest it rejects extra files, links and subdirectories in
`amdgpu/`, as well as checking the 14 required files. Host-side tests showed
the ordinary gate accepting an unrelated extra file and the new mode
rejecting it; the new mode also rejected an extra symlink, subdirectory and
a symlink substituted for a pinned file. Running A passed the strengthened
gate against its 14 plain files. A guarded one-shot B boot passed it against
the 14 compressed files, with audit loss/backlog 0. A normal reboot returned
to A, where the full secure guest verifier reported zero failures. BootOrder
remained A first. This mode is appropriate only when the whole vendor
directory is meant to contain exactly the reviewed set.

## Remaining physical boundary

Neither slot has initialized the real RX 9060 XT. Physical recovery still
needs testing of the GPU and display connectors, keyboard at the LUKS
prompt, NIC, suspend/resume if used, and a successful manual restore from
the fallback path. An online root snapshot cannot guarantee application
consistency, and firmware byte hashes cannot make proprietary payloads
inspectable.
