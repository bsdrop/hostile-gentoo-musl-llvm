# PAMD5D zstd firmware candidate · 2026-10-26 UTC

## Purpose and isolation

The current physical AMD GPU host has 14 reviewed firmware names installed
only as `.bin.zst`. PAMD4 and the encrypted Btrfs PAMD5C boot have
`CONFIG_FW_LOADER_COMPRESS=n`, so their otherwise signed AMDGPU module cannot
load those compressed files on that host. The
[host byte-hash record](rx9060xt-host-firmware-20261026.sha256) pins the
current files; it does not imply that the GPU will initialize on Gentoo.

The Btrfs VM booted its existing B UKI once from `@trial` while A remained
first in BootOrder. Inside that encrypted B root,
`cp -a --reflink=always` cloned the PAMD5C source tree to a distinct PAMD5D
path. The private PAMD5C module signing key was absent. After `make clean`,
the new `.config` differs from PAMD5C only in the release suffix and these
firmware options:

```text
CONFIG_FW_LOADER_COMPRESS=y
# CONFIG_FW_LOADER_COMPRESS_XZ is not set
CONFIG_FW_LOADER_COMPRESS_ZSTD=y
```

The resolved PAMD5D config SHA-256 is
`7ed421d4b939215cd5778034a6ef31e290a3cf569679d3cef8f39378ddcef1c8`.
The [config](kernel-configs/physical-amd-pamd5d-btrfs-zstd.config) and
[small fragment](../config/hardware/firmware-zstd-only.fragment) are in the
repository. The source Kconfig defaults XZ on when compressed firmware is
enabled; it was explicitly disabled to avoid an unrelated decoder and paged
firmware buffer. `CONFIG_ZSTD_DECOMPRESS=y` was already present. The
[physical config gate](../scripts/verify-physical-kernel-config.py) passed
PAMD5D with built-in Btrfs, AMD/R8169, USB/NVMe, KVM host, nft NAT and exact
module allowlist. Its new `--firmware-zstd-only` condition passed PAMD5D and
rejected PAMD5C, which lacks the decoder.

The guest build uses `nice -n10 make LLVM=1 -j2 bzImage modules` in the
existing QEMU process whose every thread is affined to host CPUs 4–5. The
plain and ext4 encrypted VMs remain running. Build, module signing,
initramfs export, own-key UKI signing, boot and return-to-A results must be
recorded separately; a resolved config alone is not boot evidence.

The guest's local `linux-firmware-20261019` ebuild offers `savedconfig` and
`compress-zstd`; its `REQUIRED_USE` excludes simultaneous XZ and zstd, and
its install path applies the saved 14-path list before zstd compression.
The [alternative package USE line](../config/hardware/rx9060xt-linux-firmware-zstd.package.use)
selects that path with `-initramfs`. A temporary `emerge -pv` using a
command-scoped `ACCEPT_LICENSE` and USE override selected exactly one
`linux-firmware-20261019` package with `savedconfig compress-zstd
-compress-xz -initramfs`, reporting a 656,928 KiB distfile. No package was
fetched or merged and no persistent license acceptance was made.
The B root can be tested in this VM without a physical GPU. Any later zstd
firmware package install belongs in B only, after booting its zstd-capable
kernel or selecting that exact build tree for the ebuild's kernel check.
The A fallback must retain firmware in a format its older kernel can load.

## Build and firmware gate

The two-job, nice-10 build completed. The new bzImage SHA-256 is
`7190658045d189a7c5d4b480da62e5fa787d32a3b151c62b5e8964a7cec91c6d`.
The host extracted its embedded release and config and found exactly
`7.3.0-gentoo-u20261026PAMD5D-strict` and the reviewed config hash above.
`modules_install` put exactly 13 `.ko` files in the distinct PAMD5D tree;
every PKCS#7 signature matched its public build certificate and the exact
AMD/R8169 installed-path allowlist. The certificate SHA-256 is
`2e5962446f5ae707ef1ef8d55000d2e5d9b40297f2572228634eae42e4c2e9c5`.
The private module-signing key was removed after installation and verification.

The actual installed PAMD5D `amdgpu.ko` was exported over pinned SSH, with
matching source/export SHA-256
`70d09d4dd28c0b594266772464b5fa01d149da27a72126578b688e9d136c2fdc`.
The [firmware gate](../scripts/verify-firmware-set.py) compared its declared
names and exact release with the 14 host `.zst` files, the reviewed PAMD5D
config, the [host SHA-256 record](rx9060xt-host-firmware-20261026.sha256),
compressed-payload integrity and root-owned, non-writable paths. **All 14
passed.** The earlier PAMD4/PAMD5C config fails the zstd-only config gate.
This removes the specific *file format* blocker seen in the earlier
[firmware record](rx9060xt-firmware-gate-20261026.md); it does not prove that
the firmware versions work on the GPU.

## Signed UKI, B boot and A return

The strict/enforcing B root built a new-release dracut image in its private,
labeled workspace. The export helper verified all 13 module signatures and
the initramfs's crypt/Btrfs/SELinux modules, device nodes, pre-pivot policy
loader and exclusion of private key/login material. The six public UKI
inputs crossed pinned SSH with an exact SHA-256 manifest. The host compared
the exported kernel config to the reviewed snapshot, reran the physical
profile gate with `--firmware-zstd-only`, and signed the B UKI with its own db
key. `sbverify` passed; PE section inspection matched the input bytes. The
new signed B UKI SHA-256 is
`43b83fd947ae326914841d251fdedfb87f1d7e02efcccc70a573e8edb081fc3e`.

An ordinary reboot first returned to the unchanged A: PAMD5B on `@`,
BootCurrent 0007 and A first in BootOrder. From there the guarded publisher
replaced only B after checking old and new hashes. The fallback UKI remained
identical to A, SHA-256
`f6a7a709753e0b904920b04864b5eb4d7cb01aed5b65ab60eeff99e13f335646`.
A's secure A/B verifier reported zero failures before the one-shot B trial.

BootNext 0008 then booted **PAMD5D** from `@trial` with own-key Secure Boot,
LUKS2 and strict/enforcing SELinux. `/proc/config.gz` showed zstd compressed
firmware support enabled and XZ firmware loading disabled. The secure A/B
verifier and hardware-candidate verifier each reported zero failures; all
13 installed modules again passed PKCS#7 verification. Kernel taint was 0,
encrypted swap was active, and audit loss/backlog were both 0. The following
ordinary reboot returned to Boot0007, PAMD5B and `@` without a PAMD5D module
tree in A. Both UKI hashes remained pinned, A's secure verifier reported zero
failures, and audit loss/backlog were again 0. The three QEMU processes
remained running on the host throughout; no physical disk or motherboard
UEFI variables were changed.

## Boundary

At the end of this kernel-only trial, the VM had no persistent AMD GPU
firmware and no physical RX 9060 XT. No Gentoo firmware package had been
installed or license acceptance persisted. The positive 14-file check used
the host's installed Arch firmware bytes. A [subsequent B-root install](rx9060xt-gentoo-install-20261026.md)
installed and verified the Gentoo package without globally accepting its
license. A future physical candidate must install and hash
the reviewed firmware separately in each root slot, verify the driver loads
on the actual GPU, display connectors and accelerated userspace, and test
recovery on that motherboard. This VM trial establishes a zstd-capable signed
kernel, exact module set, boot and A fallback; it cannot establish a physical
GPU boot or full userspace-upgrade rollback.
