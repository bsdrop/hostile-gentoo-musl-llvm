# Physical verified-root kernel config gate · 2026-10-27 UTC

The normal physical kernel-config gate accepted the existing PAMD5B Btrfs
candidate even though it has `CONFIG_DM_VERITY=n`. That is correct for its
mutable-root profile, but insufficient evidence for a physical dm-verity
release. A new explicit `--verified-root-backing files|partitions` option
requires `--physical-only --root-fs ext4`, `CONFIG_DM_VERITY=y`,
`CONFIG_DM_BUFIO=y` and built-in ext4. The
reviewed signed-UKI root-hash design does not use the separate kernel
root-hash-signature option or FEC; both must resolve to `n`. The file-backed
layout additionally requires `CONFIG_BLK_DEV_LOOP=y`, `CONFIG_BTRFS_FS=y`
and Btrfs POSIX ACL support for the tested LUKS/Btrfs image store.

On the stored resolved configurations, the VM-booted `verity-v1.config`
passed both backing checks. The physical PAMD5B config passed its original
hardware gate but failed the new file-backed gate precisely because
`DM_BUFIO` was absent and `DM_VERITY` was disabled. The first host-only
verity merge also lacked Btrfs; the tightened file-backed gate rejected
it with `CONFIG_BTRFS_FS: verified root needs y, found n` and
`CONFIG_BTRFS_FS_POSIX_ACL: verified root needs y, found absent`.
Changing only the loop symbol to `m` rejected file backing but remained
acceptable for partition
backing in the unit test.

For a physical-only config trial, the stopped own-key A/B qcow2 was reflinked
on encrypted host Btrfs and booted as an isolated Gentoo VM. The resource
gate used 1 guest vCPU, 2 GiB RAM, host CPUs 10-11 and nice 10. The guest
reached `BootCurrent=0007` with SELinux `Enforcing`. Its Gentoo
`linux-7.3.0-gentoo` source merged the existing
`physical-amd-pamd4-hostonly.config` with `kernel-verity.fragment` and
`root-btrfs.fragment` in a private `/run` directory. An external-output
`olddefconfig` was rejected
because that source tree was already built; no `mrproper` was run. With the
merged config selected by `KCONFIG_CONFIG` and `HOSTCC=clang CC=clang
LLVM=1`, `olddefconfig` resolved successfully in the disposable clone.

The resulting
[`physical-amd-pamd4-hostonly-verity.config`](kernel-configs/physical-amd-pamd4-hostonly-verity.config)
has SHA-256
`56dce1f48fd7007dd217c2cb2babbd49e779c1caa55f758fc025652e5a3be991`.
Against the prior resolved host-only file, 21 Kconfig symbols changed,
including a distinct `LOCALVERSION`:
`DM_VERITY` and `BTRFS_FS` became `y`, `DM_BUFIO` and Btrfs POSIX ACL support
resolved to `y`, nine Btrfs dependencies became `y`, and seven optional
debug/FEC/root-hash-signature choices appeared as `n`. With `--physical-only`,
NVMe, USB input, AMDGPU, r8169, the exact module allowlist, KVM host and
nftables NAT still selected, the full static physical gate passed:

```sh
python3 scripts/verify-physical-kernel-config.py \
  --config artifacts/kernel-configs/physical-amd-pamd4-hostonly-verity.config \
  --storage nvme --root-fs ext4 --physical-only --input usb --gpu amd \
  --network-driver CONFIG_R8169 \
  --module-allowlist config/hardware/physical-amd-r8169-modules.allow \
  --host-kvm amd --require-nft-nat --verified-root-backing files
```

The VM shut down normally with service exit status 0. Its stopped qcow2
passed `qemu-img check`, and the cloned varstore still passed the own-key
PK/KEK/db check. The pre-existing libvirt VM was left running. The new
resolved config is a **candidate**: this trial did not compile its kernel,
sign a physical UKI, install it on a disk, test hardware, or remove the
two-boot gap for mutable Btrfs slots. A production verified-root profile
still needs a reviewed physical initrd, signed manifest, installer and
rollback transaction.
The [later isolated build](physical-verified-root-kernel-build-20261027.md)
compiled the distinct-release candidate and verified its public outputs;
the physical boot and update boundaries remain.
