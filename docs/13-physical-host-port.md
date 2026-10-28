# 13 · From the VM fixture to physical x86_64 hardware

The current installer intentionally refuses a non-QEMU disk. The VM is the reproducible test
fixture; a physical installation is a separate target that must earn its own boot, recovery,
graphics, audio, network, Secure Boot, LUKS, and SELinux evidence. **No physical Gentoo install
has been performed by this repository.** Do not remove the QEMU guard from `install.sh` and run
it on a host: its partition layout, virtio assumptions, OVMF variable store, and test keys are
specific to the fixture.

**Use this page for inventory and hardware-specific build choices.**
[Boot trust and recovery](23-physical-boot-trust.md) covers firmware keys,
signed UKIs, encrypted-root checks and rescue. The
[A/B release contract](20-physical-verity-ab-transaction.md) lists the
remaining acceptance gates. All three are plans to adapt to a particular
machine; the VM installer deliberately refuses physical disks.

## Inventory before choosing a build

Run `scripts/host-preflight.sh` on the intended machine. It is read-only and reports the UEFI
mode and SecureBoot/SetupMode variables, CPU model and an x86-64-v3 feature *hint* across every
reported logical CPU, PCI display,
storage, network and USB controllers, disk names and sizes without serial numbers, and the
currently mounted root. It also lists loaded KVM, vhost, TAP/bridge and VFIO
modules as host-role hints; built-in drivers do not appear in that list. It
also lists bridge names and states without MAC addresses for firewall and
libvirt planning. It
never selects or formats a disk. The script was exercised on a UEFI
AMD/AMDGPU/NVMe host on 2026-10-25; that validates the inventory script only, not Gentoo on that
hardware. Its sysfs section records numeric PCI IDs, exact modaliases and the drivers bound by
the **currently running host** for display, storage, network and USB controllers,
even if `lspci` is unavailable. A bound host driver is a useful clue, not proof
that the Gentoo kernel, firmware or initramfs will support that device. Inspect
**all** CPUs, the exact GPU PCI ID and generation, storage controller, input
devices for the LUKS prompt, Wi-Fi/NIC firmware, and the firmware's key-enrollment UI separately.
Use stable `/dev/disk/by-id/` identities during any future installer preflight; a guessed
`/dev/sdX` is unacceptable for a destructive host operation.

The VM uses `-march=x86-64-v3`; that executable set cannot run on every Intel or AMD CPU.
`config/make.conf` reads the empty `/etc/portage/hardware.conf` created by the VM installer;
the operator can set
`GENTOO_MARCH` and `VIDEO_CARDS`. On an unconfirmed machine start with `GENTOO_MARCH="x86-64"`
and the selected graphics flags, then verify the processor before choosing a higher ISA level.
That file can override Portage variables used by root-run builds; keep it and every
parent under `/etc/portage` root-owned and unwritable by ordinary users.
The flag list follows the cumulative [x86-64 psABI microarchitecture levels](https://gitlab.com/x86-psABIs/x86-64-ABI/-/raw/master/x86-64-ABI/low-level-sys-info.tex).
The preflight's `/proc/cpuinfo` hint is not a complete CPUID, XCR0, or firmware compatibility test. Keep a
portable rescue environment even after a host-specific rebuild.

## Kernel and userspace choices

### Base configuration and device gates

The candidate fragments in `config/hardware/` are additions to, or overrides of, the VM's base,
hardened, crypto, and enforcing fragments. `storage-uefi.fragment` enables NVMe, AHCI/SCSI,
USB storage and keyboard input, plus simple DRM for a visible unlock prompt. The GPU fragments
select drivers as modules so firmware can be read after the encrypted root opens. Merge fragments
in order, run `make olddefconfig`, inspect every requested symbol in the resulting `.config`,
then build and test in a *hardware-matched disposable boot path*. A Kconfig request is not proof
that the needed driver, firmware, display connector, or resume path works. The Linux firmware
package and, where relevant, Intel microcode or SOF firmware need explicit review for the
specific machine. Gentoo's [kernel handbook](https://wiki.gentoo.org/wiki/Handbook:AMD64/Installation/Kernel)
documents firmware and boot-critical storage requirements.
The VM-only [`virtio-no-modules.fragment`](../config/hardware/virtio-no-modules.fragment)
sets `CONFIG_MODULES=n`; do not merge it into a physical profile that needs
GPU, Wi-Fi, storage, or external modules.
The separate VM-only
[`virtio-minimal-modules.fragment`](../config/hardware/virtio-minimal-modules.fragment)
removes wireless, NFS/9p, legacy iptables, physical Ethernet, ATA/SCSI, and
USB support because the tested guest uses virtio devices. Do not use that
fragment in a physical build; the actual NIC, storage controller, unlock
keyboard, and peripheral paths must be enabled from the hardware inventory.
The common base also disables PC
Cards/CardBus, AGP, and the old `iopl`/`ioperm` interface. Inspect real legacy
devices before applying that base unchanged to older machines. It also
removes `modify_ldt`/16-bit segments, vsyscall emulation, `/dev/port`, and
pre-1.0 virtio PCI compatibility. A physical host or a virtualized recovery
path using one of these old interfaces needs a separately reviewed profile;
normal 32-bit ELF compatibility is still retained. The Zen and
linux-hardened source candidates have their own
[comparison gate](14-kernel-candidates.md); neither has passed a physical boot.
The UEFI firmware and many GPU, Wi-Fi, audio and CPU microcode payloads remain opaque even when
the kernel driver is open source. Record exact firmware package versions and hashes for each
hardware build, and choose hardware with an acceptable firmware boundary. A source-built userspace
does not make those device programs inspectable.

On 2026-10-25, each graphics fragment plus `storage-uefi.fragment` was merged into a separate
temporary config using the VM's `gentoo-sources-7.3.0` tree and `make olddefconfig`. NVMe, USB
HID and simple DRM resolved to `y`; Intel i915, Intel Xe, AMDGPU, and Nouveau resolved to `m` in
their respective profiles. The source tree's active `.config` hash was unchanged. This proves only that
these symbols resolve in that kernel version.
An [exact-selection follow-up](../artifacts/physical-gpu-selection-20261026.md)
resolved i915, Xe and Nouveau separately from copies of the later PAMD5B
config on Gentoo 7.3. Each selected backend resolved to `m` and the other
three in-tree GPU backends to `n`. Those copies retained AMD CPU/KVM and
Realtek NIC choices; they are GPU-only Kconfig previews, not Intel or NVIDIA
hardware builds.

The [physical kernel config gate](../scripts/verify-physical-kernel-config.py) reads the
**resolved** `.config` and requires the selected encrypted-root controller and LUKS
keyboard path to be built in. It also checks UKI, the selected root filesystem
(`--root-fs ext4` by default, or `--root-fs btrfs`), crypto, strict SELinux,
lockdown, KCFI/ThinLTO, nftables and either a module-free headless kernel or
forced signatures on all loadable modules. GPU drivers selected by the
`--gpu` options must resolve to modules; `nvidia-proprietary` additionally
requires the pinned external-module public certificate and modversions.
Unselected AMDGPU, i915, Xe and Nouveau backends must resolve to `n`.
Repeat `--gpu` for each intended backend on a hybrid host; an extra backend
does not become approved merely because it appears in the module allowlist.
`--host-kvm amd` and `--host-kvm intel` also require the opposite vendor's
KVM backend to be disabled. `--physical-only` rejects the Virtio DRM display
driver as well as the other guest-only Virtio paths.
For a physical **verified-root kernel candidate**, merge
[`kernel-verity.fragment`](../config/kernel-verity.fragment), resolve the
whole configuration, then add `--verified-root-backing files` to this gate
with `--physical-only --root-fs ext4` for the currently tested loop-backed
image layout. This requires built-in
`DM_VERITY`, `DM_BUFIO`, ext4, loop and Btrfs store support; merge
[`root-btrfs.fragment`](../config/hardware/root-btrfs.fragment) for this
layout too. It rejects the unreviewed FEC
and separate kernel root-hash-signature paths. A future dedicated-partition
layout can use `--verified-root-backing partitions`, which does not require
the loop driver. The [resolved Gentoo 7.3 candidate](../artifacts/physical-verified-root-kernel-gate-20261027.md)
passed this static gate. A later
[isolated build](../artifacts/physical-verified-root-kernel-build-20261027.md)
compiled its own bzImage and 13 signed modules, then verified their embedded
config, signatures and PCI aliases. That first isolated build remained an
unbooted candidate. The later HVZ build described below supplied the NVMe
and own-key OVMF VM boots. The physical signing profile rejects the VM-only
verified-root trial modes; neither build has a physical-machine boot result.
A [zstd follow-up](../artifacts/physical-verified-root-zstd-firmware-build-20261027.md)
resolved and built a separate physical-only release after the first build's
AMDGPU module rejected all 14 compressed host firmware files. The new
module and config passed the exact 14-file hash/format gate. This is a
firmware-readiness check on host files, not a physical GPU boot. A later
[direct NVMe VM trial](../artifacts/physical-nvme-direct-boot-20261027.md)
used the HVZ bzImage and a matching physical-profile ext4/LUKS initrd with
no Virtio disk. It reached the ordinary login prompt after unlocking the
NVMe root. That direct Linux boot bypassed UEFI Secure Boot and did not
observe the post-login SELinux state; hardware and signed-UKI boot remain
separate gates.
A [separate own-key OVMF/UKI replay](../artifacts/physical-only-uki-nvme-secureboot-20261027.md)
then booted the same physical-only kernel from an NVMe ESP under VM Secure
Boot. Its post-pivot guest reported `SecureBoot=1`, `SetupMode=0`, strict
SELinux `Enforcing`, an ext4 `/dev/mapper/cryptroot` root and no lost audit
records. It used the VM test key and emulated devices; it is still not a
motherboard or physical GPU result.
The later [physical-profile signer/OVMF chain](../artifacts/physical-profile-own-key-nvme-boot-20261027.md)
used a **separate disposable** PK/KEK/db hierarchy. OVMF rejected the old
VM-db-signed UKI, then booted the physical-profile-signed UKI from NVMe.
The guest's read-only firmware gate matched all three enrolled certificates
and reported Secure Boot active, strict SELinux Enforcing and the LUKS ext4
root. The keys and devices were still a VM trial, not motherboard enrollment.
Name each inventoried NIC driver's actual Kconfig symbol with
`--network-driver`; the gate verifies it is built but cannot prove the PCI ID
matches that driver. After `modules_install` and `depmod`, run the
[PCI alias gate](../scripts/verify-pci-module-aliases.py) against the
**candidate kernel's** `modules.alias` for loadable GPU/NIC drivers and
`modules.builtin.modinfo` for built-in storage/USB controllers. It compares
the device's sysfs modalias with the candidate driver's exported PCI alias;
it never loads a driver. On the inventoried AMD/Realtek host, the loadable
driver check is:

```sh
python3 scripts/verify-pci-module-aliases.py \
  --alias-file /path/to/candidate/lib/modules/RELEASE/modules.alias \
  --device 0000:07:00.0=amdgpu --device 0000:04:00.0=r8169
```

For a built-in NVMe controller, use the reviewed PCI address from
`host-preflight.sh` and the **same candidate release's** metadata:

```sh
python3 scripts/verify-pci-module-aliases.py \
  --builtin-modinfo /path/to/candidate/lib/modules/RELEASE/modules.builtin.modinfo \
  --builtin-device NVME_BDF=nvme
```

Replace `NVME_BDF` with the target's actual PCI address. Check AHCI or xHCI
the same way with their reviewed driver names and addresses. The tool permits
loadable and built-in requests together only when both metadata files come
from the same kernel directory. Use `--modalias` or `--builtin-modalias`
with a saved exact PCI modalias when the build machine cannot see the target
bus. Built-in alias metadata does not enumerate every boot-critical path:
also check the resolved `=y` Kconfig symbols, encrypted-root keyboard,
initramfs and firmware inventory. The gate marks a match to a broad `d*` PCI
alias as
`claim=wildcard-device-id`; such a match does not declare the exact device ID.
A matching alias does not prove that firmware exists, that the loadable module
is signed, or that the card works on a real boot; use the existing signature
and firmware checks, then test the actual hardware. A module-capable
kernel must also supply an exact
`--module-allowlist` of `CONFIG_` symbols resolved to `m`; an unexpected
or missing modular **Kconfig symbol** fails the gate. Some symbols emit
more than one `.ko`, so also verify the installed paths and signatures
against a separate file allowlist after `modules_install`. Out-of-tree NVIDIA
modules need a separate source, signature and runtime review. Repeat `--gpu`
for a hybrid laptop and `--input` for an independent unlock keyboard path.

The [host-kernel alias trial](../artifacts/pci-module-alias-gate-20261027.md)
shows the new gate accepting the inventoried AMD and Realtek devices and
rejecting i915 for the AMD GPU. It also found a generic matching alias in
the exported PAMD5D Gentoo `amdgpu.ko`; physical probing is still untested.
The [built-in alias follow-up](../artifacts/pci-builtin-alias-gate-20261027.md)
accepted a host xHCI controller's modalias against saved Gentoo VM-kernel
metadata and rejected an incorrect NVMe claim. That cross-check is still
short of a physical Gentoo boot.

For the current host inventory, the candidate-only config check is:

```sh
python3 scripts/verify-physical-kernel-config.py \
  --config path/to/resolved/.config --storage nvme --input usb \
  --gpu amd --network-driver CONFIG_R8169 \
  --module-allowlist config/hardware/physical-amd-r8169-modules.allow \
  --host-kvm amd --require-nft-nat \
  --only-net-vendor CONFIG_NET_VENDOR_REALTEK \
  --require-disabled CONFIG_8139TOO \
  --require-disabled CONFIG_INTEL_IOMMU
```

The signed force-off VM kernel does **not** contain a usable hardware
watchdog or panic reboot. For the next watchdog experiment, merge
only the [AMD](../config/hardware/watchdog-amd-sp5100.fragment),
[Intel](../config/hardware/watchdog-intel-itco.fragment) or
[QEMU](../config/hardware/watchdog-qemu-i6300esb.fragment) watchdog fragment
whose actual device was inventoried, then resolve `olddefconfig`. Add
`--watchdog-driver amd-sp5100|intel-itco|qemu-i6300esb` to both the physical
kernel gate and `build-exported-uki.sh`. The current force-off config fails
that gate, as intended. These fragments are candidates for a rebuilt kernel;
the actual watchdog device, arming time, clean shutdown and one-reset A/B
recovery still need live tests. The
[A/B contract](20-physical-verity-ab-transaction.md#failure-and-state-boundary)
explains the early-boot gap.
A [separate QEMU candidate](../artifacts/physical-watchdog-i6300esb-direct-vm-20261028.md)
now resolves and boots with the i6300esb driver, and one virtual-watchdog
expiry recovered its direct-boot LUKS root. That does not substitute for
an own-key A/B or physical-chipset trial.

### Optional Btrfs root and reflinks

The host's existing root is Btrfs, so a host-side `cp --reflink=always source
clone` can share file extents when both paths are on that Btrfs filesystem.
This is useful for a stopped VM image or a source tree stored on the host.
The original Gentoo VM and the ext4 A/B encrypted clone have ext4 roots, where
reflinks fail. A separate encrypted Btrfs guest booted from an own-key signed
UKI, and `cp --reflink=always` worked inside its root: editing the clone left
the source unchanged. Reflink on the Btrfs host is useful for a powered-off
qcow2. It does not make a live qcow2 copy crash-consistent; shut the guest
down or use a reviewed VM snapshot mechanism first. A reflink also shares
physical extents on the same filesystem, so keep an independent backup.
Reflinks cannot cross filesystem boundaries, including two separate Btrfs
filesystems. An inactive `@` snapshot already shares unchanged extents with
its parent. Moving that snapshot to a different physical disk requires a
stream such as `btrfs send`/`receive`, or a file-level backup that preserves
ownership, ACLs, xattrs and SELinux labels. The off-device recovery trial is
recorded in [the backup artifact](../artifacts/btrfs-offdevice-backup-20261026.md).
The [separate-key home boot trial](../artifacts/btrfs-separate-keyed-home-20261026.md)
reflinked its stopped source image on one host Btrfs filesystem, then used
`rsync -aHAXS` to populate new, distinct root and home LUKS2/Btrfs volumes.
The [signed recovery boot](../artifacts/btrfs-offdevice-boot-20261026.md)
used a same-filesystem reflink to make a disposable writable image from that
verified backup, then booted a newly signed UKI against its fresh ESP and
LUKS/Btrfs UUIDs. This remains a VM proof, not a physical firmware or driver
test.

For a physical LUKS root candidate, merge
[`root-btrfs.fragment`](../config/hardware/root-btrfs.fragment) and run the
config gate with `--root-fs btrfs`. Keep Btrfs built in for root mount, and
review the actual subvolume layout, mount options, initrd and UKI command
line together. The migration script now has an explicit `--root-fs btrfs`
path; its `@` root, isolated `@swap`, signed `rootfstype=btrfs` command line,
strict SELinux labels and post-mount swap service booted twice in a disposable
VM. The [integrated Btrfs run record](../artifacts/btrfs-luks-uki-20261026.md)
describes the evidence and limits. A [later UKI A/B run](../artifacts/btrfs-uki-ab-20261026.md)
booted both signed slots and returned to A after promotion and rollback. The earlier
[kernel and host reflink trial](../artifacts/btrfs-host-profile-20261026.md)
provides separate config evidence. These VM trials do not establish a physical
motherboard, GPU, NIC or keyboard path.
An additional [signed root-slot run](../artifacts/btrfs-root-slot-20261026.md)
booted a separate `@trial` subvolume from B and returned to A's `@` root;
their root contents stayed isolated. The online snapshot did not coordinate
application state or establish package-update rollback.
The [versioned B-root run](../artifacts/btrfs-versioned-root-20261026.md)
then reflinked the kernel source tree within `@trial`, built PAMD5C with a
distinct signed module tree, booted B's new own-key UKI, and returned to A's
older PAMD5B on the next boot. A root subvolume snapshot supplies the
separate root identity; reflinks share unchanged file data within Btrfs.
This still does not establish whole-userspace rollback or physical hardware.
The [root-slot helper probe](../artifacts/btrfs-root-slot-helper-20261026.md)
added a fail-closed way to turn a reviewed read-only snapshot into a new
top-level root and update its fstab before publication. The helper does not
coordinate application state or sign a UKI, so it is one update step rather
than a complete physical-host recovery mechanism.
The [signed VM follow-up](../artifacts/btrfs-root-slot-boot-20261026.md)
booted a helper-created root through a temporary B UKI, returned to A,
restored the original B UKI, booted the restored B, and returned to A again.
This exercises the ordered VM recovery steps while leaving real keyboard,
GPU, NIC and application consistency tests outstanding.
The [Portage rollback probe](../artifacts/btrfs-portage-rollback-20261026.md)
installed a package in a signed disposable root and confirmed that its
binary, package database and world entry disappeared on return to A. The
original B was restored and booted. This covers one package transaction on
the VM's single-root `/usr` and Portage layout; a physical host with a
separate persistent `/var` or `/usr` must redesign that boundary before
using root-slot rollback. The helper now refuses those split layouts.
The [offline A snapshot trial](../artifacts/btrfs-offline-a-snapshot-20261026.md)
then one-shot booted known B and snapshotted A while it was unmounted. A
matching own-key signed clone booted with strict SELinux and exact firmware
bytes, returned to A, and the original B was restored and booted. The
read-only current-A snapshot was retained for further recovery tests. This
reduces live-root write races, while application data on separate mounts
still requires coordinated quiescence and an independent backup.

### Inventoried AMD/Realtek profile and firmware

The current host reports AMD GPU PCI `1002:7590`, NVMe, USB xHCI and Realtek
NIC PCI `10ec:8168` driven by `r8169`; its corresponding
[`network-realtek-r8169.fragment`](../config/hardware/network-realtek-r8169.fragment)
is a concrete candidate, not a universal Ethernet selection. The
[isolated config trial](../artifacts/physical-kernel-profile-20261026.md)
resolved these fragments on Gentoo 7.3 and passed the gate. No resulting
kernel or module was built or booted on the host. Firmware, out-of-tree driver
compatibility, keyboard visibility at the real LUKS prompt, and recovery
still need device-specific tests before physical installation.
The [initial RX 9060 XT firmware gate](../artifacts/rx9060xt-firmware-gate-20261026.md)
found a concrete blocker: at that stage the encrypted VM had no persistent GPU firmware,
and the 14 relevant files on the current host are `.zst` while PAMD4 has
`CONFIG_FW_LOADER_COMPRESS=n`. The reviewed
[manifest](../config/hardware/rx9060xt-amdgpu-firmware.paths) records names
declared by the PAMD4 module for this host's AMD IP blocks.
`scripts/verify-firmware-set.py` checks the exact module release, resolved
kernel config, declared firmware names, file presence and compression format.
It can additionally require one SHA-256 per installed file with
`--sha256-manifest`, verify compressed payload integrity with `zstd` or `xz`,
and require root-owned, non-writable, non-symlinked files below the resolved firmware root with
`--require-root-owned`. When the entire vendor directory is deliberately
minimal, pass `--exact-vendor-directories` with the SHA-256 manifest too. It
rejects any extra file, symlink or subdirectory in each vendor directory named
by the manifest. It does not scan other vendor directories. Omit this option
when the named vendor directory intentionally contains additional reviewed
device firmware. The
[host byte-hash observation](../artifacts/rx9060xt-host-firmware-20261026.sha256)
pins this host's present Arch package bytes only. Generate a separate
manifest after the chosen Gentoo package is installed; passing hashes do not
make opaque firmware inspectable or prove that a GPU initializes.
Supply uncompressed files from a reviewed Gentoo firmware package for this
candidate, or build a distinct kernel and signed UKI with zstd firmware
loading. The package's license and AMD microcode/initramfs flags require
review before a physical install. The
[RX 9060 XT package USE profile](../config/hardware/rx9060xt-linux-firmware.package.use)
and 14-path manifest were staged in the encrypted VM; a resolver-only
preview selected one firmware package with the intended flags. At that stage
no firmware package had been fetched or installed, and no persistent license
acceptance was made. This gate cannot replace a GPU boot test.
For a distinct kernel that enables zstd firmware loading, the
[zstd-only kernel fragment](../config/hardware/firmware-zstd-only.fragment)
and [alternative package USE line](../config/hardware/rx9060xt-linux-firmware-zstd.package.use)
select the compressed files without also enabling XZ. Choose **one** of the
plain and zstd firmware package lines for each root; combining them is
ambiguous. The optional `--firmware-zstd-only` kernel config gate checks the
resolved decoder selections. A Btrfs VM
[PAMD5D candidate record](../artifacts/pamd5d-zstd-firmware-20261026.md)
shows the separate release built and signed, its actual `amdgpu.ko` passing
the 14-file host firmware hash/format gate, B booting with zstd support, and
an ordinary reboot returning to older A. The later
[Gentoo B-root install](../artifacts/rx9060xt-gentoo-install-20261026.md)
merged `sys-kernel/linux-firmware-20261019` with `savedconfig` and
`compress-zstd` and a command-scoped license allowance, then checked exactly
14 root-owned, labeled, hash-pinned files against PAMD5D's signed AMDGPU
module. The package and files survived a second B boot; a normal reboot
returned to A. Portage's kernel capability check required both `KERNEL_DIR`
and `KBUILD_OUTPUT` to name the PAMD5D versioned tree. The physical GPU was
not exercised.
The later [physical-only verified-root zstd build](../artifacts/physical-verified-root-zstd-firmware-build-20261027.md)
passed the same 14-file gate against this host's pinned compressed bytes.
Its Gentoo guest did not install those firmware files; a physical root must
install a reviewed Gentoo package and repeat the exact-byte inventory.
When updating an A/B Btrfs host, keep each root slot's installed firmware
format compatible with that slot's kernel. A running A kernel without zstd
support cannot use B's compressed files; verify the fallback root's firmware
and module pair before promoting B on physical hardware. The later
[A fallback firmware run](../artifacts/rx9060xt-a-fallback-firmware-20261026.md)
installed the same 14 raw payloads as plain files for PAMD5B, after making a
read-only Btrfs snapshot of A. Its verified A→B→A boot sequence preserved
plain files in A and zstd files in B. This is still a VM-tested fallback;
the physical GPU and recovery controls remain untested. The ESP and swap
subvolume are shared, while `/usr/lib/firmware` is part of each root snapshot
in this layout.
The [license/world follow-up](../artifacts/rx9060xt-license-world-20261026.md)
checked that all 14 selected paths in the 20261019 distfile's `WHENCE` map
to `LICENSE.amdgpu`, then put an exact-package allowance in both VM roots.
The [optional package.license profile](../config/hardware/rx9060xt-linux-firmware.package.license)
is for a physical host only after reviewing its firmware and license text;
the generic installer does not copy it. The text describes binary-only
firmware and restricts reverse engineering, so this GPU path cannot meet a
strictly open-firmware requirement. If chosen, install only this profile in
`/etc/portage/package.license/`, recheck ownership and SELinux labels, and
run `FEATURES=-test emerge -pvuDN @world` to preview the update graph.
Both VM roots returned zero pending packages without a license mask warning.
This does not establish future firmware compatibility or a successful full
world rebuild.
The optional
[`physical-amd-r8169-minimal.fragment`](../config/hardware/physical-amd-r8169-minimal.fragment)
removes current-host-unused Wi-Fi, NFS/9p, tunnels, legacy xtables and
Intel thermal support while retaining nftables NAT
for future VM networking. The resolved preview reduced `=m` symbols from
30 to the 12 reviewed NIC/GPU Kconfig symbols in the
[allowlist](../config/hardware/physical-amd-r8169-modules.allow). This
reduction is specific to the inventoried machine and its current workloads.
The generic hardened fragment now also requests
`CONFIG_MODULE_FORCE_LOAD=n` and `CONFIG_MODULE_FORCE_UNLOAD=n` for the next
kernel build; normal signed-module unloading remains available. The physical
kernel config gate now requires both disabled in every module-capable
candidate and requires normal `CONFIG_MODULE_UNLOAD=y`. The current
PAMD4HVZ export still resolves `CONFIG_MODULE_FORCE_UNLOAD=y`, so this change
has **not** passed a rebuilt-kernel or boot gate and must not be credited to
the current A/B trial. Archived resolved configs are retained byte-for-byte;
the repository check confirms that the new gate rejects them for this exact
reason. Check the next resolved `.config` before signing it.
A separate [incremental Gentoo 7.3 build](../artifacts/physical-force-module-off-incremental-build-20261028.md)
now resolves both forced operations to `n`, compiles a distinct physical-only
`bzImage` and 13 signed modules, and passes the independent embedded-config,
module, PCI-alias and firmware gates. A later
[clean-source build](../artifacts/physical-force-module-off-clean-build-20261028.md)
passed the same gates with a separate release and new module certificate.
That clean kernel later passed a
[direct NVMe/LUKS VM boot](../artifacts/physical-force-module-off-nvme-boot-20261028.md)
with SELinux Enforcing, live signed-module load/unload and rejection of a
signature-corrupted module. This direct boot bypassed UEFI Secure Boot.
The [fresh own-key OVMF follow-up](../artifacts/physical-forceoff-ownkey-uki-boot-20261028.md)
booted the clean kernel as a db-signed UKI from a separate NVMe ESP, passed
the exact PK/KEK/db and LUKS/SELinux live gate twice, and confirmed the
signed module still loads and unloads. That root was mutable ext4.
A matching verified-root A/B release and physical boot remain separate acceptance
steps. The trial also exposed a module-file mode issue under `umask 077`:
normalize only public installed modules and indexes to `0644` and their
directories to `0755`, then verify signatures and modes before release.
From the candidate guest, run
[`normalize-module-tree-modes.py`](../scripts/normalize-module-tree-modes.py)
with the release and exact module-path allowlist, first with `--apply` and
then without it. The helper inventories the entire release tree before
changing any mode and refuses an unexpected private file or symlink. Run
the module-signature verifier again afterward. The private signing key
belongs in the build tree and must never be made public by this step.
The optional
[`physical-amd-r8169-vendors.fragment`](../config/hardware/physical-amd-r8169-vendors.fragment)
requests the 70 other Ethernet vendor menus found enabled in the PAMD2
resolved config to `n` while retaining Realtek and the generic Ethernet/PHY
stack. This was drafted from the current PCI inventory during the PAMD2
build and is **not** part of that running build. The later PAMD3 resolved
config has only Realtek's vendor menu enabled and passes the exact-vendor
gate. PAMD3 built and booted in QEMU with the intended LSMs; the detailed
result is in the [build record](../artifacts/physical-kernel-build-20261026.md).
The PAMD3 build exposed the still-enabled old Realtek 8139 driver and Intel
IOMMU on the inventoried AMD host. The revised vendor fragment turns off
`CONFIG_8139TOO`; the optional
[`physical-amd-only.fragment`](../config/hardware/physical-amd-only.fragment)
turns off Intel IOMMU while retaining AMD IOMMU. Merge both only for this
AMD/R8169 machine, resolve Kconfig, and require those disabled symbols as
shown above. An Intel host needs its own controller and IOMMU selection.
### Signed module inventory and VM kernel candidates

The subsequent VM-bootable PAMD2 candidate uses the revised common
hardening fragment to compile out kexec, tracing/debugfs, the eBPF
syscall/JIT, USB monitoring and selected debug bookkeeping while retaining
KCFI, ThinLTO, strict SELinux and an exact 12-symbol module allowlist. Its
[`build record`](../artifacts/physical-kernel-build-20261026.md) distinguishes
the completed first compile from this reduced build. The installed PAMD2
release contains 13 signed `.ko` files because AMDGPU also emits
`amdxcp.ko`. Check those exact paths with:

```sh
python3 scripts/verify-module-signatures.py RELEASE BUILD_CERT.x509 \
  --allowlist config/hardware/physical-amd-r8169-modules.paths \
  --build-cert-sha256 "$BUILD_CERT_SHA256"
```

The verifier now inventories the entire `lib/modules/RELEASE/` tree. A `.ko`
under `extra/`, `updates/`, or another directory outside `kernel/` fails if
it is not explicitly approved. Run `depmod` before verifying this tree: the
gate requires an exact `modules.dep` inventory, a binary loader index, and
read-only `modprobe --show-depends` resolution of each module to reviewed
files. It refuses stale text or binary indexes without loading a module.
The [loader-index trial](../artifacts/module-loader-index-20261027.md)
exercised stale text and binary indexes, then the regenerated state. For a
separately signed external driver, record every external `.ko` path relative
to the release directory in a private `EXTERNAL_PATHS` file and supply both independently retained
certificate hashes:

```sh
python3 scripts/verify-module-signatures.py RELEASE BUILD_CERT.x509 \
  --root "$STAGED_ROOT" --allowlist REVIEWED_KERNEL_PATHS \
  --build-cert-sha256 "$BUILD_CERT_SHA256" \
  --external-allowlist "$EXTERNAL_PATHS" \
  --external-certificate "$EXTERNAL_CERT" \
  --external-cert-sha256 "$EXTERNAL_CERT_SHA256"
```

Each module is snapshotted before `modinfo` and PKCS#7 verification. The
external signer must differ from the in-tree build signer, and the full
vermagic must agree across the installed set. Re-run `depmod`
after installation, then run this gate and check actual module loading in a
disposable boot. Its dry run does not test runtime device probing.
The [mixed-signer trial](../artifacts/whole-module-tree-signatures-20261027.md)
exercised the failure and success paths with preserved signed Gentoo modules.

PAMD2 booted with SELinux Enforcing, auditd and seatd running, but fails the
revised gate because the old LSM list named Landlock and Yama without
compiling them. PAMD3 corrects those built-in LSM selections and the
Realtek-only vendor selection. It booted with strict SELinux Enforcing,
Landlock and Yama active, Yama mode 2, auditd/seatd, signed modules and
the VM firewall all verified. PAMD4 adds the two current-host-specific
driver cuts and also passed the full VM boot and security checks. All these
trials are in QEMU, not physical host boot evidence.
The `stage-versioned-kernel.sh` migration helper now accepts an exact
`--module-allowlist` for modular releases. It verifies every installed
PKCS#7 signature against the saved build certificate on the read-only
source and again on the encrypted destination. The
[integrated PAMD4 UKI/LUKS trial](../artifacts/modular-uki-luks-20261026.md)
staged all 13 signed modules, booted the PAMD4 kernel under the project's
own Secure Boot keys and LUKS2, promoted B, then rolled back and booted
the old A release. Both slots passed the secure guest checks. Matching
physical AMD GPU, Realtek NIC, firmware and input devices remain untested.

### Host virtualization and firewall roles

The VM boot candidate still retains built-in virtio disk, network and RNG
to exercise the kernel under QEMU. For a bare-metal-only final config,
merge [`physical-no-guest-virtio.fragment`](../config/hardware/physical-no-guest-virtio.fragment)
**last** and repeat the config gate with `--physical-only`. The PAMD4-based
host-only [resolved config](../artifacts/kernel-configs/physical-amd-pamd4-hostonly.config)
passed with AMD host KVM, nftables NAT, the exact 12 modular symbols and the
two unused-driver cuts. It has not been compiled or booted.
The resulting config cannot boot the virtio test VM, so it requires its own
real-hardware boot and recovery evidence before use.
If this machine will also host QEMU/libvirt guests, merge
[`host-kvm-libvirt-amd.fragment`](../config/hardware/host-kvm-libvirt-amd.fragment)
and add `--host-kvm amd` to the gate; PAMD4 and its host-only preview already
include those requirements. The current host actually uses
`kvm_amd`, `vhost_net`, `tun` and `bridge`; the first physical preview lacked
all four. The corrected host-only preview resolves KVM AMD, TAP, bridge and
vhost-net to `y`, plus nftables bridge-family and bridge connection tracking,
while retaining the same 12 modular symbols and keeping
KVM *guest* virtio support out. Host KVM and guest virtio are separate roles.
The read-only host inventory currently shows the libvirt `default` network
active on bridge `virbr0`; a deployment must rediscover the bridge names
instead of hard-coding that observation as a universal rule.
VFIO passthrough and its SELinux/device policy need another profile if the
actual workload requires them.
The current local Portage snapshot offers `app-emulation/qemu`,
`app-emulation/libvirt` and `sec-policy/selinux-virt`; no musl/strict SELinux
libvirt installation has been completed in this project. Its `virt-network`
USE dependency includes dnsmasq, ebtables and an iptables-or-nftables option.
The VM's `gentooshit-firewall` service loads a policy containing
`flush ruleset`: **do not reuse or reload that service on a libvirt host**,
because it would erase libvirt-managed network rules. A host policy needs
its own table and a reviewed interaction with libvirt's network backend.
[`render-host-firewall.py`](../scripts/render-host-firewall.py) creates a
separate `inet gentooshit_host` table scoped to explicitly named uplinks;
it does not touch forwarding or other owners' tables. The
[namespace packet trial](../artifacts/host-firewall-scope-20261026.md)
checked IPv4/IPv6 management access, unauthorized drops, a simulated bridge
input path and preservation of another forward hook over two reloads. It
has not been installed on the real host. Real IPv4/IPv6 forwarding/NAT and
management-access tests with libvirt are still required. A kernel
config that passes `--host-kvm amd --require-nft-nat` proves only that the
needed kernel facilities are available.

### GPU vendor choices and external modules

| Hardware path | Kernel/Mesa candidate | libc and status |
| --- | --- | --- |
| Intel graphics | Select `graphics-intel-i915.fragment` **or** `graphics-intel-xe.fragment` by PCI ID; Mesa `VIDEO_CARDS="intel"`; check firmware | musl or glibc candidate; physical boot untested |
| AMD GCN/RDNA graphics | `graphics-amd.fragment`; Mesa `VIDEO_CARDS="radeonsi"`; match `amdgpu` firmware to the ASIC | musl or glibc candidate; physical boot untested |
| NVIDIA with open graphics | `graphics-nouveau.fragment`; Mesa `VIDEO_CARDS="nouveau nvk"` where the exact card supports NVK | musl or glibc candidate; card support/performance untested |
| NVIDIA proprietary graphics | `graphics-nvidia-proprietary.fragment`; `x11-drivers/nvidia-drivers[wayland,modules]` on a glibc image; sign every out-of-tree module | **glibc required** by the current Gentoo ebuild; physical boot untested |

These are selected profiles, not a universal `VIDEO_CARDS` value. Hybrid laptops need both
their integrated GPU and discrete GPU paths, plus explicit output routing and suspend tests.
Older AMD and Intel hardware may need other Mesa drivers. Mesa documents
[Intel ANV firmware requirements](https://docs.mesa3d.org/drivers/anv.html),
[the AMDGPU kernel family](https://docs.kernel.org/gpu/amdgpu/index.html), and
[NVK's per-generation support](https://docs.mesa3d.org/drivers/nvk.html).

The current Gentoo `nvidia-drivers-615.78.08` ebuild and
[Gentoo package dependencies](https://packages.gentoo.org/packages/x11-drivers/nvidia-drivers/dependencies)
require `sys-libs/glibc`. NVIDIA's open **kernel** module option inside that proprietary
package does not remove its glibc userspace dependency. The open Nouveau/NVK path is a distinct
driver stack. A physical NVIDIA machine therefore does not justify silently installing glibc
into the musl fixture. The [Gentoo NVIDIA guide](https://wiki.gentoo.org/wiki/Nvidia-drivers)
also describes the need to rebuild and sign external modules after kernel updates.

`CONFIG_MODULE_SIG_FORCE=y` in the encrypted VM refuses unsigned modules. A proprietary NVIDIA
path needs a controlled module-signing process for every driver update. The VM removes its
autogenerated private *in-tree* module key after building. The VM's modalias
blacklist is not a hardware profile: audit the modules
required by the actual GPU, NIC, storage controller, input path, and firewall
before restricting autoload on a physical host. A blacklist does not prevent
direct insertion of a signed module; compile truly unwanted modules out and
test a recovery boot before relying on that reduction.
For external modules,
`scripts/create-module-signing-key.sh` creates a separate RSA signing key under a private host
state directory and refuses a repository path. This is a **test identity**; a physical host
needs its own separately controlled signer and backup procedure. Keep its `.key` on the trusted
build/signing host. Stage only the matching
`.crt` as `certs/gentooshit_external_modules.pem` in the kernel source, then merge
`config/hardware/external-module-trust.fragment` **after** the base/crypt fragments and run
`make LLVM=1 olddefconfig`. Check that the resulting config has both
`CONFIG_SYSTEM_TRUSTED_KEYS="certs/gentooshit_external_modules.pem"` and
`CONFIG_MODVERSIONS=y`; inspect the certificate fingerprint before building. Rebuild and install
the kernel and in-tree modules, verify their signatures, remove the generated in-tree private
key, and boot the matching newly signed UKI. Give each physical-host kernel build a distinct
release suffix; never replace the module tree of a running release in place. Merely copying the
PEM into an already built kernel does not add trust.
The [PAMD4 own-key UKI trial](../artifacts/modular-uki-luks-20261026.md)
verified this distinction in the running encrypted VM. Its preserved source
tree contained the public PEM, but `CONFIG_SYSTEM_TRUSTED_KEYS=""` kept it
out of the runtime trust list. The kernel loaded its original build-signed
R8169 module, while rejecting both an unsigned probe and a same-release
probe signed by the separate, untrusted host key. That AMD profile should
retain this smaller trust set; a proprietary-driver profile needs a new
reviewed build with the external certificate explicitly embedded.
`scripts/prepare-luks-source.sh --update-id ID --external-module-trust`
provides a guarded source-VM build path using a distinct `-uID-strict`
release. It refuses a preexisting target kernel or module tree and caps its
build at two jobs. The previous release must remain installed. A unique
release and two UKI entries still do not snapshot the mutable root or make
old userspace dependencies reappear; test both versions with the actual
driver and recovery environment before relying on rollback. A
[source-VM clone run](../artifacts/versioned-kernel-modules-20261026.md)
verified the new and old kernel/module pairs after separate boots, but not
an encrypted physical-host update.

Build an out-of-tree module for **that exact kernel source, configuration, and `Module.symvers`**, strip it first
if stripping is required, and export the unsigned `.ko` to the signing host through a trusted
path. Review the build and source before signing: the helper checks signatures and version
metadata, not source provenance. Sign with
`scripts/sign-external-module.sh --release KERNEL_RELEASE --reference TRUSTED_BUILD.ko --module UNSIGNED.ko --output SIGNED.ko --sign-file PATH_TO_KERNEL_SCRIPTS_SIGN_FILE`.
It refuses to replace an output, checks key ownership/mode and key/cert match, compares
the **full** `vermagic` against an in-tree module exported from the same trusted kernel build,
and verifies the appended PKCS#7 signature against the pinned certificate before
publishing. Install that exact signed file into the matching kernel's module tree, run
`depmod -a KERNEL_RELEASE`, run the whole-release signature inventory above,
and test `modprobe` plus module removal in a disposable boot.
`config/hardware/module-trust-probe/` provides a tiny no-device test module for this gate.
In the disposable guest, copy that directory to a private location and run
`make LLVM=1 -C /usr/src/linux M="$PWD" modules`; export its unsigned `.ko` and one in-tree
`.ko` from the freshly built target kernel as the signer's `--module` and `--reference` inputs.
Before installing the signed result, confirm the unsigned probe fails to load under
`CONFIG_MODULE_SIG_FORCE=y`. Then import the signed result, load and remove it, and confirm a
one-byte-modified copy is rejected. For strict SELinux, stage probe binaries under the
target `/lib/modules/KERNEL_RELEASE/` tree and apply `restorecon` before invoking `insmod`;
`kmod_t` cannot search a root home build directory labeled `user_home_t`. Remove the probe
from the installed module tree and rerun `depmod` after testing.
Do not put the host private key in the guest, encrypted disk, ESP, UKI, or repository. A
kernel/driver update needs the rebuilt driver and new signed UKI released as one tested unit;
the repo does not yet provide an atomic physical-host update or recovery mechanism.
The source kernel also enables Clang KCFI; an NVIDIA module must compile and load against that
exact kernel configuration. Disabling KCFI to make a driver load would change this project's
security target and needs its own recorded rationale and test. The
[kernel module-signing guide](https://docs.kernel.org/admin-guide/module-signing.html) requires
signing after any stripping, protecting the private key, and distinguishing kernel releases or
module versions when reusing a key. `CONFIG_MODVERSIONS` checks exported symbol versions; it
does not prove that a proprietary module supports this kernel's Clang KCFI ABI.
The disposable source-VM acceptance/rejection run is recorded in
[the external module trust artifact](../artifacts/external-module-trust-20261026.md).
The same trust anchor was also booted in an
[own-key UKI/LUKS VM clone](../artifacts/secureboot-update-20261026.md), where
the updated kernel accepted a host-signed module built from its synchronized
source tree and refused unsigned or modified copies.

## Boot trust and recovery

After the hardware-specific kernel and userspace choices have been reviewed, continue with [firmware key enrollment, signed UKI/LUKS checks and recovery](23-physical-boot-trust.md). The [A/B release contract](20-physical-verity-ab-transaction.md) names the additional gates before a physical rollout.
