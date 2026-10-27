# Current physical ESP gate on a clean A/B VM · 2026-10-27 UTC

The strict ESP inventory and child-mount checks were rerun as the **complete
current** `verify-physical-esp-slot.py` gate in a booted Gentoo/OVMF guest.
This closes the historical positive-test gap left when those checks were
added after the earlier read-only ESP trial.

## Isolated inputs and boot

The stopped `qemu-run/ab-boot-20261026/gentoo-encrypted.qcow2` and its own-key
OVMF varstore were reflinked into a new owner-only runtime on the encrypted
host Btrfs filesystem. The 14.54 GiB qcow2 initially had no exclusive data
extents. Its source was not open by QEMU and passed `qemu-img check`. A pinned
Ed25519 guest host key was copied with its loopback SSH port changed to 2253.
The clone's varstore passed the exact PK, KEK and db certificate check before
boot. This rerun supplied no signing key to the guest.

The resource gate admitted **1 guest vCPU, 2 GiB RAM, host CPUs 10-11 and
nice 10**. A private trial LUKS key was submitted only through the clone's
serial socket. The SSH guest then reported `SecureBoot=1`, `SetupMode=0`,
SELinux `Enforcing`, `BootCurrent=0007`, BootOrder beginning `0007,0008`
and no `BootNext`. The pre-existing libvirt VM was left running.

The guest ESP was `/dev/vda1`, vfat on GPT partition 1 with PARTUUID
`e9fe5cac-0667-415b-8e9e-98098756b71a`. It contained exactly the three
direct-UKI files and two 32-byte entropy files permitted by the new gate:

| ESP path | SHA-256 or size |
| --- | --- |
| `EFI/Gentoo/A.efi`, `EFI/BOOT/BOOTX64.EFI` | `0092f01e47eded3e802bf7ce6d0159f7397b6c4adf40652411f19390c8750693` |
| `EFI/Gentoo/B.efi` | `f41709a92b3fd7e7279216ab3b85b6b1dc89c2248506c70c5a6ccf7d6b61ef49` |
| `loader/random-seed`, `loader/boot-secret-mixin` | 32 bytes each; contents not logged |

The installed gate and shared mount-isolation module had the same SHA-256 as
the host repository copies. The guest's FAT file and directory masks exposed
all ESP entries as root-only.

## Full gate and live rejection cases

Inside a private mount namespace, a labeled tmpfs supplied a synthetic
`/dev/disk/by-id/virtio-esp-part1` alias to `/dev/vda1`; the Virtio guest has
no natural by-id name. The ESP was remounted `ro` at both the VFS and
superblock layers. With the independently recorded PARTUUID, Boot#### IDs
and UKI hashes, the full gate reported:

```text
ESP/boot-entry gate passed: pinned A/B UKIs, strict ESP inventory, read-only GPT ESP, and UEFI entries agree
```

Two negative cases used only the disposable clone:

1. An empty `/boot/loader/addons` directory was created on the clone ESP.
   The gate rejected the unreviewed entry while the ESP was mounted read-only
   in the inspection namespace. The directory was removed afterward.
2. A tmpfs was mounted over `/boot/loader` only in the inspection namespace.
   The gate rejected `reviewed mount has a submount in this namespace` before
   accepting the ESP contents.

After both cases, the gate passed again with the clean inventory. `/boot`
was back to its original writable guest mount, the temporary addon directory
was absent, and BootCurrent/BootOrder remained unchanged. The VM shut down
normally with service exit status 0. `qemu-img check` found no errors in the
clone or stopped source, and the clone's varstore still passed the own-key
check. The source qcow2 modification time remained at its pretrial value;
the stopped clone had only 1.29 MiB of exclusive data extents.

This is a positive run of the current gate on real vfat and OVMF state, with
one namespace-local synthetic by-id alias. It does not establish a physical
firmware boot, a genuine hardware by-id path, or protection against a later
raw-device writer and update race.
