# Physical-kernel-target Btrfs/LUKS initrd build · 2026-10-27 UTC

## Isolated build

The stopped [HVZ kernel-build VM](physical-verified-root-zstd-firmware-build-20261027.md)
qcow2 and own-key OVMF variable store were reflinked into a **separate**
private runtime. The original disk was not booted or modified. QEMU ran with
2 guest vCPUs, 4 GiB RAM, host affinity CPUs 10,11, and nice 10. The private
LUKS test key was submitted over the serial socket. The booted guest used
release `7.3.0-gentoo-strict`, had `SecureBoot=1`, `SetupMode=0`, strict
SELinux `Enforcing`, and a confined `sysadm_t` root SSH session.

The target **physical-only** release was the previously built
`7.3.0-gentoo-u20261027PAMD4HVZ-strict` kernel. Its exported bzImage again
passed the embedded config/release gate, and its config passed the physical
AMD/NVMe/USB/R8169 Btrfs, zstd-firmware, and exact module-symbol gate. The
target release's signed modules were already installed in the guest clone.

The first Dracut attempt failed because `btrfs-progs` was absent in this ext4
source guest. Only the clone then installed Gentoo `sys-fs/btrfs-progs-7.3`
with `USE="-man -convert -lzo"`, `MAKEOPTS=-j2`, one Portage job, load
limit 2, and nice 10. This avoided unrelated documentation dependencies.
The reviewed, private [Dracut SELinux build policy](../config/selinux/dracut_build.te)
was installed in the clone before the successful build. Dracut 112 ran with:

```sh
dracut --tmpdir "$PRIVATE_LABELED_WORKDIR" --no-hostonly \
  --no-hostonly-cmdline --add 'crypt selinux btrfs' \
  --omit 'systemd resume qemu qemu-net virtfs virtiofs nvdimm' \
  --compress 'zstd -T1 -3' "$PRIVATE_INITRD" \
  7.3.0-gentoo-u20261027PAMD4HVZ-strict
```

The command exited 0. Its private log SHA-256 was
`baf53f7d0f6c7f795fe92f965ccb24db4e1db045015545fc1ead84c187db9942`
with no warning/error/failure pattern. The guest's audit counter reported
`enabled=1`, `lost=0`, `backlog=0`, and `ausearch` found no recent AVC or
USER_AVC record. This is guest-build evidence, not a physical SELinux boot.

## Exported initrd and read-only checks

| Evidence | Result |
| --- | --- |
| Compressed private initrd size | 12,092,280 bytes |
| Compressed SHA-256, equal in guest and host | `54ea5610b549897b1d0c8139895ee2f1cf7976548e67347d492b68de3bc87bf1` |
| CPIO members | 989 |
| Dracut module names | 20; includes `crypt`, `btrfs`, `selinux`, `rootfs-block`; excludes `qemu`, `virtiofs`, `resume`, `systemd` |
| Embedded `.ko` files | 0 |
| Essential device nodes | `console` 5:1, `null` 1:3, `kmsg` 1:11, `random` 1:8, `urandom` 1:9; all root-owned `0600` characters |
| Sensitive key/login path matches | 0 |
| Private complete per-member inventory JSON SHA-256 | `843717231e59d8d18b90d651eb038da51311930715de52dea0c989bd0231e1d5` |

The [physical initrd gate](../scripts/verify-physical-initrd.py) passed the
actual compressed bytes with the independently supplied matching SHA-256 and
`--root-fs btrfs`. Its `--inventory` mode produced the private complete
per-member record (mode `0600` under a private runtime). The same candidate
was rejected with a wrong SHA-256 and with `--root-fs ext4`. The VM normal
and verified-root trial initrds were also
retested and rejected under the same physical policy with their correct
hashes. Synthetic negative fixtures cover missing LUKS components, wrong
device numbers, non-root ownership, embedded kernel modules, SSH login
material, and VM/trial Dracut content.

The new gate accepts this as a **normal mutable Btrfs root** initrd. The
target kernel has dm-verity support, but this initrd contains no physical
verified-root manifest, hook, or release transaction. It has not been joined
with target filesystem and LUKS UUIDs, signed by a physical db identity,
copied to a physical ESP, or booted on actual hardware. In particular, the
guest uses Virtio to boot its **old** kernel while merely building this
physical-target initrd; it does not prove that the target kernel boots the VM.

The trial VM shut down normally. Both the source and clone qcow2 passed
`qemu-img check`, the clone varstore still passed the own-key check, and the
pre-existing libvirt VM remained running. No private key or disk image was
added to Git.
