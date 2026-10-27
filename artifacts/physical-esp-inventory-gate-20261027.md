# Physical ESP inventory and mount-cover gate · 2026-10-27 UTC

The physical A/B ESP verifier previously checked the hashes of A, B and the
fallback UKI, but did not enumerate other files on the ESP. That left the
reviewed direct-UKI profile unable to reject extra EFI loaders or the
companion files that `systemd-stub` may collect from a UKI-adjacent
`*.efi.extra.d` directory or from `/loader`. The shared read-only mount check
also rejected aliases of the selected filesystem, but did not reject another
filesystem mounted beneath the inspected ESP or root. The
[upstream stub documentation](https://www.freedesktop.org/software/systemd/man/latest/sd-stub.html#Companion-Files)
describes these companion inputs.

The physical gate now requires only three root-owned, root-only EFI files:
`EFI/Gentoo/A.efi`, `EFI/Gentoo/B.efi` and
`EFI/BOOT/BOOTX64.EFI`. It permits only two optional 32-byte entropy files,
`loader/random-seed` and `loader/boot-secret-mixin`. Every directory and
file must have the expected type, owner and restrictive mode; no extra path
is accepted. The inventory is checked before hashing and again after the
mount and firmware state are rechecked. The shared mount-isolation helper
now rejects child mounts of any filesystem in the caller's mount namespace.

The stopped host-audited A/B trial ESP was mounted through a read-only
UDisks loop with owner-only FAT masks. Its four EFI files included a historical
`EFI/Gentoo/Restored.efi`, alongside the A/B and fallback images. The new
inventory check rejected it with `unexpected ESP entry in
.../EFI/Gentoo`. That trial ESP is not an acceptable clean physical A/B ESP
under the new profile. Its two entropy files were each 32 bytes; their
contents were not printed. The loop mount was removed after inspection.

Unit tests accept a minimal owner-only A/B tree and reject a fourth loader,
UKI-adjacent companion directory, global addon or credential directory,
wrong seed size, world-readable seed and symlink. A mount-table test rejects
a child tmpfs beneath a read-only reviewed filesystem while allowing an
unrelated similarly named mountpoint. The previous read-only ESP VM pass
predates these new conditions. A later
[clean A/B VM rerun](physical-esp-current-gate-vm-boot-20261027.md) passed the
current full gate and its two live negative cases; real target hardware still
needs the same validation.

This check narrows the ESP content accepted **at inspection time**. It cannot
freeze a raw block device, prevent later firmware writes to the entropy files,
or make the root and ESP publication atomic. The independently pinned UKI
digests and physical boot-state checks remain necessary.
