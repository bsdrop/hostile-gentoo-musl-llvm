# Versioned kernel in an encrypted Btrfs root slot · 2026-10-26 UTC

## Test boundary and source

This follows the [signed `@`/`@trial` root-slot run](btrfs-root-slot-20261026.md).
The Btrfs VM's QEMU process remained running, with two vCPUs, host affinity
CPUs 4–5 and nice 10. The plain VM, the ext4 encrypted VM and the unrelated
host workload were not stopped. A remained the default Boot0007 root `@`;
B was selected once with BootNext=0008 and mounted `@trial`. No physical host
disk or motherboard UEFI store was modified.

Only PAMD5B among the installed AMD/R8169 candidates had `CONFIG_BTRFS_FS=y`,
so the new B-root release derives from its verified Gentoo 7.3 source tree.
The source `.config` matched the installed PAMD5B config byte for byte and
the old build's private module signing key was absent. Inside the encrypted
Btrfs `@trial` root, `cp -a --reflink=always` cloned that source tree to the
distinct PAMD5C path. After `make clean`, the resolved new config differed
from PAMD5B only in `CONFIG_LOCALVERSION` and produced release
`7.3.0-gentoo-u20261026PAMD5C-strict`. Its SHA-256 is
`2c5c396e09272a5e84f493232c6e71157272d846a9a90acd54d6e0413c5db5a6`.
The host's [physical profile config gate](../scripts/verify-physical-kernel-config.py)
passed it with built-in Btrfs, AMD GPU, R8169, NVMe, USB input, KVM host,
nftables NAT, the exact modular Kconfig allowlist and reviewed disabled
hardware/debug options. This static result alone does not establish a boot.

The guest build used `nice -n10 make LLVM=1 -j2 bzImage modules` under the
shared two-core host affinity. The new bzImage SHA-256 was
`7824e355fe514344c349296ceb85fcff4b9ea1ff919673de2de4f2d7c0a3d9e5`.
The host independently extracted its embedded config and release and found
the exact reviewed values. `modules_install` installed 13 modules in the
PAMD5C-specific tree. The PKCS#7 verifier checked every installed module
against the newly generated public build certificate and the exact AMD/R8169
module-path allowlist. The B root retained the public certificate and
versioned source/`Module.symvers`, then removed the temporary private module
signing key. A's older module tree was untouched.

## Building under strict SELinux

The first B-root dracut attempt failed because `kmod_t` could not read a
`user_tmp_t` symlink under its default `/var/tmp` workspace. Moving the
workspace to generic `/run` did not solve it: strict SELinux denied
`sysadm_t` creation of five character device nodes and `kmod_t` access to
the copied module tree. Dracut returned success despite missing device
nodes, which the initramfs inventory check correctly rejected. Raw audit
records documented the denials.

[`dracut_build.te`](../config/selinux/dracut_build.te) defines one private
file type for `/var/tmp/gentooshit-dracut`. It permits the confined admin to
build there and `depmod` to manage only that type; it grants no new access to
generic `/var/tmp` or `/run` labels. The directory is root-owned, mode 0700.
[`install-dracut-build.sh`](../config/selinux/install-dracut-build.sh) installs
and verifies the policy on an already enforcing system; the initial
[`setup-enforcing.sh`](../config/selinux/setup-enforcing.sh) also installs it.
The policy was tested in B, then installed on A after fallback.

[`export-running-btrfs-uki.sh`](../scripts/export-running-btrfs-uki.sh)
requires the labeled private workspace and verifies the live LUKS, Btrfs
root, fstab, signed command line, strict SELinux, Secure Boot, kernel config,
public module certificate and all 13 signatures before building. It rejected
the two incomplete initramfs attempts. The successful run checked essential
device nodes, `crypt`, `btrfs` and `selinux` dracut modules, cryptsetup and
Btrfs tools, the pre-pivot SELinux loader and absence of private key/login
material. Only six public UKI inputs and their SHA-256 manifest were exported
to tmpfs. During the build session the audit loss counter reached 915; that
session therefore does not support a zero-loss audit claim. The subsequent
PAMD5C boot reported `lost 0` and `backlog 0`.

## Signed B update and fallback

The host transferred the six exports over pinned SSH and checked every
manifest hash. [`build-exported-uki.sh`](../scripts/build-exported-uki.sh)
rechecked the embedded kernel config/release and exact Btrfs `@trial` command
line, then signed with the host-held own db key. `sbverify` passed before and
after PE section inspection; the signed `.linux`, `.initrd`, `.cmdline`,
`.osrel` and `.uname` sections matched their inputs byte for byte. The new
signed B UKI SHA-256 is
`a986d2c2a9e3891780860b6ef1456ab9521926ce9f25bf9197f722be029db671`.
A stayed at
`f6a7a709753e0b904920b04864b5eb4d7cb01aed5b65ab60eeff99e13f335646`.

After an ordinary reboot returned to A's PAMD5B and `@` root,
[`publish-uki-slot.sh`](../scripts/publish-uki-slot.sh) replaced only B from
a pinned-hash tmpfs staging file. The removable fallback remained identical
to A. [`uki-abctl.sh`](../scripts/uki-abctl.sh) set a one-shot BootNext for B
while BootOrder kept A first. B booted **PAMD5C** from `@trial` with Secure
Boot, LUKS2 and strict/enforcing SELinux. The secure A/B verifier and hardware
candidate verifier each reported zero failures. All 13 installed PAMD5C
modules again passed PKCS#7 verification; kernel taint and audit loss were 0.

The next normal reboot returned to Boot0007, PAMD5B, and `@`. A did not have
the PAMD5C module tree. Both UKI hashes were unchanged, audit loss was 0,
and the secure A/B verifier again reported zero failures. All three QEMU
processes remained running; none of the host's physical disks or motherboard
UEFI variables were touched.

## Reflink and remaining limits

`cp -a --reflink=always` was appropriate for the source-tree copy **inside
the same encrypted Btrfs filesystem**. The root-slot copy itself was a
Btrfs subvolume snapshot: it preserves a separate subvolume identity for
`rootflags=subvol=@trial` while sharing unchanged extents until writes.
Neither mechanism creates an independent backup, guarantees application
consistency for an online snapshot, or captures the shared ESP and `@swap`.
This trial proves a real cross-release kernel/module boot and normal A
fallback in this VM. It does not prove a whole userspace upgrade rollback,
power-loss atomicity, automatic failure detection, anti-rollback, or physical
Intel/AMD/NVIDIA hardware behavior.
