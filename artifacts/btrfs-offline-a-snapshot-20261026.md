# Offline A snapshot and signed recovery boot · 2026-10-26 UTC

## Boundary

The encrypted Btrfs VM started on default A (Boot0007), PAMD5B, `@`; the
original B (Boot0008) was PAMD5D, `@trial`. A guarded BootNext booted B while
BootOrder kept A first. From B, `findmnt` showed only `@trial` and `@swap`
mounted from Btrfs: A's `@` was inactive. The new
[`snapshot-inactive-btrfs-a.sh`](../scripts/snapshot-inactive-btrfs-a.sh)
refused to run from active A. From B it checked firmware Secure Boot state,
enforcing SELinux, LUKS, current B and default A UEFI entries on the shared
ESP, no pending BootNext, and no A mount before opening the Btrfs top level.
The VM's own-key enrollment and signed UKI trust were established by the
separate Secure Boot and UKI verification path; this snapshot helper does
not inspect the db certificate itself.
It also rejected a second creation attempt with the same snapshot name.

The helper staged a read-only snapshot of inactive A under `@snapshots`,
checked its parent UUID and read-only property, and published it only after
those checks. A's UUID was `04389fbf-a3e3-244d-99d9-ac065b7f5ffb`;
the new snapshot had subvolume ID 262 and UUID
`c3037622-76fb-454b-9ffa-63c69be40655`. The clean A→B reboot meant
Portage and services were no longer writing to A when it was copied. The
snapshot includes A's `/usr`, Portage package database, world selection,
`/etc/portage` and its 14 plain AMDGPU firmware files. The ESP and `@swap`
are separate mounts and are not in this snapshot.

## Signed boot

An ordinary reboot returned to A. The existing
[`create-btrfs-root-slot.sh`](../scripts/create-btrfs-root-slot.sh) made
writable `@offline-probe` from the read-only source (ID 263, UUID
`8fb2d5a4-8a5f-fb4f-8dbd-b441c44cabed`). Its world and package-license
bytes matched the source; its fstab alone selected the new root, preserving
owner, mode and SELinux context. The host reflinked the pinned A UKI export,
changed only `rootflags=subvol=@offline-probe`, rebuilt the input manifest
and signed the new image with the project's own db key. Its SHA-256 was
`6b493d0fc1d03c6655d7812d714b5a39076033eecd7b3248af78a347ca414562`.
The original B image was separately preserved, hash-checked and verified
against the db certificate.

The guarded publisher temporarily put the new UKI in B; the secure A/B
verifier passed before BootNext. The one-shot boot entered Boot0008,
PAMD5B, encrypted `@offline-probe`, strict SELinux enforcing. Its full
secure verifier reported zero failures; audit lost/backlog were zero and
`ausearch -m AVC,USER_AVC -ts boot` found no matches. The exact-directory
firmware gate verified all 14 plain AMDGPU files against the signed module,
resolved config and pinned SHA-256 manifest. A marker written only in the
writable clone was absent after the next ordinary reboot to A. The source
snapshot had no marker and remained read-only.

The guarded publisher restored B's original exact SHA-256,
`43b83fd947ae326914841d251fdedfb87f1d7e02efcccc70a573e8edb081fc3e`.
A one-shot boot of the restored B entered PAMD5D and `@trial`, with the
full secure verifier reporting zero failures. Another ordinary reboot
returned to default A. A and the fallback retained SHA-256
`f6a7a709753e0b904920b04864b5eb4d7cb01aed5b65ab60eeff99e13f335646`.
BootOrder remained A first. All three QEMUs remained running with two
vCPUs, nice 10 and host affinity CPUs 4–5.

The disposable `@offline-probe` was deleted after checking its UUID and
clone-only marker. The read-only source was kept, with its UUID unchanged,
under `@snapshots/offline-a-pamd5b-firmware-20261026` for future recovery
experiments. It shares the same encrypted Btrfs device, so it is **not** an
off-device backup.

## Limit

This proves a cleanly shut down, inactive A root can be snapshotted, cloned,
selected by a matching signed UKI, and returned from without losing the
original B. It does not establish consistency for applications writing to
other subvolumes or external filesystems, automatic recovery after a hang,
physical keyboard/GPU/NIC behavior, anti-rollback, or recovery from loss of
the Btrfs device. A physical-host workflow must still quiesce or back up
each application's separate data explicitly.
