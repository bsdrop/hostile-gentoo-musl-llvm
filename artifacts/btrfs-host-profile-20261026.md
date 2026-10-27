# Btrfs root candidate, reflink, and SELinux trial · 2026-10-26

## Why this profile exists

The current host root is Btrfs (`/dev/mapper/cryptroot[/@]`,
`compress=zstd:3`). `cp --reflink=always` on two temporary files in the
host's `qemu-run/` filesystem succeeded; `filefrag -v` showed the same
physical extent and the `shared` flag on both files. This provides cheap
host-side copies of a **stopped** qcow2 image or source tree located on that
filesystem. A live qcow2 file requires a coordinated VM snapshot or shutdown
before copying. Inside the Gentoo VM, `/` is ext4; the same reflink request
failed with `Not supported`. Its versioned kernel source copies therefore
still consume separate space. Reflinks save initial data blocks, not the
metadata or blocks changed later.

## Separate PAMD5B kernel

The optional [`root-btrfs.fragment`](../config/hardware/root-btrfs.fragment)
adds built-in Btrfs and POSIX ACLs to the preserved PAMD4 AMD/R8169 source
profile. The existing VM and encrypted UKI remain ext4. The resolved kernel
config is [`physical-amd-pamd5b-btrfs.config`](kernel-configs/physical-amd-pamd5b-btrfs.config):
`7.3.0-gentoo-u20261026PAMD5B-strict`, SHA-256
`2d6d65098de8e51ab20d7abb171bd8d2c507857664469b78597c6be1467e123a`.
The config gate passes with `--root-fs btrfs`, AMD GPU, NVMe, USB, R8169,
host KVM, nftables NAT, the exact 12 modular Kconfig symbols, and the
existing disabled-hardware checks. Its 13 installed `.ko` files all carry
PKCS#7 signatures verified against this build's public certificate. The
private signing key was deleted after installation.

The guest built the kernel with `make LLVM=1 -j2` under its 2-vCPU limit.
Its bzImage SHA-256 is
`03d3820a6b3924976dcf8ca54fad2864bf3c48917c6bdb130648874b7910fcaa`;
the build certificate SHA-256 is
`cc10e31d3616550bdb2f1027769705773f57ba8920e2d359759216d215306725`.
`verify-bzimage-config.py` matched the image's release header and embedded
IKCONFIG byte for byte to the exported config. PAMD5B was installed as a
distinct `/boot` and `/lib/modules` release. A GRUB one-shot boot reached
PAMD5B while the persistent default remained PAMD4.

On the PAMD5B boot, `verify-guest.sh --hardware-candidate` reported zero
failures. SELinux was Enforcing, the LSM stack included Landlock and Yama,
kernel taint was zero, and the same 13 module signatures passed again.
`sys-fs/btrfs-progs-7.3` was installed with the small
[`package.use` profile](../config/hardware/btrfs-progs.package.use), retaining
`convert` and zstd support.

## Filesystem and SELinux exercise

A 256 MiB sparse loopback image was formatted as Btrfs and mounted with
`compress=zstd:3`. It accepted `@` and `@snapshots` subvolumes. Within `@`,
`cp --reflink=always` succeeded; changing the clone did not change its
source. A read-only snapshot preserved the original bytes after a later
source write, and `btrfs property get` reported `ro=true`. The test volume
was unmounted and its loop device detached cleanly; `btrfs check --readonly`
completed successfully.

Strict SELinux affected this trial in two concrete ways. `losetup` could
not open an image under `/root` labeled `user_home_t`; moving the image to
`/var/tmp` and labeling it `fsadm_tmp_t` let the `fsadm_t` tool attach it.
Newly created test subvolumes initially had no usable label, so the test
explicitly labeled them `mnt_t` before file operations. A physical Btrfs
root needs a reviewed file-context and subvolume creation process; it must
not rely on an unlabeled new root.

Portage also installed two Btrfs udev rule files with `portage_tmp_t`, which
udev could not read. Their labels were restored to `udev_rules_t` along with
the other installed package files. The previous guest verifier used a
`find -context` pattern that missed these files. Its revised check now
rejects a deliberately mislabeled rule; the correct-label run passes.

## Boundary before physical use

This proves a separate Btrfs-capable kernel and Btrfs operations in a VM;
it does **not** prove a Btrfs root boot. The encrypted A/B VM still has
ext4 in its migration script, `/etc/fstab`, and UKI `rootfstype` command
line. A physical Btrfs/LUKS profile needs a dedicated migration path,
subvolume layout, boot and recovery test, SELinux relabel procedure, and
matching signed UKI before it can be called bootable. Snapshots are also
not recursive across nested subvolumes; choose snapshot boundaries
deliberately ([Btrfs subvolume documentation](https://btrfs.readthedocs.io/en/latest/Subvolumes.html)).
