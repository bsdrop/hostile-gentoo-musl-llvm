# Own-key UKI A/B on the encrypted Btrfs VM · 2026-10-26 UTC

## Scope

The already running disposable [Btrfs/LUKS2 guest](btrfs-luks-uki-20261026.md)
remained the test target. Its QEMU process stayed up; only the guest rebooted.
The other plain and ext4 encrypted QEMUs were not stopped. All three remained
affined to host CPUs 4–5 with nice 10. The physical host's firmware and disks
were not modified.

This run tests **UKI selection mechanics on a Btrfs root**. Slot B was signed
again from the exact same checked PAMD5B kernel, initramfs, command line,
OS-release, and release string as A. The PE signatures have distinct signing
times and whole-file SHA-256 hashes. This is not a cross-version kernel update
or a userspace rollback test.

## Fix and preparation

`findmnt -no SOURCE /` reports `/dev/mapper/cryptroot[/@]` for the mounted
Btrfs root. [`uki-abctl.sh`](../scripts/uki-abctl.sh) and
[`publish-uki-slot.sh`](../scripts/publish-uki-slot.sh) previously compared
that entire string to `/dev/mapper/cryptroot`, so each rejected this valid
root. Both now strip only the bracketed subvolume suffix before comparing the
underlying device. In the live Btrfs guest, the revised tools passed this
gate and reached their next expected checks. The publication helper was not
used to replace an actual slot in this trial.

The host signer ran [`build-exported-uki.sh`](../scripts/build-exported-uki.sh)
with `--root-fs btrfs` against the private, hash-checked export. Its embedded
bzImage config and Btrfs command line matched the reviewed inputs; `sbverify`
and byte comparisons of the signed PE sections passed. The original signed
UKI was copied to `EFI/Gentoo/A.efi`, the newly signed UKI to
`EFI/Gentoo/B.efi`, and the original removable fallback was preserved. The
exact files on the ESP were:

| File | SHA-256 |
| --- | --- |
| A and removable fallback | `f6a7a709753e0b904920b04864b5eb4d7cb01aed5b65ab60eeff99e13f335646` |
| B | `ac5ce894256b0991924bacc5f94900a8ff12e8c989e837dbf3b68cc419ee2b21` |

The new Boot0007 and Boot0008 entries point to the same ESP PARTUUID
`dd909d0d-27e8-40cf-ab97-f13e107b40f0` and the respective A/B paths.
The existing Boot0002 removable-disk entry and fallback remained available.

## Boot sequence and checks

1. Set BootOrder to A, B, then the existing removable entry. Rebooted and
   unlocked LUKS through the private serial helper. `BootCurrent=0007`;
   `verify-secure-guest.sh --ab` and `verify-guest.sh --hardware-candidate`
   both reported zero failures.
2. From A, `uki-abctl.sh trial A 0007 0008 ...` set `BootNext=0008` while
   keeping A first in BootOrder. Rebooted and unlocked. `BootCurrent=0008`;
   BootNext was consumed; A remained first in BootOrder; both verifiers again
   reported zero failures. The 8 GiB encrypted Btrfs swapfile was active.
3. From B, `uki-abctl.sh promote` placed B first, then `rollback` restored A
   first and cleared pending BootNext. Rebooted and unlocked. `BootCurrent=0007`
   with A first in BootOrder. Both verifiers reported zero failures, SELinux
   was enforcing, kernel taint was 0, and encrypted swap was active.

The read-only source and host signing keys remained outside the guest root.
The A/B test did not snapshot mutable userspace, change the kernel payload,
prove automatic recovery after a hang, or enforce anti-rollback. A real
cross-version update on Btrfs needs versioned module trees and a separately
checked userspace snapshot/restore policy; changing BootOrder alone restores
only the signed boot payload.

A [later root-slot trial](btrfs-root-slot-20261026.md) kept A on `@`, signed
B for a separate `@trial` Btrfs root, and verified that writes made in B were
absent after a normal return to A.
