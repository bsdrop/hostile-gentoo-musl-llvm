# A/B UEFI selection guard · 2026-10-28 UTC

`uki-abctl.sh` already required signed A/B UKI hashes, own-key Secure Boot,
SELinux Enforcing, an active LUKS root and the selected ESP PARTUUID before
changing UEFI BootNext or BootOrder. Its old entry parser could accept a
duplicated Boot#### record when one copy had the expected path, and it did
not bind that path to the ESP partition's number and LBA extent. A one-shot
trial also allowed the removable fallback UKI to contain the candidate.

The helper now rejects duplicate Boot#### lines and entries with multiple
`HD(...)` device paths. It checks that the ESP PARTUUID appears on exactly
one visible sysfs partition and belongs to the mounted ESP's major:minor
device. It derives the partition number and logical LBA range from sysfs,
then requires both boot entries to use that exact GPT geometry. Before a
one-shot trial it requires `EFI/BOOT/BOOTX64.EFI` to hash to the known-good
slot. Rollback remains permitted if the fallback is wrong, so changing the
default back to the known slot is not blocked by that condition.

Six isolated behavior tests passed for the entry parser, duplicate GUID
inventory, altered partition geometry and fallback policy. The geometry
conversion also succeeded against this host's real NVMe ESP sysfs data in
a read-only check; no UEFI variable or ESP file was changed in this run.
The complete 174-test Python suite and repository static checks passed.

This helper still applies only to the earlier ordinary encrypted-root A/B
trial. The physical dm-verity service has one B slot and needs a separate
two-manifest A/B rollout with live verity checks, state migration and tested
rollback. Firmware can also fail a UEFI variable write despite a successful
preflight; the helper reads each changed variable back and fails if it does
not persist.
