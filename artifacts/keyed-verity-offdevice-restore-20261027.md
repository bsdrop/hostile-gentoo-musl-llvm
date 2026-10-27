# External-disk keyed recovery receive and cold readback · 2026-10-27 UTC

## Only the external copy supplied recovery data

The [signed off-device set](keyed-verity-offdevice-20261027.md) on the
LUKS2/Btrfs `/dev/sdb` disk supplied the rescue UKI and four read-only
root/home data and hash files. Its catalog manifest SHA-256 was
`4d04074a73ba8f379deed46b50b2a84f0456d2a13a394d48bf7dde7649a1aacc`;
the signed rescue UKI SHA-256 was
`9ce99ebcfb680d72f55ce70af372cc2cbb76a3440ad2f658b68bc7ea3aea88e4`.
All four backup subvolumes were `ro=true` before and after this trial. QEMU
opened the data and hash files with `readonly=on`. It did not attach the
corresponding copies on the source NVMe.

A stopped V1 rescue root image was reflinked to a new working image on the
external Btrfs disk. The 20.32 GiB of source extents were shared at clone
time; this reflink was only a disposable VM boot disk. A separate copy of an
own-key OVMF varstore passed the PK/KEK/db check before and after the boot.
The VM booted the UKI copied from the **external catalog** to a pre-mount
rescue shell. It had one vCPU, 4 GiB RAM, host affinity CPUs 4–5,
`nice -n 10`, and no network device.

The guest identified its disks by exact size and read-only bit before any
write:

| Device | Input | Bytes | RO |
| --- | --- | ---: | --- |
| `/dev/vda` | disposable rescue root | 34,359,738,368 | 0 |
| `/dev/vdb` | virtual FAT with signed UKI | 528,482,304 | 0 |
| `/dev/vdc` | external `root.send.padded` | 20,188,622,848 | 1 |
| `/dev/vdd` | external `root.hash` | 158,973,952 | 1 |
| `/dev/vde` | external `home.send.padded` | 12,288 | 1 |
| `/dev/vdf` | external `home.hash` | 4,096 | 1 |
| `/dev/vdg` | new sparse recovery destination | 51,539,607,552 | 0 |

The destination had no `blkid -p` signature. The existing rescue-root LUKS
UUID `391b7412-33d0-4387-a894-960de0ccd888` was opened with its separately
held trial key. A **new** 64-byte destination key was generated inside the
guest on `/run` tmpfs and transferred through a private serial socket to a
mode-0600 host state file without printing its bytes. Its SHA-256 was
`41d40108bf3c673df99ac5c0d02d2d2cbaefb9582fe24d653ca9e57be4d236fb`.
The key is not in the repository, the backup set, or either UKI.

## Authenticated receive

The signed `open-keyed-recovery-verity.sh` in the rescue UKI authenticated
home and root, opened distinct read-only dm-verity mappings, read both
complete streams and returned 0. The mapped root stream was 20,188,620,973
bytes; home was 10,149 bytes. The full root hashes were
`6f9829c4f16d749780f86325762dbc50aaba934ba7ab963f54693de9cae52294`
and `f7431cc542aafb68d9285fa4e5393ceab2909a8dfcd7c965f42b709beddd9575`.

Only then was `/dev/vdg` formatted as LUKS2 with AES-XTS-plain64, a
512-bit volume key and Argon2id (`--pbkdf-memory 1048576`,
`--pbkdf-parallel 2`, `--iter-time 3000`). Its LUKS UUID became
`598bb873-46c5-4f1f-80c0-59bec14c7113`; the fresh Btrfs UUID was
`976f65a2-429a-43f6-bc2b-67ff80f556ad`. The empty top-level Btrfs was
mounted `nosuid,nodev,noexec`. These two receives both exited 0:

```sh
btrfs receive -e /mnt/offdevice-recv < /dev/mapper/gentooshit-keyed-home
btrfs receive -e /mnt/offdevice-recv < /dev/mapper/gentooshit-keyed-root
```

The received root and home subvolumes stayed `ro=true`. Their Received UUIDs
were `874bf350-7423-604f-9469-db1ac3d796b7` and
`b7815332-16ef-ef4c-84e7-5f806941d846`. Root `/etc/fstab` and
`/var/lib/portage/world` retained SHA-256
`a56b02ff8e8760109f4cf16100978187597acf3791b667cc42311fbd6748b6b4`
and `f45a001ac88db04689bd812bf8fa6051699fab67b7e6dd0e20de2d7ec07e8fce`.
Home `desktop/.ssh/authorized_keys` retained SHA-256
`da1097cd4252c98c48aaf41786912a468870f0350ae74b8531c99fd7ec3000ae`,
mode 0600 and UID/GID 1000. The sampled SELinux labels were `shadow_t` for
root `/etc/shadow` and `ssh_home_t` for home `authorized_keys`.
Both verity mappings still reported `verified` and `readonly` after receive.
The guest synced, unmounted, closed the target LUKS and both verity mappings,
then powered off normally.

## Separate signed rescue boot

A second rescue VM used a fresh stopped-root reflink and a separate verified
own-key OVMF varstore. It booted the same signed UKI. The recovered 48 GiB
target and a private 512-byte key disk were its only added data disks, both
attached with `readonly=on`; the signed source stream disks were absent.
The key disk carried the 64-byte disposable target key followed by random
padding, and its first 64 bytes matched the private key fingerprint above.

The guest checked the LUKS UUID, opened its dm-crypt mapping `--readonly`,
observed `RO=1` on both target disk and mapping, and mounted the same Btrfs
UUID `ro,nosuid,nodev,noexec`. Both Received UUIDs, both read-only flags,
all three file hashes, ownership, modes and sampled SELinux labels matched
the first boot. It unmounted, closed LUKS and powered off normally. Both
trial varstores still passed the exact owner PK/KEK/db check afterward.
The sparse target occupies about 21 GiB on the external disk.

## Boundary

This proves a signed-UKI rescue receive **from the cross-device copy** and
a separate cold readback of the restored snapshots. It does not boot an
installed OS from the scratch target. This trial deliberately puts both
received snapshots under one disposable LUKS key; the earlier
[full-system recovery trial](btrfs-keyed-full-restore-20261027.md) tested
separate root and home keys and a cold OS boot, but from the original signed
bundles. Physical firmware, real GPU/NIC/keyboard paths, offline custody,
loss of the host holding the key, and application consistency across the
two source snapshot times remain untested.

The two VMs created for this trial shut down normally. At the final process
check, five of the six QEMU PIDs recorded before this continuation still
existed; earlier PID `3249218` was absent. No stop command was sent to that
pre-existing VM. Its exit time and cause were not available from accessible
logs, so it was not restarted blindly.
