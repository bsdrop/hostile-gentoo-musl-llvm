# Independently keyed home backup and restore · 2026-10-27 UTC

## Source and separate device

The [separate-key boot trial](btrfs-separate-keyed-home-20261026.md) left
home closed by default. In its signed, strict/enforcing VM, the home key was
briefly supplied from `/run` tmpfs while no desktop process was active. The
guest mounted the home Btrfs top level and created a read-only snapshot,
`@home-backup-20261027`, with UUID
`b7815332-16ef-ef4c-84e7-5f806941d846`. It sent that snapshot using
`btrfs send --proto 1` over pinned SSH, then unmounted the top level and
closed home again. The closed-state verifier passed afterward.

The 10,149-byte stream was saved to an owner-only directory under the host's
encrypted NVMe Btrfs root. The VM's root/home disks and the later restore
image reside on a **different physical disk**, the external encrypted Btrfs
device. A reflink or snapshot could not transfer the guest Btrfs extents
across the LUKS, VM-image and physical-filesystem boundaries. Reflinks were
used only for disposable same-filesystem *tamper-test copies* of the signed
bundle. The source VM, earlier project VMs and their disks remained running
or untouched; all new QEMU work used host CPU affinity 4–5, `nice 10` and at
most two vCPUs.

## Authentication

The bundle contains exactly `keyed-home-20261027.send`,
`crypthome-header.backup` and `HOME-METADATA.txt`, all mode 0600. The home
header copy matched the earlier header-backup SHA-256. The signed manifest
recorded these payload digests:

| File | SHA-256 |
| --- | --- |
| `keyed-home-20261027.send` | `9c5a4b92114eda2c49ba24f6d829d041f0c0db47e33f7052c1f19b5cd5688db2` |
| `crypthome-header.backup` | `d8add1e5d9fbd446fdb5a3e989b57209fa1fcf8cec81b5ddc6aa605833a279e9` |
| `HOME-METADATA.txt` | `d620d7e8882eaf5f486dafec78dc72462542b230c36bcff44dfaa3f15130586d` |

The exact `SHA256SUMS` bytes, SHA-256
`37741d76d55b3cc0efe8e99333e01c313bbd6014bae37cc1c0040f0435610eb6`,
were signed with the existing dedicated Ed25519 **recovery** key. That key
is separate from Secure Boot and LUKS keys. The trusted public PEM's pinned
SHA-256 is
`4ebb3e37dc5ec1a0e506116825faf1cd0e938532cde940df21b528227c3d876c`.
The reviewed [`keyed-home-20261027.files`](../config/backup/keyed-home-20261027.files)
profile names the exact three payloads. The repository verifier checked the
signature before hashes and accepted the canonical bundle. A reflinked test
bundle with one changed stream byte was rejected with a stream SHA-256
mismatch. Replacing its manifest digest to match that corrupt stream was
rejected at the Ed25519 signature step. The canonical bundle passed again.

## Fresh encrypted restore

A separately booted, one-vCPU live ISO VM saw only a blank 1 GiB writable
destination disk and a read-only 9p view of the bundle. The ISO SHA-256 was
checked against the pinned media digest, and its SSH Ed25519 key was pinned
from the serial console. Before formatting, the live ISO ran the same
signature and exact-file verifier against the read-only bundle and got three
`OK` results. A fresh, different test key on live tmpfs formatted the blank
disk as LUKS2/Argon2id/AES-XTS and opened it; the source home key was never
given to this VM. The destination LUKS UUID was
`ce10ef9b-ede4-4038-b34a-5476e25df2a8`, and its new Btrfs UUID was
`1b7d3a9c-a27b-4298-951f-32b9fb1814a2`.

`btrfs receive` exited zero into an empty Btrfs top level. The received
subvolume was still read-only, had local UUID
`780643e8-ad8b-9e4a-98d5-84edff98c103`, and recorded Received UUID
`b7815332-16ef-ef4c-84e7-5f806941d846`, exactly the source snapshot
UUID. Mounted read-only, it retained `/home` mode 0711/root and the desktop
directory mode 0700/UID 1000, plus the `home_root_t`, `user_home_dir_t` and
`ssh_home_t` SELinux xattrs. `authorized_keys` remained mode 0600/UID 1000
and hashed to
`da1097cd4252c98c48aaf41786912a468870f0350ae74b8531c99fd7ec3000ae`.
The live VM synced, unmounted and closed its LUKS mapper, then reopened it
with the new key. The Received UUID, read-only property, file mode, SELinux
labels and hash all passed again after this cold remount. The mapper was
closed, the live tmpfs key was removed, and the restore VM powered off.

## Recovery boundary

This is a verified backup of the **new home snapshot and its LUKS header**,
not a current full-system backup. It omits the new root, root header, ESP,
signed UKI and both source unlock keys. The fresh restore tested recovery
from a Btrfs stream with a new key; it did not test applying the saved LUKS
header to a damaged original disk or booting a complete restored OS. The
snapshot was taken while home was idle; application-consistent backup of
open databases and multiuser sessions needs separate quiescence. The stream
is plaintext inside the host's encrypted backup filesystem; a mounted,
compromised host can read or replace it and can expose guest memory. The
signed manifest detects an unauthorised static bundle change under the
separately pinned recovery key, but the trusted host remains in the threat
model between verification and restore. For real hardware, retain the
recovery public-key fingerprint and unlock secrets on independent media and
test restoration without depending on this host.
