# Physical ESP and UEFI boot-entry gate · 2026-10-27

Added a read-only postcopy gate for a physical A/B UKI trial. It binds one
mounted vfat ESP to an independently named `/dev/disk/by-id/` partition and
PARTUUID alias, requires the GPT EFI System Partition type, and hashes the two
slot UKIs plus the known-good fallback. The mount must be read-only and the
files root-owned and root-only. It reads `efibootmgr -v` twice to require the
known slot as BootCurrent and first BootOrder entry, the candidate exactly once
later in BootOrder, both entries active and targeting the matching paths and
partition, and no pre-existing BootNext. It rechecks the mount and block
identity after reading the files and entries.

Synthetic UEFI-state tests accepted both the ordinary efibootmgr path and a
`File(...)` path. They rejected reversed or duplicate BootOrder, wrong
BootCurrent, disabled or missing candidate, pending BootNext, duplicate Boot
entry, wrong slot/partition number/PARTUUID, and a malformed `File(...)` path.
Mocked mount tests rejected `rw`, non-vfat and a different mounted block
partition. The real host's present `/boot` was observed as vfat on
`/dev/nvme0n1p1` with the expected GPT ESP type, but is mounted `rw` and has a
single Limine boot entry. The physical gate must refuse it; this is not an
own-key Gentoo A/B boot. That host-negative run changed no ESP, NVRAM or VM.

## Running Gentoo/OVMF trial

The running Btrfs/LUKS Gentoo VM (`qemu-run/btrfs-luks-trial-20261026/secure`,
host PID 3459779) provided a real vfat ESP, OVMF `efibootmgr -v` state,
and two own-key signed A/B UKIs. The guest was in enforcing SELinux, with
`BootCurrent=0007`, `BootOrder` beginning `0007,0008`, and no `BootNext`.
The ESP's GPT PARTUUID was
`dd909d0d-27e8-40cf-ab97-f13e107b40f0`; A, B, and fallback SHA-256 were
`f6a7a709753e0b904920b04864b5eb4d7cb01aed5b65ab60eeff99e13f335646`,
`43b83fd947ae326914841d251fdedfb87f1d7e02efcccc70a573e8edb081fc3e`,
and the A digest, respectively. The `Boot0007` and `Boot0008` device paths
both identified that partition and their respective UKIs.

The running guest mounts `/boot` writable, and its Virtio disk has no udev
`/dev/disk/by-id/` link. To exercise the **physical-mode verifier without
changing the running VM**, the trial used `unshare -m --propagation unchanged`,
a separate read-only bind mount of `/boot` at a temporary exact mountpoint,
and a tmpfs over `/dev/disk/by-id/` containing a single test symlink to
`/dev/vda1`. The tmpfs directory and symlink needed a `device_t` SELinux
label for `lsblk` to inspect them under enforcing policy. These mounts and
the synthetic alias existed only in the short-lived mount namespace. The
verifier received its Python source over pinned SSH standard input and
reported:

```text
ESP/boot-entry gate passed: pinned A/B UKIs, read-only GPT ESP, and UEFI entries agree
```

The same procedure with a deliberately wrong candidate SHA-256 failed on
the ESP's `B.efi` copy. A stacked read-only bind on `/boot` itself had
previously failed the exact single-mount check; a new mountpoint was needed.
After the checks, the VM's `/boot` remained `rw`, the test alias and mountpoint
were absent, `BootCurrent`/`BootOrder` were unchanged, and all five existing
VM processes remained live. The QEMU process was already pinned to host CPUs
4–5. This is a **real VM ESP and UEFI positive run**, with one synthetic
device-name alias. It does not establish a physical firmware boot or validate
a genuine hardware `/dev/disk/by-id/` path.

The [later mount-isolation gate](mount-isolation-gate-20261027.md) rejects
this read-only bind because the same ESP is still mounted writable at
`/boot`. The historical pass demonstrates the A/B hash and UEFI entry
checks; it is not a positive run under the current production policy.
The [geometry follow-up](physical-esp-geometry-20261027.md) additionally
checks both `HD(...)` LBA fields and rejects duplicate visible PARTUUIDs.
A [later stopped-image clone](read-only-esp-full-gate-20261027.md) passed the
then-current gate after its ESP was genuinely remounted read-only, and rejected
both a wrong B hash and a read-only bind over the writable ESP. The later
[inventory follow-up](physical-esp-inventory-gate-20261027.md) added checks
that this historical pass did not exercise.

The gate limits a common split identity: a correctly signed UKI can be copied
to one ESP while firmware boots a similarly named file from another. It still
cannot prove firmware behavior, exclude firmware boot-option recovery, or
make an ESP/root update atomic. Its inputs and digest pins must be reviewed
and held outside the candidate ESP and root. UEFI defines BootCurrent,
BootOrder and one-shot BootNext in its
[Boot Manager specification](https://uefi.org/specs/UEFI/2.10/03_Boot_Manager.html).
