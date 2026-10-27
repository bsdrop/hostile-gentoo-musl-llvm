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
own-key Gentoo A/B boot. No ESP, NVRAM or VM was changed.

The gate limits a common split identity: a correctly signed UKI can be copied
to one ESP while firmware boots a similarly named file from another. It still
cannot prove firmware behavior, exclude firmware boot-option recovery, or
make an ESP/root update atomic. Its inputs and digest pins must be reviewed
and held outside the candidate ESP and root. UEFI defines BootCurrent,
BootOrder and one-shot BootNext in its
[Boot Manager specification](https://uefi.org/specs/UEFI/2.10/03_Boot_Manager.html).
