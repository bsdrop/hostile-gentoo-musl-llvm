# Physical verified-root EFI boot binding · 2026-10-27 UTC

The [earlier live service gate](physical-verity-live-boot-gate-20261027.md)
verified the running dm-verity and LUKS chain, own-key firmware variables,
strict SELinux, encrypted state and signed modules. It did not bind the
firmware's current boot entry to the ESP UKI being reviewed. This trial added
that read-only check to
[`verify-physical-verity-running-boot.py`](../scripts/verify-physical-verity-running-boot.py).

The new required independent inputs are the ESP GPT PARTUUID, its direct
`/dev/disk/by-id/` partition path, the expected `Boot####` ID and the exact
SHA-256 of `EFI/Gentoo/B.efi`. The gate requires one exclusively read-only
ESP mount with read-only VFS and superblock flags, a GPT EFI System Partition,
matching kernel partition geometry and PARTUUID alias, root-only UKI path
metadata and the pinned UKI digest. `efibootmgr -v` must report that
`BootCurrent` names an active entry in `BootOrder` with precisely that GPT
partition, geometry and `\EFI\Gentoo\B.efi` path; `BootNext` must be absent.
It checks the ESP and firmware state again after the root and state checks.
Duplicate or malformed boot state is rejected. The gate remains read-only.

## Disposable full boot

The stopped [service live-gate clone](physical-verity-live-boot-gate-20261027.md)
was reflinked to a new private encrypted-host-Btrfs clone: root raw disk,
GPT ESP raw disk and own-key OVMF varstore. Only the clone's ESP gained a
`B.efi` copy of the already signed physical service UKI, SHA-256
`905a34543982a5731eb13e7ed7f0d3b0e8b19b35c08a5c498fd55ad0ea2bb72f`.
Its test-only `/gate` directory held the open source checker and independently
pinned references. The final 15-file `SHA256SUMS` digest was
`884933fc26194f8f3cdd720066a86802b12cc3f8938049c51a981faa10893da2`;
the exact tested live verifier SHA-256 was
`4187cbc3e69dcbaec828bab404376b9a299ca90ad2f96ad566526650af65473f`.
The bundle list was checked on the stopped host clone and inside the guest.

The guest's first own-key boot used OVMF's automatically created NVMe option.
From a confined serial root session, `efibootmgr` created `Boot0004` targeting
the clone ESP's partition 1 and `\EFI\Gentoo\B.efi`; the guest then rebooted
normally. The final boot reported:

```text
BootCurrent: 0004
BootOrder: 0004,0000,0001,0002,0003
Boot0004* Gentoo physical B  HD(1,GPT,e1fe58c9-4732-4853-a083-894a9a2bf462,0x800,0x7f000)/\EFI\Gentoo\B.efi
```

The ESP was mounted at `/run/gateesp` with `ro,umask=0077` and the bundle
list digest matched inside the guest. The final, pinned checker returned exit
code `0`; its private sanitized JSON report SHA-256 was
`f183d690d5b98f21281b7d0e3b3ae54f264ce58101b6e8a6a7715eca7cf9b517`.
It reported the selected Boot ID, ESP PARTUUID and UKI SHA-256 alongside the
previously checked firmware anchors, dm-verity root hash, encrypted mounts,
strict SELinux, audit and 13 signed modules. The same pinned runner given
`0002` as the independent Boot ID returned exit code `1` with
`current UEFI boot ID is absent, duplicated or differs`. Unit cases also
reject a wrong UKI digest, inactive or duplicate entries, another EFI path,
another GPT ID, and changed partition geometry.

Both boots used two emulated NVMe disks, no guest NIC or Virtio storage,
2 guest vCPUs and 4 GiB RAM. The QEMU process was limited to host CPUs
10–11 with nice 10. The pre-existing server VM stayed running. Private
passphrases were read from local protected files by the serial automation;
none were put in QEMU arguments, the repository or the report. A temporary
printable LUKS keyslot was added only to the clone and removed after a clean
guest shutdown. The clone again had only slots 0–2, and its original binary
key still passed `cryptsetup open --test-passphrase`.

After shutdown, the stopped varstore passed the exact own-key certificate
gate; its SHA-256 was
`657d5a12459d16af63a64dcc78e412b560a45f5d64fd3f4f2ad2e526a9e916c2`.
A separately extracted ESP partition passed `fsck.fat -n`; the complete ESP
raw-disk SHA-256 was
`0eec1504f394b891d6cb0272493d752b27de163a68b0dd3f2b7dfde9c66758b2`.
The repository's 160 Python tests and `check-repo.py` passed.

## Remaining trust boundary

This proves that the postboot firmware variables, mounted ESP, selected path
and pinned file **agree at inspection time**. `BootCurrent` and the ESP can
be changed by sufficiently privileged code after firmware loads an image;
this is not a cryptographic record of the bytes executed earlier. A measured
boot with a verified TPM event log/quote, or an independently protected
immutable ESP generation, would strengthen that temporal claim. Secure Boot
did enforce the enrolled signer during the OVMF boot, and the signed UKI was
separately inspected before the trial.

The `/gate` transport is still a hash-pinned directory on a mutable ESP and
the extra directory makes this clone fail the strict production ESP inventory
gate. A production release needs the checker and references in a verified
root or independently protected recovery medium, complete root-content and
SELinux-policy audit, production key custody and state migration, physical
Intel/AMD/NVIDIA and device testing, and an A/B recovery transaction.
