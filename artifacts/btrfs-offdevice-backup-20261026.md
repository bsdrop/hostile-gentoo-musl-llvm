# Separate-disk Btrfs backup and restore · 2026-10-26 UTC

## Source and destination

The source was the read-only inactive-A snapshot created in the earlier
[offline A trial](btrfs-offline-a-snapshot-20261026.md): subvolume ID 262,
UUID `c3037622-76fb-454b-9ffa-63c69be40655`, parent A UUID
`04389fbf-a3e3-244d-99d9-ac065b7f5ffb`. The encrypted Btrfs guest was
back on default A, Boot0007, strict SELinux Enforcing. The sender mounted the
Btrfs top level temporarily, checked `ro=true` and the exact snapshot UUID,
then unmounted it. After transfer, A was still on `@`, Enforcing, with the top
level unmounted and BootOrder `0007,0008,...`.

The host root is Btrfs over LUKS on `/dev/nvme0n1p2`. The backup directory
was mode `0700` on a **different physical disk**, `/dev/sdb`, itself LUKS
encrypted and Btrfs formatted. Thus a reflink from the guest root or host
NVMe into this directory was impossible. A local Btrfs snapshot or reflink
would still have depended on the source device. The guest sent the snapshot
over the pinned SSH connection with `btrfs send --proto 1`; the host wrote a
mode `0600` `.part` file, synced it, then renamed it to the final stream.

| Item | Observed value |
| --- | --- |
| Stream size | 20,240,404,268 bytes |
| Stream SHA-256 | `e40f61fb4825ecb23980fbe8fa1b6e44bea2cefeecfd1e4e1a33fd7e8cf0376f` |
| External backing device | `/dev/sdb` → outer LUKS → Btrfs |
| Source backing device | host `/dev/nvme0n1p2` → LUKS → Btrfs VM image |

The external encrypted directory also contains the original signed A and B
UKIs, their public PK/KEK/db certificates, owner GUID and the matching source
LUKS2 header backup. The copied A and B SHA-256 values are respectively
`f6a7a709753e0b904920b04864b5eb4d7cb01aed5b65ab60eeff99e13f335646`
and `43b83fd947ae326914841d251fdedfb87f1d7e02efcccc70a573e8edb081fc3e`.
The header reports source LUKS UUID `a51fe374-c14a-4a80-b1cc-ff4192995891`
and has SHA-256 `2de6ee9ea63191c8229dfcce8e06f1580ae3c820ede06699b16eed5665f3b42f`.
No private Secure Boot key or unlock secret was copied there. The stream is
the independent data backup; the nested raw image below was a restore probe.

## Restore on a fresh encrypted filesystem

A separate 32 GiB raw disk image on the external drive was initialized as
LUKS2, UUID `391b7412-33d0-4387-a894-960de0ccd888`, and Btrfs, UUID
`8a1f76df-b194-4dc9-a884-f2bec8789d1c`. Its key stayed in private host
state. Its exact virtio serial, size, LUKS UUID, Btrfs UUID and empty top
level were checked before receiving. This nested image is only a validation
target; the outer `/dev/sdb` encryption protects the canonical stream.

The first recovery VM ran an own-key signed PAMD5B kernel with strict SELinux
Enforcing. That kernel had Btrfs built in, but the older ext4 userspace needed
`btrfs-progs`; Portage had left the new binary and libraries as
`portage_tmp_t`, so they were restored to their intended labels before use.
`btrfs receive` then exposed a real strict-policy recovery boundary:
`fsadm_t` could not relabel a new, unlabeled subvolume root from a `sysadm_u`
SSH session to the stream's `system_u:object_r:root_t`; running the worker as
`system_u` got past that check but could not write `shadow_t`. A proposed
`sysadm_t` write rule was rejected by policy `neverallow`. `setenforce 0`
also failed as designed because the kernel has
`CONFIG_SECURITY_SELINUX_DEVELOP=n`. No broad rule was left installed and no
production A/B policy was weakened. This test VM was shut down after cleaning
its partial subvolumes and temporary policy.

The actual receive used an isolated Gentoo minimal live ISO with pinned
SHA-256 `88e6136d0980304690ebf558dc4dab71111cd107eaf6db861c1e60ddd7dcc015`.
The live rescue VM had one vCPU, nice 10 and host CPU affinity 4–5. Its SSH
Ed25519 host key was pinned against the fingerprint read from its serial
console. It opened only the exact test LUKS disk, mounted its empty Btrfs top
level with `nosuid,nodev,noexec`, and accepted the complete stream. The
resulting subvolume was ID 256, UUID
`903c0399-9137-4d4f-92b4-a9733cf19032`, **Received UUID**
`c3037622-76fb-454b-9ffa-63c69be40655`, and `readonly`. About 21 GiB was
used on the 32 GiB target, leaving about 12 GiB.

The following source and received-file SHA-256 values matched:

| File in snapshot | SHA-256 |
| --- | --- |
| `/var/lib/portage/world` | `f45a001ac88db04689bd812bf8fa6051699fab67b7e6dd0e20de2d7ec07e8fce` |
| `/etc/portage/package.license/99-rx9060xt` | `743ba7547276973d5986cd1bda39829d59403a6825f3c759f987caa12782e747` |
| `/etc/fstab` | `5f9aa79495c89cf285aaf4d59835c7f4a61f889a7243b5af99b891f1b6c0038c` |

All 14 plain AMDGPU firmware files passed the pinned
[raw-byte manifest](rx9060xt-firmware-raw-20261026.sha256), with no `.zst`
variants or symlinks in that vendor directory. The received `/etc/gshadow`
retained owner/group `0:42`, mode `0440` and
`security.selinux=system_u:object_r:shadow_t`. The recovery VM synced and
unmounted the target, closed LUKS, reopened it by its exact UUID, remounted
read-only, and rechecked the received UUID, read-only flag, world hash and
SELinux xattr.

## Limits

At this stage the rescued data had not been booted from the new device. The
validation raw disk had no ESP, and the copied UKIs named the original root
UUIDs. A [subsequent working-copy trial](btrfs-offdevice-boot-20261026.md)
reflinked that image, added a new ESP and destination-specific signed UKI,
then booted the restored root under own-key Secure Boot and strict SELinux.
The backup stream still excludes the ESP, `@swap`, other
subvolumes, external application data, NVRAM, private signing keys and unlock
secrets. At the time of this data-receive run the checksum detected accidental
corruption but was not authenticated. The [later bundle procedure](../docs/15-btrfs-offdevice-backup.md)
adds a separate Ed25519 signature over the checksum manifest. The rescue ISO
was hash pinned but was not booted
under the project's own Secure Boot keys; treat rescue-media authenticity as
a separate deployment requirement. See the [procedure](../docs/15-btrfs-offdevice-backup.md).
