# Staged Btrfs root-slot creation · 2026-10-26 UTC

## Boundary

The encrypted Btrfs VM was running the default A root `@`, PAMD5B, with
Secure Boot and strict SELinux enforcing. BootCurrent was 0007, BootOrder
began with 0007, and no BootNext was pending. The existing B root `@trial`
and both signed UKIs were left untouched. All three QEMU processes stayed
running with two vCPUs, host affinity CPUs 4–5 and nice 10; no physical disk
or motherboard UEFI variables were changed.

The source was the already read-only
`@snapshots/pre-rx9060xt-firmware-a` snapshot (ID 261, UUID
`0d26c05c-48e6-a843-ad24-6973ef52b4a4`). It predates A's firmware
install. The new [`create-btrfs-root-slot.sh`](../scripts/create-btrfs-root-slot.sh)
accepts only `@snapshots/NAME` as a read-only source and a new direct
top-level `@NAME` target. It requires the unlocked `cryptroot` A mount,
separate `@swap`, mounted ESP, Secure Boot, enforcing SELinux and a default A
boot without BootNext. It rejects an existing target, `@swap`, path traversal
and a mutable source snapshot.

The helper snapshots to a temporary top-level name, verifies it is writable,
changes only the single Btrfs `/` entry in its `/etc/fstab` from `subvol=@`
to the requested target, checks that fstab ownership, mode and SELinux xattr
are unchanged, then renames the staged subvolume into place and syncs the
filesystem. A failed pre-publication check deletes the temporary subvolume.
It does **not** sign or publish a matching UKI, set BootNext, or alter the ESP.

## VM evidence

`@recovery-probe` was created as subvolume ID 262, UUID
`b493447f-5b58-5049-8e54-235e7dfbc774`, with the source snapshot UUID as
its parent. It was writable; the source remained read-only. The source's
fstab still selected `subvol=@`, while the target selected
`subvol=@recovery-probe`. Both fstab files had the same root ownership,
0644 mode and `etc_t` label. The old A snapshot lacked the later firmware
package, while both current A and B kept their separate installed package
records. No `.root-slot-next.*` staging subvolume remained.

Repeating the command for the same target refused to overwrite it. A separate
read-only test source with an invalid `subvol=@trial` root entry made the
helper stop before publication: its temporary subvolume ID 264 was deleted,
and no `@invalid-probe` target appeared. The disposable test subvolumes were
then deleted after checking their identity and expected state; the original A, B and
read-only source snapshot remained. The final running root was still A.
After making scratch unmount an explicit success condition, the final helper
revision created a second disposable slot, `@recovery-probe2` (ID 265, UUID
`192296ef-66b0-9745-8d22-d4ea5f299890`). The helper had unmounted its
temporary top-level view before returning success. The slot's fstab selected
`@recovery-probe2`; the slot was then deleted after ID/UUID checks.

## Limits

The probe slot had no signed UKI selecting it and was never booted. A root
slot is one part of a physical update; the matching signed UKI, module tree,
firmware, ESP transaction, application data and recovery path still need
their own checks. The source snapshot was made online earlier, so its
read-only state does not establish application consistency. Btrfs
[documents](https://btrfs.readthedocs.io/en/latest/Subvolumes.html) that a
snapshot is writable by default unless requested read-only, that nested
subvolumes are not captured recursively, and that snapshots sharing data
extents are not independent backups.
