# Physical-host kernel candidate, 2026-10-26 UTC

This is a **read-only inventory and resolved Kconfig trial**. No physical
Gentoo kernel was built, installed, signed, booted or benchmarked. The current
host OS and its disks were not modified. QEMU used two vCPUs pinned to host
CPUs 4–5 at nice level 10 for the source-tree experiment; the unrelated
libvirt VM remained running.

## Hardware observed

`scripts/host-preflight.sh` reported UEFI, SecureBoot off, SetupMode on,
AMD Ryzen 5 5600 (all 12 logical CPUs with an x86-64-v3 feature hint),
MAXIO MAP1602 NVMe PCI `1e4b:1602`, AMD A520/Matisse xHCI,
Realtek Ethernet PCI `10ec:8168`, and AMD Navi 44 GPU PCI `1002:7590`.
The currently running host kernel reported `r8169` for the NIC, `amdgpu`
for the GPU, and `nvme` for the storage controller. This is an observed
driver mapping, not proof that the project's Gentoo kernel plus firmware
supports each device. The host root is currently Btrfs on cryptroot; this
project's candidate assumes a **separate ext4-on-LUKS target** and does not
describe or alter that host installation.

## Isolated Gentoo 7.3 Kconfig resolution

Inside the disposable plain VM clone, the `gentoo-sources-7.3.0` tree was
already built for S, so an `O=` build refused the dirty source tree as Linux
intends. Instead, the existing kernel `scripts/kconfig/conf` resolved a fresh
x86_64 defconfig and the merged fragment requests in a private `/run`
directory. Compiler probes used Clang 23, LLD, integrated assembler,
`llvm-nm`, and `llvm-ar`. A missing `NM`/`AR` in the first direct Kconfig
attempt made `HAS_LTO_CLANG=n`; after supplying both LLVM tools and selecting
ThinLTO, the final resolved config had `CONFIG_LTO_CLANG_THIN=y`.
Direct `conf` also warned that `PAHOLE_VERSION` was unset; the normal
`make LLVM=1 olddefconfig` path supplies that build environment. This trial
is a Kconfig resolution check, not a substitute for the normal build.

Fragments: `kernel-base`, `kernel-hardened`, `kernel-crypt`,
`kernel-enforcing`, `storage-uefi`, `graphics-amd`, and
`network-realtek-r8169`. The final resolved config SHA-256 was
`b03157886124432e40b41790c75973454cd40e457de98af218c98b49a8f9ce0f`.
It resolved NVMe and xHCI to `y`, AMDGPU and R8169 to `m`, module signature
enforcement to `y`, and ThinLTO to `y`. The new
`verify-physical-kernel-config.py --storage nvme --input usb --gpu amd
--network-driver CONFIG_R8169` gate passed. The source tree's `.config`
SHA-256 remained `4dc57b2b238a1f92740821bf339ec98a52a4ddfcce5885e950970cb8cc23943a`,
matching its installed S config.

The same gate rejected the tested VM-only S config for this physical choice:
NVMe, USB/xHCI, simple DRM, AMDGPU and R8169 were absent or disabled, and
its `CONFIG_MODULES=n` cannot load the selected GPU module. This makes the
VM/physical boundary executable rather than relying on fragment comments.
The gate cannot check actual PCI alias binding, firmware contents, module
signatures, KCFI compatibility of an external driver, Secure Boot enrollment
or a bootable LUKS prompt. Those remain physical-host acceptance tests.
