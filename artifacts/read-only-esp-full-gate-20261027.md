# Full A/B ESP gate on a read-only vfat superblock · 2026-10-27

The then-current production `verify-physical-esp-slot.py` gate passed against a
genuinely read-only ESP in a separate Gentoo/OVMF VM. This addresses the
earlier [read-only bind rejection](mount-isolation-gate-20261027.md): the
filesystem superblock itself, as well as the VFS mount, was `ro` throughout
the positive run. A later
[inventory follow-up](physical-esp-inventory-gate-20261027.md) added strict
ESP file enumeration and rejection of child mounts from other filesystems;
this historical VM run did not exercise those new checks.

## Stopped source and boot evidence

The source was the **stopped** own-key A/B VM at
`qemu-run/ab-boot-20261026/gentoo-encrypted.qcow2`. It was not open by QEMU,
and `qemu-img check` found no errors. `cp -a --reflink=always` copied that
disk and its separate OVMF varstore into ignored private trial storage. The
clone was the only new VM; the five pre-existing QEMU processes stayed up.
The resource gate admitted two guest vCPUs and 2 GiB RAM on host CPUs 4–5
with nice level 10. The cloned varstore passed the exact local PK, KEK and
db certificate gate before boot. The encrypted guest booted after the
private test LUKS key was submitted over its serial socket; its previously
pinned SSH host-key fingerprint matched the stopped source clone.

The guest reported SELinux `Enforcing`, a LUKS2 `cryptroot` under `/`,
`SecureBoot=1`, `SetupMode=0`, `BootCurrent=0007`, BootOrder beginning
`0007,0008`, and no BootNext. The GPT ESP was `/dev/vda1`, partition 1,
PARTUUID `e9fe5cac-0667-415b-8e9e-98098756b71a`. Independently retained
slot hashes were:

| ESP file | SHA-256 |
| --- | --- |
| `EFI/Gentoo/A.efi` and `EFI/BOOT/BOOTX64.EFI` | `0092f01e47eded3e802bf7ce6d0159f7397b6c4adf40652411f19390c8750693` |
| `EFI/Gentoo/B.efi` | `f41709a92b3fd7e7279216ab3b85b6b1dc89c2248506c70c5a6ccf7d6b61ef49` |

These pins came from the [earlier stopped source record](uki-ab-trial-20261026.md),
outside the candidate ESP. The test did not copy signing keys into the
guest. Because this Virtio disk has no natural `/dev/disk/by-id/` alias, a
private mount namespace overlaid that directory with a labeled tmpfs and
one alias to `/dev/vda1`. The synthetic name was confined to the trial and
is not evidence for a physical disk's stable by-id name.

## Full gate and rejection cases

Inside the disposable clone, `/boot` was remounted directly with
`mount -o remount,ro /boot`; it was **not** bind-mounted for the positive
run. `findmnt` reported `/boot /dev/vda1 vfat /`, VFS `ro,...` and
superblock `ro,fmask=0077,dmask=0077,...`. There was only one mount of that
vfat filesystem in the verifier's namespace. The updated gate checked the
GPT ESP type, unique PARTUUID, UEFI `HD(...)` partition number/start/size,
BootCurrent and BootOrder, no BootNext, the root-only file permissions, and
all three pinned A/B/fallback hashes. It returned:

```text
ESP/boot-entry gate passed: pinned A/B UKIs, read-only GPT ESP, and UEFI entries agree
```

On the same genuinely read-only mount, supplying an all-zero B SHA-256 was
rejected at `/boot/EFI/Gentoo/B.efi`. After restoring `/boot` to `rw`, a
private-namespace bind was made read-only while the source ESP superblock
remained `rw`. The full gate rejected that case with `filesystem has another
mount in this namespace`; the two `findmnt` flag layers showed the bind's
VFS `ro` and its superblock `rw`. No ESP bytes or UEFI boot entries were
changed for these negative runs.

`/boot` was restored to its original `rw` state, namespace mounts and public
temporary verifier files were removed, and **only the disposable clone** was
shut down cleanly. `qemu-img check` found no errors in either the clone or
the stopped source. The source qcow2 modification time was unchanged, the
cloned varstore still passed the exact own-key trust gate, and all five
pre-existing QEMU processes remained running.

This was a full pass of the then-current production-mode verifier with a real read-only vfat
superblock and real OVMF A/B entries. The VM had already booted from this
ESP before it was remounted read-only; its root user and hypervisor were
trusted during inspection. A real physical acceptance run still needs a
trusted known A environment, a genuine stable by-id partition path, custody
of production signing keys, and validation on target firmware and hardware.
The present gate requires `BootCurrent` to name known A, so a separately
booted rescue environment would need its own reviewed boot-identity mode;
this trial does not claim an independent rescue boot.
