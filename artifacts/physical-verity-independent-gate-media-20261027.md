# Physical verified-root gate on separate read-only media · 2026-10-27 UTC

The [EFI binding trial](physical-verity-efi-boot-binding-20261027.md)
executed its postboot checker from a hash-pinned but mutable `/gate` directory
on the ESP. This follow-up tested an independent, read-only ISO transport for
the same exact checker and reference bundle. It did not change or re-sign the
verified ext4 root or physical service UKI.

## Media and cloned boot inputs

The final 15-file bundle retained its independently recorded `SHA256SUMS`
digest `884933fc26194f8f3cdd720066a86802b12cc3f8938049c51a981faa10893da2`
and live verifier SHA-256
`4187cbc3e69dcbaec828bab404376b9a299ca90ad2f96ad566526650af65473f`.
The first ISO used `xorriso -as mkisofs -R -J -iso-level 3` and preserved the
host user's UID 1000. Although its complete digest
`046a8a2d978c30956fb193c1fd447539026b5b233b0b566be755e1294ef36f47`
and internal file list matched, the live gate correctly rejected its manifest
with `manifest is unsafe or oversized`: the candidate reader requires root
ownership. The corrected 497,664-byte ISO used **`-r`** to normalize Rock
Ridge ownership and mode, and had full SHA-256
`9ca54a6f88f7681ce4038de14b43c2f9e9ee34bef6848d41e2e35e13e8bff976`.
`xorriso` reported the manifest as owner 0, group 0, mode 0444; the guest
later observed `0:0:444:1` for the same file. The source files, internal
checksums and verifier bytes were unchanged between the ISOs.

The stopped [EFI trial clone](physical-verity-efi-boot-binding-20261027.md)
was reflinked into another private encrypted-host-Btrfs root, GPT ESP and
OVMF varstore. Only this new ESP clone was cleaned: `/gate` and three old,
unneeded VM EFI files were removed. Its complete remaining file inventory
was `EFI/Gentoo/B.efi`, `EFI/BOOT/BOOTX64.EFI`,
`loader/random-seed` and `loader/boot-secret-mixin`. Both EFI files retained
the independently pinned signed service UKI SHA-256
`905a34543982a5731eb13e7ed7f0d3b0e8b19b35c08a5c498fd55ad0ea2bb72f`.
The cloned OVMF variable store kept the existing active `Boot0004` entry for
`\EFI\Gentoo\B.efi` on ESP PARTUUID
`e1fe58c9-4732-4853-a083-894a9a2bf462`.

## Guest observations

QEMU presented the cloned root and ESP as NVMe, and the ISO as a read-only
CD-ROM. It used no guest NIC or Virtio storage, 2 guest vCPUs and 4 GiB RAM;
the host QEMU process was limited to CPUs 10–11 and nice 10. The pre-existing
server VM remained running. The own-key OVMF boot reached encrypted-root
unlock, OpenRC login and a confined `sysadm_t` serial administrator.
`BootCurrent=0004` still selected the pinned GPT B UKI and strict SELinux
was Enforcing.

Before opening the ISO, the administrator used `blockdev` and the
`sha256sum` executable in the dm-verity-backed root to check that `/dev/sr0`
was block read-only, exactly 497,664 bytes and matched the **host-retained**
full ISO SHA-256. A deliberately wrong expected digest returned exit code 1.
The ISO was then mounted `ro,nosuid,nodev,noexec`; the ESP was separately
mounted `ro,umask=0077`. The internal 15-file `SHA256SUMS` check returned 0,
and the manifest's root ownership was confirmed. Running the live checker
from the ISO with independent Boot ID `0004` returned exit code 0 and the
same sanitized JSON SHA-256 as the earlier trial:
`f183d690d5b98f21281b7d0e3b3ae54f264ce58101b6e8a6a7715eca7cf9b517`.
The same runner with Boot ID `0002` returned 1 and
`current UEFI boot ID is absent, duplicated or differs`. The ESP had no
`/gate` directory.

A separate ISO copy had exactly one manifest data byte changed without
altering its length. Its full digest became
`841f89a629a5504eb6b17ad2c3c009912e5ae7a189d0a8da3403d2a7c6b797c4`.
After the guest unmounted the good ISO, QMP replaced the CD-ROM medium with
this corrupted copy. `/dev/sr0` remained block read-only, but the guest's
comparison against the original independent digest returned 1. The checker
on the corrupt medium was **not executed**. QMP restored the good ISO; its
digest check returned 0, `BootCurrent` remained `0004`, SELinux remained
Enforcing and `/gate` remained absent from the ESP.

The guest unmounted the ESP and shut down normally. The temporary printable
LUKS keyslot used only for serial input was removed from the stopped clone;
slots 0–2 and the original binary key still worked. No secret was placed in
QEMU arguments, the repository or this record. The stopped varstore passed
the exact public own-key certificate gate, with SHA-256
`a81099bcd91aa65c1312bcc9e403be01dd7a5668d680dbb48da70426ed9ac637`.
An extracted ESP partition passed `fsck.fat -n` with 9 filesystem entries;
the complete ESP raw-disk SHA-256 was
`c764370451baf253dbcc2d203c2a82bd6b5d7632cda00f2635f79bd7d842edd1`.

## Trust boundary

The independent full-media pin was entered from the host into a shell already
running on the verified root; it was **not read from the ISO itself**. The
guest CD-ROM was read-only, and the checker and its references no longer came
from the mutable ESP. This is a manual VM trust-bootstrap trial, not a
production recovery workflow. The verified root does not yet contain a
reviewed preflight command or the live checker, and an authorized host/QMP
actor can replace the virtual CD-ROM between observations. A physical
implementation needs a trusted preflight in the sealed root or a separately
authenticated recovery environment, an independent media digest/identity,
and an explicit policy for media changes during inspection.

This ESP still has only service B and its fallback; it has no independent
signed A, so it does not satisfy the strict A/B ESP inventory or rollback
gate. Full root-content and SELinux-policy audit, production key custody,
real-hardware Intel/AMD/NVIDIA testing, state migration and automatic
physical A/B recovery remain open.
