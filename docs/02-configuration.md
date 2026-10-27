# 02 · Configuration — make.conf, USE, FEATURES, kernel

The configuration that defines this system, with the reason for each choice. The live files are in
`config/` (`make.conf`, `kernel-base.fragment`, `kernel-hardened.fragment`, `sysctl-hardening.conf`,
`etc-portage/`). Per-package overrides are listed in [07-exceptions.md](07-exceptions.md). The values
below are the final hardened base, not the early bring-up. The KDE attempt's X-enabling overrides live
in [`config/experiments/package.use/qa-kde`](../config/experiments/package.use/qa-kde); the installer
does not apply them to the no-X11 base. The Guru and hyproverlay repository declarations are also in
`config/experiments/`, along with KDE-only test exceptions; the base install uses the main Gentoo
repository only.

## Profile

`default/linux/amd64/23.0/musl/llvm`. This profile ships the target toolchain by default: `CC=clang`,
`CXX=clang++`, `LD=ld.lld`, `AR=llvm-ar`, `NM=llvm-nm`, and sets `pie cet seccomp`.

There is no `musl/llvm/hardened` or `musl/llvm/selinux` composite profile. The hardened and selinux
leaf profiles are GCC-based and would drop LLVM, which is required. Hardening and SELinux are therefore
layered on top through flags and USE; see E2 in [07-exceptions.md](07-exceptions.md).

## make.conf

```sh
COMMON_FLAGS="-march=x86-64-v3 -O3 -pipe -fstack-protector-strong -fno-semantic-interposition \
              -flto -D_FORTIFY_SOURCE=3 -fstack-clash-protection -fcf-protection=full \
              -ftrivial-auto-var-init=zero -fzero-call-used-regs=used-gpr"
LDFLAGS="-Wl,-O1 -Wl,--as-needed -Wl,-z,relro -Wl,-z,now -Wl,-z,noexecstack -Wl,-z,separate-code"
ACCEPT_KEYWORDS="~amd64"
FEATURES="test fail-clean buildpkg preserve-libs parallel-install"
PORTAGE_LOGDIR="/var/log/portage"
USE="clang lto pie selinux hardened btrfs -elogind dbus nls opengl qml wayland pipewire alsa libinput \
     policykit networkmanager screencast vaapi vulkan -X -pulseaudio -systemd -gnome -kde -qt5 -qt6"
VIDEO_CARDS="virtio virgl" # VM default; a hardware.conf can override this
INPUT_DEVICES="libinput"
GRUB_PLATFORMS="efi-64"
```

- `-flto` (full): the target is full LTO. `-flto=auto` is a GCC spelling; clang needs `-flto` or
  `-flto=thin`. Bring-up used ThinLTO for build speed and lower RAM, then switched to full LTO; see E1
  and [06-full-lto.md](06-full-lto.md).
- Hardening flags: `-fstack-protector-strong`, `-D_FORTIFY_SOURCE=3`, `-fstack-clash-protection`,
  `-fcf-protection=full` (CET; `endbr64` verified in shipped binaries), `-ftrivial-auto-var-init=zero`,
  and `-fzero-call-used-regs=used-gpr`. `-O3` is used. PIE, CET, and seccomp also come from the 23.0
  profile; RELRO, BIND_NOW, noexecstack, and separate-code come from LDFLAGS. These were applied in two
  passes (full LTO, then the extra flags) via `emerge -e @world`; see E16.
- `ACCEPT_KEYWORDS="~amd64"`: the musl/llvm profile is experimental and many dependencies are only in
  `~amd64`; see E3.
- `FEATURES=test`: kept globally as part of the target. It is the main source of breakage (see
  [08-findings.md](08-findings.md)); per-package exceptions and command-scoped `FEATURES=-test` for
  bulk installation stages avoid test dependencies that pull Xorg or cannot resolve.
- `PORTAGE_LOGDIR`: `fail-clean` deletes the build directory on failure. This keeps a copy of every
  `build.log` so compile errors remain available.
- `-X -pulseaudio -systemd`: no X server, no PulseAudio daemon, no systemd init; small X protocol
  libraries can still appear as dependencies.
- The VM defaults to `GENTOO_MARCH=x86-64-v3` and `VIDEO_CARDS="virtio virgl"`. The installer
  creates an empty, root-owned `/etc/portage/hardware.conf` and `config/make.conf` sources it
  after setting defaults. A future physical image can set a verified CPU level, GPU flags, and
  build parallelism there without editing the canonical VM config. Portage's make.conf parser
  accepts assignments and `source`, but not shell `if` statements or `${VAR:-default}` expansion.
  See [13-physical-host-port.md](13-physical-host-port.md); no physical image is verified.

## Effective toolchain

```
CC=clang  CXX=clang++  LD=ld.lld  AR=llvm-ar  CHOST=x86_64-pc-linux-musl  ELIBC=musl
clang 22.1.8 ; LLD 22.1.8 ; ldd → "musl libc (x86_64)"
```

GCC was absent from the initial base. A later Firefox build pulled GCC as a build dependency, while
clang remained the selected `CC`/`CXX`; see [10-final-report-musl.md](10-final-report-musl.md).

## Kernel

Built with clang (`make LLVM=1`); config is `make defconfig` plus two fragments merged in order:
`config/kernel-base.fragment` (base) and `config/kernel-hardened.fragment` (v2 hardening).

Base fragment (`kernel-base.fragment`):

- virtio built in (`VIRTIO_BLK/PCI/NET/GPU`, `INPUT_EVDEV`, `EXT4_FS`, `EFI_STUB`): the root filesystem
  mounts with no initramfs, and virtio input reaches Wayland without unsigned modules. VT and
  framebuffer console support remain built in for an interactive QEMU window. The unused Intel i915
  GPU driver is disabled; the VM exposes only virtio graphics. Generic HDA audio and virtio RNG
  are built in for the disk launcher's virtual devices. Physical GPU and storage candidates live in
  `config/hardware/` and require separate validation.
- serial (`SERIAL_8250_CONSOLE`): headless console after reboot.
- `NF_TABLES`, `NF_TABLES_INET`, and `NFT_CT` built in: the module-free VM
  kernel can enforce one IPv4/IPv6 nftables input policy without a runtime
  module load. The earlier image shipped an `iptables` command but could not
  create its missing filter table. `config/firewall/nftables-vm.conf` is a
  VM-only default-deny policy; `gentooshit-firewall` loads it through one
  nftables transaction and retains loaded rules when the OpenRC service stops.
  SSH is admitted only from QEMU's `10.0.2.2` gateway. Replace this address
  after a real NIC and management network have been inventoried.
- SELinux (`SECURITY_SELINUX`, `AUDIT`, `CONFIG_LSM=...,selinux`, `EXT4_FS_SECURITY`): required for the
  SELinux target; see [04-selinux.md](04-selinux.md).
- base hardening (`RANDOMIZE_BASE`, `FORTIFY_SOURCE`, `HARDENED_USERCOPY`, `INIT_ON_ALLOC`,
  `SLAB_FREELIST_HARDENED`, `STACKPROTECTOR_STRONG`).
- old PC Card/CardBus and AGP buses plus the legacy raw-port `iopl`/`ioperm`
  interface set to `n` in the modern x86 VM baseline. A real older machine
  must use its hardware inventory to opt these back in before building.
- `CONFIG_EXPERT=y` makes the old x86 compatibility switches visible so
  `modify_ldt`, 16-bit segments, and vsyscall emulation resolve to `n`.
  The image already boots with `vsyscall=none`; compiling that emulation out
  removes it from the kernel too. `/dev/port` is disabled while ordinary
  32-bit program support remains available. Very old Wine
  or DOSEMU workloads needing 16-bit segmented code require a separate
  compatibility profile. The VM also disables pre-1.0 virtio PCI support;
  launchers explicitly present modern Virtio 1 devices. Check the final
  `.config` and actual PCI IDs before treating these as absent.
- The current hardened fragment also requests `kexec`, kprobes, ftrace,
  debugfs, USB monitoring, detailed symbol tables and selected debug
  bookkeeping off in new builds. `DEBUG_WX` and ordinary kernel symbols
  remain for hardening checks and crash reports. Earlier booted VM kernels
  predate part of this reduction; each new resolved config and boot needs
  its own verification.
- The revised fragment requests Landlock and Yama as actual built-in LSMs,
  and the LSM list now names only `landlock,lockdown,yama,selinux`. An earlier
  PAMD2 config named Landlock and Yama while both were compiled out; that
  candidate is not evidence for these protections. PAMD3 subsequently built
  and booted with both in `/sys/kernel/security/lsm`, Yama mode 2, and an
  opt-in Landlock file-read denial. See the
  [physical build record](../artifacts/physical-kernel-build-20261026.md).
- The hardening sysctl file no longer writes `kernel.kexec_load_disabled`,
  `kernel.unprivileged_bpf_disabled`, or `net.core.bpf_jit_harden` in new
  images: this profile compiles out kexec and the eBPF syscall/JIT, so those
  procfs keys are absent. A bootable older kernel with those features still
  enabled needs its own runtime setting during a rollback trial.
- the later disposable QEMU profile
  [`virtio-no-modules.fragment`](../config/hardware/virtio-no-modules.fragment)
  sets `CONFIG_MODULES=n` after the VM-only minimal-module fragment. This
  removes the kernel module loader itself; a modprobe blacklist only limits
  automatic loading. The source VM verified that its needed virtio, crypto,
  input, display and audio paths were built in. SELinux policy modules remain
  loadable through `semodule`; they are unrelated to kernel `.ko` modules.
  Physical GPU and network profiles must make a separate choice after their
  device inventory, especially proprietary NVIDIA drivers. The
  [static-kernel run record](../artifacts/static-kernel-surface-20261026.md)
  shows the resolved options, actual boot, and OpenRC pruning result.

Hardened fragment (`kernel-hardened.fragment`), clang-specific and KSPP:

- KCFI and kernel LTO: `CONFIG_CFI` (forward-edge Control Flow Integrity; this is the kernel 7.1 name,
  renamed from `CONFIG_CFI_CLANG`), `CONFIG_CFI_PERMISSIVE=n`, `LTO_CLANG`, `LTO_CLANG_THIN`. The
  gcc-plugin features STACKLEAK and RANDSTRUCT are not available under clang; KCFI and LTO are used
  instead.
- register and stack hardening: `ZERO_CALL_USED_REGS`, `RANDOMIZE_KSTACK_OFFSET(_DEFAULT)`,
  `SCHED_STACK_END_CHECK`, `VMAP_STACK`.
- lockdown LSM: `SECURITY_LOCKDOWN_LSM(_EARLY)`; mode chosen at boot with `lockdown=`.
- allocator and list hardening (KSPP): `INIT_ON_FREE_DEFAULT_ON`, `SHUFFLE_PAGE_ALLOCATOR`,
  `LIST_HARDENED`, `BUG_ON_DATA_CORRUPTION`, `SLAB_BUCKETS`, `KFENCE`.
- IOMMU strict, `STRICT_KERNEL/MODULE_RWX`, `DEBUG_WX`, `SECURITY_DMESG_RESTRICT`,
  `LEGACY_VSYSCALL_NONE`, `DEVMEM=n`, `PROC_KCORE=n`.

Boot command line (`/etc/default/grub`): serial console and the SELinux LSM, plus the KSPP and CPU
mitigation set: `lockdown=confidentiality`, `mitigations=auto,nosmt`, explicit
spectre/ssb/l1tf/mds/tsx/mmio/retbleed/gds switches, and `slab_nomerge init_on_alloc=1 init_on_free=1
randomize_kstack_offset=on pti=on vsyscall=none debugfs=off`.

## Runtime sysctl (`config/sysctl-hardening.conf`)

Installed as `/etc/sysctl.d/99-hardening.conf` on both images. KSPP-style settings:
`kernel.kptr_restrict=2`, `dmesg_restrict=1`, `yama.ptrace_scope=2`,
`kernel.randomize_va_space=2`, the `fs.protected_*` set, and network hardening
(`rp_filter`, no redirects, no source routing). It also sets supported performance values such as
`vm.swappiness`. The fresh VM boot showed that requesting FQ and BBR without their kernel features
made OpenRC's sysctl service fail; those optional values now live in
`config/experiments/sysctl-network-performance.conf` for hosts that enable and test both features.
New production builds compile out kexec, userfaultfd and the eBPF
syscall/JIT, so the corresponding runtime sysctl keys are intentionally
absent from this file.

## Not changed

musl is not replaced by glibc; OpenRC is not replaced by systemd; clang remains the default compiler;
`-X`, `-pulseaudio`, and `-systemd` stay global; LTO and PIE stay on; `FEATURES=test` stays on; the
profile is not changed to an easier one.
