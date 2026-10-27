# Independently keyed full-system recovery trial · 2026-10-27 UTC

## Current-generation backup

The separately keyed VM was running with own-key Secure Boot and strict
SELinux Enforcing. Home was closed and package operations were idle. Its root
`@` was snapshotted read-only at `@snapshots/keyed-root-20261027` (snapshot
UUID `874bf350-7423-604f-9469-db1ac3d796b7`). `btrfs send --proto 1`
transferred the 20,188,620,973-byte stream to the host's encrypted NVMe
Btrfs, a different physical device from the VM images on encrypted external
Btrfs. The stream SHA-256 is
`78034df5eb4edf80610eaa6d1db3953518a5aee6e6756b4484f02e986571c143`.
The source home mapper was still closed and its closed-state verifier passed
after the send.

The root bundle includes the freshly dumped matching LUKS2 header, the
existing signed `BOOTX64.EFI`, own PK/KEK/db public certificates, owner GUID,
and signed metadata identifying the source UUIDs and pairing the earlier
[independently signed home bundle](btrfs-keyed-home-recovery-20261027.md).
The root header SHA-256 is
`50a10253d70e2d00adaaf43b6d3e75f8da6aa5649ecdbedd6f305c3ea7d3abff`;
the source UKI SHA-256 is
`a98f2be7c4d757222caad012a476c7f4473c72dd0b08eab43cc0e18368bf9093`.
The root `SHA256SUMS` digest is
`7db87f6d747e95012753fdfd3387abfb48f04306c31482b77ff2882b39e43f59`.
It was signed with the dedicated Ed25519 recovery key; the reviewed
[`keyed-root-20261027.files`](../config/backup/keyed-root-20261027.files)
profile lists its eight payloads. Both bundles exclude private Secure Boot
keys and unlock secrets. The root stream excludes the separately encrypted
home, swap subvolume contents, and ESP filesystem.

The repository verifier authenticated the canonical root bundle's exact
directory, signature, and all eight hashes. An extra file in a reflinked
test bundle was rejected, and a modified manifest failed Ed25519 signature
verification. The signed root metadata names the exact home manifest digest
`37741d76d55b3cc0efe8e99333e01c313bbd6014bae37cc1c0040f0435610eb6`;
the independently authenticated home bundle matched it.

## Fresh recovery target

The live ISO was checked against its pinned SHA-256 before use. Its SSH host
key was pinned from serial output. The VM has only two vCPUs, host affinity
4–5, and `nice 10`. Read-only 9p shares exposed the root and home bundles;
the destinations were a blank 64 GiB root image, a same-filesystem reflink
of the **stopped** independently restored home image, and a blank 256 MiB
ESP image. This reflink shares extents of the stopped home image on the
external host Btrfs. It does not cross into either guest LUKS/Btrfs
filesystem.

The fresh root uses a new key, distinct from the separately restored home
key. The root LUKS2 UUID is `0b815f10-fb9b-422e-bdd2-e44b13e1dcd8` and
the new root Btrfs UUID is `e228f74e-b2d2-4f92-9458-0e801fb141b2`.
The new root header backup is stored outside the repository with SHA-256
`374e090285b34832e129781431426d44a8719ba30140e62291ea6903853746b9`.
The helper authenticated both signed bundles before formatting, received
the root stream, verified its source `Received UUID`, and created a writable
root `@` from that still read-only received snapshot.

The first helper invocation received the full stream, verified its read-only
`Received UUID`, created a writable root `@`, `@swap`, `@snapshots`, and a
writable home `@home`, then stopped while formatting the new ESP: the FAT
label `RESTORED_ESP` exceeded the 11-character limit. No root or home data
was discarded. The helper now uses `RECOVERESP` and has a guarded
`--resume-after-esp` path requiring the exact new LUKS/Btrfs UUIDs, the
received snapshot UUID and read-only state, existing subvolumes, the still
blank ESP partition, and another authentication of both signed bundles
before proceeding. This recovery used that path rather than reformatting or
receiving the 20 GB root again. The second authentication passed all eight
root and three home payloads; the ESP FAT UUID became `7C87-8786`.

## Newly signed recovery boot

The restored root's `/etc/fstab` and Portage world file matched the signed
source metadata before UUID substitution. Its root `/home` placeholder was
empty and mode 0711. The helper installed an isolated 8 GiB Btrfs swapfile,
set the distinct root/home UUIDs in fstab, made fresh SSH host keys and a
machine ID, and removed the copied source initramfs. The SSH Ed25519 host-key
fingerprint is `SHA256:SqhcLMDJJzGmx6JUgf1iGamBQ3KKbAq8THwuHC17wsg`.

The pinned live ISO rebuilt the PAMD5B strict initramfs for the new root,
checked its crypt/Btrfs/SELinux hooks and sensitive-file inventory, and
verified the `/home`, swapfile and snapshot-holder SELinux labels. The host
authenticated all six exported UKI inputs, checked the embedded kernel
config and reviewed command-line template, then signed a new UKI with its
own db key. The signed and installed `BOOTX64.EFI` both hash to
`c560c0516c0aed50dbf78f199036d34f67182aa845067ce58bda4ffcb416d087`.
The host verified the fresh OVMF varstore contains exactly the trial PK,
KEK and db certificates, no Microsoft trust entry, and Secure Boot enabled.
The live ISO unmounted both recovered disks and closed both LUKS mappings
before shutdown.

The **cold boot from the recovered disks** reached OpenRC and SSH under that
newly signed UKI. Firmware reported `SecureBoot=1`, `SetupMode=0`; SELinux
was `strict` and `Enforcing`. `/` mounted as `cryptroot[/@]` with root LUKS
UUID `0b815f10-fb9b-422e-bdd2-e44b13e1dcd8` and Btrfs UUID
`e228f74e-b2d2-4f92-9458-0e801fb141b2`. The signed kernel command line
carried these UUIDs and no home UUID. The 8 GiB encrypted swapfile was
active, while the separate home mapper was closed. The locked-home verifier
and default-deny VM nftables check passed. All 13 installed AMD/R8169
candidate modules matched the exact path allowlist and had PKCS#7 signatures
verified against the PAMD5B build certificate, SHA-256
`cc10e31d3616550bdb2f1027769705773f57ba8920e2d359759216d215306725`;
no module was loaded. The older generic 12-module VM verifier is for another
kernel profile and does not describe this 13-module candidate.

The independently restored home key was supplied only in a mode-0600 file
on `/run` tmpfs. `gentooshit-homectl` opened the home LUKS2 mapper, mounted
`@home`, checked the recorded filesystem UUID and strict SELinux labels,
and deleted the temporary key file. The unlocked-home verifier passed;
`authorized_keys` retained SHA-256
`da1097cd4252c98c48aaf41786912a468870f0350ae74b8531c99fd7ec3000ae`,
mode 0600, UID/GID 1000 and `user_u:object_r:ssh_home_t`. Home was then
closed and the locked-home verifier passed again. The original separately
keyed VM remained running with home locked, as did the earlier project VMs.
The recovery and original VMs each had two vCPUs, host affinity 4–5 and
`nice 10`; none was stopped to run this trial.

## Paired-verifier follow-up

After the cold boot, [`verify-recovery-pair.py`](../scripts/verify-recovery-pair.py)
made the root/home generation check independently runnable. It authenticates
both bundles with pinned Ed25519 trust, exact file profiles and complete
payload hashes. It then checks that the root metadata bytes still match
their authenticated manifest digest and that the signed pairing field equals
the authenticated home manifest digest. The original recovery helper had
performed these checks inline; its current version calls the standalone
verifier before formatting and on a guarded resume.

The new verifier passed against the actual eight-payload root bundle and
three-payload home bundle, reporting the paired home manifest SHA-256
`37741d76d55b3cc0efe8e99333e01c313bbd6014bae37cc1c0040f0435610eb6`.
Small signed test bundles showed that two individually valid but mismatched
generations, a duplicate pairing line and an unlisted file are rejected.
This follow-up is a read-only verification of the same backup bytes; it did
not repeat the destructive 20 GB restore.

## Scope of the evidence

The root snapshot is filesystem-consistent at the Btrfs snapshot point, but
the source OS was running. Home was closed and separately snapshotted earlier;
these two snapshots are paired for this trial, not a single atomic snapshot
across both LUKS containers. Applications with databases or cross-filesystem
transactions need their own quiescence and recovery test. The signed
manifests authenticate static bundle bytes under an independently pinned
recovery key. The host can still alter a file between verification and a
later read, and a compromised host can inspect the running guest. The backup
disk and bundle are encrypted at rest by the host's outer LUKS container;
neither snapshot stream is individually encrypted. This VM trial does not
establish physical-host boot, GPU, or damaged-disk recovery.
