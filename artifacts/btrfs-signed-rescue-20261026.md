# Own-key signed rescue UKI and Btrfs receive · 2026-10-26 UTC

## Separate maintenance image

The [off-device restore](btrfs-offdevice-backup-20261026.md) used a hash-pinned
but unsigned live ISO. For this follow-up, the host reused the six-input,
SHA-pinned PAMD5B export for the [restored boot](btrfs-offdevice-boot-20261026.md).
`build-exported-uki.sh --rescue-pre-mount` first checked its kernel's embedded
config and release, exact original LUKS/Btrfs UUIDs and `@restored` command
line against the reviewed template. It then appended exactly one
`rd.break=pre-mount` and called the explicitly gated `build-uki.sh` mode.
The normal mode still rejected that token in a negative signing test;
the separate mode rejects other break stages and `selinux=0` in three CI
tests. The resulting own-db-signed `Rescue.efi` SHA-256 is
`6b4fb84727eb817dc57b1705b3ebafbfefad6d69e3061f484fed2ef218b589b7`.
The builder verified the PE signature and exact kernel, initrd, command-line,
OS-release and uname sections. The original production UKIs were not edited.

An external Btrfs reflink of the disposable boot-test ESP received the rescue
UKI at its fallback and test explicit-entry paths. A separate reflink copied
the boot-test encrypted root. The copied OVMF varstore was verified against
the project's own PK/KEK/db. The test VM had one vCPU, nice 10, host affinity
CPUs 4–5, no network, and **no** direct QEMU `-kernel` or unsigned ISO path.
The original three Gentoo QEMUs remained running. The private serial helper
submitted the clone's LUKS passphrase without logging it. The guest stopped
at `pre-mount:/#` with `/dev/mapper/cryptroot` active as LUKS2 over `/dev/vda`
and no mounted root. It read `@restored`, UUID
`20e336f0-9522-2442-aa4e-11ed80ea71aa`, with
`ro,rescue=nologreplay`; the kernel confirmed that log replay was disabled.
The older standalone `nologreplay` spelling failed on this 7.3 kernel, as
expected from the [Btrfs mount-option change](https://btrfs.readthedocs.io/en/latest/ch-mount-options.html).
The root was unmounted, cryptroot closed, and the VM powered off. Afterward,
the ESP's three rescue EFI copies still matched the signed SHA-256, the
varstore still matched PK/KEK/db, and the root working copy still shared
20.32 GiB of extents with its parent.

## Receiving the authenticated stream

Before another VM boot, the host reran the [signed bundle verifier](../scripts/verify-recovery-bundle.py)
on the external LUKS/Btrfs disk. Its Ed25519 signature and all 18 hashes,
including the 20,240,404,268-byte canonical send stream, passed. A
same-filesystem reflink made a **read-only** virtio stream disk with 212 bytes
of sector padding. The canonical stream was not modified and continued to
share 18.85 GiB with the trial file. A separate sparse 32 GiB raw disk was
formatted as Btrfs UUID `69aadaba-e19a-481c-bf9b-fed008c58084`. This
destination is a plain Btrfs filesystem **inside the outer encrypted backup
disk**, not a new nested LUKS2 target. The VM checked the destination UUID,
sector counts, empty top level, target writability, and stream read-only flag
before mounting it `nosuid,nodev,noexec`.

An initial `btrfs receive /mnt/receive < /dev/vdd` consumed the real stream
and made a read-only subvolume with the expected Received UUID, then returned
1 with `unexpected header` when it saw the block device's trailing zero
padding. The test image's exact received subvolume was checked for target
UUID, name, read-only state and Received UUID, then deleted and synchronized;
the source stream and earlier recovery images were untouched. The
[documented `-e` option](https://btrfs.readthedocs.io/en/latest/btrfs-receive.html)
ends at the send protocol's END marker. A second receive on the same now-empty
target used `btrfs receive -e /mnt/receive < /dev/vdd` and returned **0**.
Its read-only subvolume ID was 257, UUID
`d7ce51eb-0b0a-584b-a490-05c89bfa188a`, and Received UUID
`c3037622-76fb-454b-9ffa-63c69be40655`. The VM synced and unmounted the
target, closed cryptroot, and shut down cleanly.

The host then opened the target image through a **read-only loop device**.
The received subvolume remained `ro=true`. These persisted SHA-256 values
matched the original snapshot:

| File | SHA-256 |
| --- | --- |
| `/var/lib/portage/world` | `f45a001ac88db04689bd812bf8fa6051699fab67b7e6dd0e20de2d7ec07e8fce` |
| `/etc/portage/package.license/99-rx9060xt` | `743ba7547276973d5986cd1bda39829d59403a6825f3c759f987caa12782e747` |
| `/etc/fstab` | `5f9aa79495c89cf285aaf4d59835c7f4a61f889a7243b5af99b891f1b6c0038c` |

`/etc/gshadow` remained `0:42`, mode `0440`, with
`security.selinux=system_u:object_r:shadow_t`; all 14 AMDGPU firmware files
passed the [raw-byte manifest](rx9060xt-firmware-raw-20261026.sha256).
The loop was unmounted and detached before the external disk was synced.

## Security boundary and next step

The rescue shell appears **after** the target LUKS unlock but **before** the
initramfs loads SELinux policy. It has root authority over attached disks.
Keep this signed maintenance UKI off the normal ESP and on protected offline
media; a person able to select it and persuade an owner to enter the LUKS
passphrase would gain that shell. The signed UKI authenticates its own kernel,
initrd and command line, but the current initramfs lacks the backup-manifest
verifier, `sha256sum`, `openssl`, `mkfs.btrfs` and several inspection tools.
The backup stream was authenticated on the trusted host **before** this VM
boot, not inside the rescue shell. A complete portable recovery image needs
an independently protected backup trust anchor, in-image signature checks,
an encrypted destination path, tested keyboard/storage drivers, and a
physical Secure Boot trial. It must also solve the time between host-side
verification and use of mutable media. This experiment proves the signed
VM boot, LUKS gate, read-only inspection, and actual Btrfs receive steps;
it does not claim a production rescue medium or physical host support.
The [later reflinked-stream trial](btrfs-reflink-verified-rescue-20261026.md)
added in-image signature and stream-hash checks to a separately signed rescue
UKI; its remaining host-mutation and physical-host boundaries are recorded
there.
