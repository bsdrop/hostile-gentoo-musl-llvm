# RX 9060 XT firmware readiness gate, 2026-10-26 UTC

The inventoried physical host has AMD PCI `1002:7590` (RX 9060 XT). The
[kernel AMD hardware table](https://docs.kernel.org/next/gpu/amdgpu/amd-hardware-list-info.html)
maps that product to GC 12.0.0, SDMA 7.0.0, VCN 5.0.0, PSP 14.0.2 and
DCN 4.0.1. The PAMD4 `amdgpu.ko` metadata declares the 14 names in the
[reviewed manifest](../config/hardware/rx9060xt-amdgpu-firmware.paths).
That module's exported SHA-256 is
`aed6d9a405c13512aabab6c0d5208fc4e7cc05e7b805ada4eb21d4bf4b42ab30`.
The matching [PAMD4 resolved config](kernel-configs/physical-amd-pamd4.config)
has `CONFIG_FW_LOADER=y` but `CONFIG_FW_LOADER_COMPRESS=n`.

The current host's 14 matching firmware files are present only as `.bin.zst`.
[`verify-firmware-set.py`](../scripts/verify-firmware-set.py) compared their
names with the actual PAMD4 module and rejected **all 14** because this
kernel cannot decode zstd-compressed firmware. The encrypted Gentoo clone
has no persistent `/lib/firmware` directory, so its own gate fails even
earlier. The successful PAMD4 VM boot therefore does **not** prove that
the physical AMD GPU will initialize.

For a positive format test, the 14 host files were decompressed sequentially
into a private, ignored host runtime directory (about 4 MiB), then copied
to the Gentoo clone's tmpfs. The same gate verified all 14 declared names
and plain-file loader compatibility there. Removing one file from the
private host set produced an explicit missing-file failure. An incorrect
kernel release failed the module/config binding check. The guest tmpfs copy
was removed; no firmware blob was added to Git or to the guest's persistent
root. The physical host firmware and libvirt state were not changed.

For a real Gentoo host, install a reviewed
[`sys-kernel/linux-firmware`](https://packages.gentoo.org/packages/sys-kernel/linux-firmware)
version with the files in the manifest. Gentoo's `savedconfig` ebuild path
can select a limited firmware list; the local `20261019` ebuild passes that
list to `copy-firmware.sh`. The
[hardware package USE profile](../config/hardware/rx9060xt-linux-firmware.package.use)
selects `savedconfig`, `redistributable`, plain firmware files and
`-initramfs`; the 14-path manifest is the corresponding savedconfig input.
Those two files were staged in the encrypted VM under `/etc/portage` with
root ownership and `portage_conf_t` labels. A resolver-only `emerge --pretend`
using a temporary `ACCEPT_LICENSE="@FREE linux-fw-redistributable"` proposed
**one** package, `linux-firmware-20261019`, with precisely the intended USE
flags and a 656,928 KiB download. No fetch, merge or persistent license
acceptance was performed. The package's exact installed file set still needs
verification after an authorized build.

With the current PAMD4 config, keep those GPU files **uncompressed**.
Enabling `compress-zstd` instead requires a new resolved
kernel config with firmware zstd decompression, a distinct build and signed
UKI, and a real boot test. The local VM uses `ACCEPT_LICENSE=@FREE`; Portage
masked `linux-firmware-20261019` on the `linux-fw-redistributable` license,
so this experiment did not install that package or accept the license on
the user's behalf. The package's default `initramfs` flag builds a separate
AMD microcode image for `/boot`, while this project's ESP allows only its
reviewed UKIs and fallback. The profile disables that package flag to avoid
an unreviewed ESP change; early AMD microcode for a physical UKI still needs
a separate, versioned integration and boot test.

Even a passing file gate proves only that the chosen blobs are present,
declared by the module and in a format supported by the candidate kernel.
It does not prove their version is suitable, that the proprietary firmware
is trustworthy, or that the GPU works on physical hardware. The device
still needs a real boot, driver logs, displays and accelerated userspace
checks. The [upstream linux-firmware repository](https://gitlab.com/kernel-firmware/linux-firmware)
documents why these device images are distributed separately from the
GPL-licensed kernel.

## Exact-byte host observation

The host's `linux-firmware-amdgpu 1:20261019-1` package reported 708 files
and zero altered files in `pacman -Qkk`. The
[14-file SHA-256 record](rx9060xt-host-firmware-20261026.sha256) pins the
**installed compressed bytes** of the host's current `.zst` files; it
contains no firmware blobs. `verify-firmware-set.py` now accepts
`--sha256-manifest` and requires exactly one digest and installed suffix for
each path in the firmware list. `--require-root-owned` also rejects symlinks
and any group/world-writable or non-root-owned component of the resolved
firmware path. Compressed payloads must pass a bounded `zstd -t` or `xz -t`
decode test as well. These checks detect a substituted local blob or changed
compression choice, but the manifest itself must be reviewed and protected.

Running the strengthened gate against the actual PAMD4 module, resolved
config, host firmware tree and this hash record still rejected **all 14**
`.zst` files because PAMD4 cannot decode them. No hash, payload-integrity or
ownership failure was reported. A synthetic compatible XZ loader fixture
passed with matching bytes; changing a byte, changing the pinned suffix,
omitting/duplicating a hash, or pinning an invalid compressed payload failed.
This is a point-in-time host observation, **not** a Gentoo
package manifest or evidence of a physical GPU boot. After installing a
reviewed Gentoo firmware package, generate and review a fresh exact-byte
manifest from that installed file set; do not assume Arch and Gentoo package
payloads are identical.

A [later PAMD5D run](pamd5d-zstd-firmware-20261026.md) built a distinct,
own-key signed kernel with zstd firmware decoding. Its actual AMDGPU module
passed the 14-file host hash, payload and ownership gate, and the new B UKI
booted before returning to A. A [subsequent Gentoo package install](rx9060xt-gentoo-install-20261026.md)
put 14 independently hashed firmware files in B and verified them after a
reboot. The physical GPU remains untested.
