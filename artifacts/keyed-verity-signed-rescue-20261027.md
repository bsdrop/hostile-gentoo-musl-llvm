# Current root/home dm-verity rescue boot · 2026-10-27 UTC

## Signed inputs and boot boundary

The current [signed sidecar](keyed-verity-sidecar-20261027.md) covers the
separately encrypted root and home send streams. The rescue opener
[`open-keyed-recovery-verity.sh`](../scripts/open-keyed-recovery-verity.sh)
pins the recovery public key, signed manifest, metadata and both streams'
verity parameters. It requires exact-size, read-only data and hash block
devices. It verifies the Ed25519 signature and hash-tree digest, runs
`veritysetup verify`, opens a read-only dm-verity mapping, reads the complete
unpadded stream through that mapping, checks its signed SHA-256 and requires
verity status `verified`. A failure after opening closes the mapping. No
corruption-bypass options are requested.

The Gentoo VM built an initramfs for the reviewed
`7.3.0-gentoo-u20261026V1-strict` kernel (`CONFIG_DM_VERITY=y`). It includes
the opener, signed sidecar trust files, OpenSSL and veritysetup. `lsinitrd`
showed the public recovery key and detached signature, with no Secure Boot
private key or SSH private key. The exported initramfs SHA-256 is
`b0577f394aea2a3a3aff847c248aaefa2f53c7b26195da165f9584386589d16e`.
The host verified the six exported input hashes and embedded kernel config,
then signed the rescue UKI with its local `db` key. Signature and PE-section
checks passed; the UKI SHA-256 is
`17006b7dc5509136e3eb07e101545a4cdb7696889d456db21ce139d2468ebbd9`.
The reviewed command line adds only `rd.break=pre-mount` to the restored
Btrfs-root template. Installed A/B UKIs were not changed.

## Disposable VM trial

The prior V1 rescue root was stopped. A same-filesystem
`cp --reflink=always` produced a separate writable root image on the outer
encrypted Btrfs test drive. `btrfs filesystem du -s` showed 20.32 GiB shared
and 0 B exclusive immediately after cloning. The enrolled OVMF varstore was
also reflinked; the existing varstore and six pre-existing VMs were left
untouched. A virtual FAT boot drive exposed only the newly signed UKI at
`EFI/BOOT/BOOTX64.EFI`. QEMU used one vCPU, `nice 10`, host CPU affinity 4–5
and no network. The copied varstore passed the own-key PK/KEK/db gate before
boot, and OVMF booted the signed V1 UKI to a pre-mount rescue shell.

The four current-generation files were attached as distinct read-only raw
virtio disks. Inside the guest, their device sizes and read-only flags were:

| Device | Input | Bytes | Read-only |
| --- | --- | ---: | --- |
| `/dev/vdc` | root padded stream | 20,188,622,848 | yes |
| `/dev/vdd` | root hash tree | 158,973,952 | yes |
| `/dev/vde` | home padded stream | 12,288 | yes |
| `/dev/vdf` | home hash tree | 4,096 | yes |

`open-keyed-recovery-verity.sh home /dev/vde /dev/vdf` returned 0 after
authenticating 10,149 stream bytes. The root invocation with `/dev/vdc`
and `/dev/vdd` returned 0 after authenticating all 20,188,620,973 stream
bytes. Both `veritysetup status` outputs reported `status: verified`,
`mode: readonly`, the expected signed root hash and the intended data/hash
devices. The mappings were `/dev/mapper/gentooshit-keyed-home` and
`/dev/mapper/gentooshit-keyed-root`.

## Negative checks and limits

Two new reflinks of the **home** data and hash files were changed by one
byte each; the canonical sidecar files were never modified. A second
separate one-vCPU VM booted the same signed UKI with a fresh root-image and
varstore reflink. With a changed data byte at offset 4096 and the original
tree, `veritysetup verify` reported `Verification failed at position 4096`;
the opener returned 1. With original data and a changed tree byte at offset
0, the pinned tree SHA-256 check rejected the input; the opener returned 1.
After both attempts, `veritysetup status gentooshit-keyed-home` reported
`inactive` (exit 4). An attempted QMP hotplug into the first VM failed
because its PCIe root bus was not configured for hotplug; the negative checks
therefore used the second isolated VM with both pairs attached at boot.
Both disposable VMs then powered off normally. Offline checks of both copied
OVMF varstores still found only the project's own PK, KEK and db certificates;
the six previously running Gentoo VMs remained running.

This proves the current pair can be authenticated in the tested signed
rescue VM. It does not prove a completed `btrfs receive` from these mappings,
physical Secure Boot enrollment, firmware behavior on Intel/AMD/NVIDIA
hosts, or loss of the trusted signing machine. The virtualized host controls
QEMU and its backing files. Reflinks share storage extents and do not form an
independent backup; the complete signed bundles and sidecar still need a
separate encrypted device and an independently held recovery key pin.

A [later trial](keyed-verity-receive-20261027.md) performed a write-mode
`btrfs receive` from both current mappings into a fresh LUKS2/Btrfs target
and checked the result after a separate signed rescue boot.
