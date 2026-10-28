# Own-key UKI + LUKS2 + Btrfs root trial · 2026-10-26 UTC

## Isolated inputs and disk layout

This disposable trial used the **powered-off** PAMD4 qcow2 backup as a
read-only source. The existing plain PAMD4 VM and encrypted ext4 A/B VM stayed
running. The new migration and secure-boot QEMUs each had two vCPUs, nice 10,
and host affinity CPUs 4–5, shared with the other Gentoo VMs. No physical
disk or firmware variable store was changed.

[`migrate-to-luks.sh`](../scripts/migrate-to-luks.sh) now accepts the explicit
`--root-fs btrfs` target. A preflight confirmed read-only `/dev/vda`, writable
new `/dev/vdb`, a clean ext4 source, the private tmpfs LUKS key, required
Btrfs tools, and the reviewed swap service before `--wipe`. The new 60 GiB
disk has a 1 GiB vfat ESP and a LUKS2 partition using AES-256-XTS and
Argon2id with 1 GiB memory and two lanes. Within the unlocked mapping:

| Subvolume | Purpose | Mounted path |
| --- | --- | --- |
| `@` | Compressed root | `/` |
| `@swap` | Separate NOCOW, preallocated 8 GiB swapfile | `/var/lib/gentooshit-swap` |
| `@snapshots` | Root-only snapshot holder | Mounted only for recovery/admin work |

The root uses `compress=zstd:3` and the signed command line binds
`rootfstype=btrfs rootflags=subvol=@` to the LUKS and filesystem UUIDs. The
swapfile lives outside `@` so a root snapshot need not include active swap
extents. Btrfs requires preallocated NOCOW swapfiles and refuses snapshots of
a subvolume containing active swap; see the
[Btrfs swapfile documentation](https://btrfs.readthedocs.io/en/latest/btrfs-man5.html).

## Kernel, UKI, and key custody

The target received the versioned PAMD5B source/build tree, image, config,
module tree, and public module-signing certificate from the running plain VM.
The image SHA-256 was
`03d3820a6b3924976dcf8ca54fad2864bf3c48917c6bdb130648874b7910fcaa`;
the config SHA-256 was
`2d6d65098de8e51ab20d7abb171bd8d2c507857664469b78597c6be1467e123a`.
The build's private module signer was absent. The exact 13 installed `.ko`
signatures passed PKCS#7 verification against the release certificate in the
mounted target and again after boot.

The target installed `sys-fs/btrfs-progs-7.3` and built a generic OpenRC
dracut initramfs with `crypt`, `selinux`, and `btrfs`. The export checker
matched the bzImage release and embedded config, checked the manifest and
required Btrfs Kconfig options, then compared the command line to the
[Btrfs template](../config/secure-boot-btrfs.cmdline.template). An older
ext4-only PAMD4 export was rejected by this Btrfs gate. The host signed the
new UKI using its existing own-key db signer. `sbverify` and extracted PE
section comparisons passed; the signed UKI SHA-256 was
`f6a7a709753e0b904920b04864b5eb4d7cb01aed5b65ab60eeff99e13f335646`.
Only that UKI was installed on the new ESP. The private PK/KEK/db keys and
LUKS unlock key remained outside the repository and guest root. The copied,
offline OVMF varstore passed the exact-own-cert check with no Microsoft or
other third-party trust anchor.

The first trial key file contained a terminal newline and was valid as a
LUKS **keyfile**, but the serial passphrase helper cannot type that byte as
part of a password. Before the secure boot, a newline-free 64-byte key was
added to a second Argon2id slot and independently tested. The original slot
was removed; the old key then failed a `--test-passphrase` check. A fresh
16 MiB LUKS header backup was copied from live tmpfs to private host state,
and its SHA-256 matched at both ends:
`2de6ee9ea63191c8229dfcce8e06f1580ae3c820ede06699b16eed5665f3b42f`.
An earlier header backup can restore a removed slot, so it remains private
recovery material and is not evidence of physical key erasure.

## Boot and filesystem evidence

The signed UKI booted under own-key OVMF Secure Boot. The private serial
helper submitted the newline-free key; SSH then reached the freshly generated
host key whose fingerprint had been recorded from the migration serial
console. `uname -r` reported
`7.3.0-gentoo-u20261026PAMD5B-strict`. `findmnt` showed
`/dev/mapper/cryptroot[/@]` as Btrfs `/@` with zstd level 3. SELinux was
Enforcing under the strict policy, the LSM list included Landlock and Yama,
lockdown was confidentiality, audit had `lost 0`, and kernel taint was 0.
Both `verify-secure-guest.sh` and `verify-guest.sh --hardware-candidate`
reported **zero failures**.

The first boot found that stock OpenRC `swap` runs **before** `localmount`,
so it tried to open the swapfile before `@swap` was mounted and then reported
success despite no active swap. Manual `swapon` proved the Btrfs file itself
worked. The reviewed
[`gentooshit-btrfs-swap`](../config/openrc/gentooshit-btrfs-swap)
service now requires `localmount`, checks the mapped Btrfs subvolume, DAC
mode and SELinux labels, and activates the file. Stock `swap` was removed
from the boot runlevel. On the next full reboot, OpenRC started the new
service and `/proc/swaps` listed exactly the 8 GiB encrypted Btrfs file.
The secure and hardware-candidate checks again had zero failures, with taint
0 and all 13 module signatures valid.

The first full relabel skipped the separately mounted `@swap` root. The
initramfs export script now labels that mount and swapfile explicitly, and
the guest verifier checks both against the active strict policy. The
root-only `@snapshots` holder was initially `unlabeled_t`; it now has a
persistent `mnt_t` mapping and mode 0700. In the booted guest,
`cp --reflink=always` succeeded on the encrypted Btrfs root and editing the
clone left the source unchanged. With swap **active**, a read-only snapshot
of `@` succeeded (`ro=true`); attempting to snapshot `@swap` failed and the
kernel logged `cannot snapshot subvolume with active swapfile`. The temporary
top-level recovery mount was unmounted after the test.

## Remaining boundary

This proves the integrated VM boot path and the chosen subvolume/swap
interaction, not a physical installation. The real AMD GPU, Realtek NIC,
firmware payloads, physical keyboard at the LUKS prompt, motherboard key
enrollment, and recovery media are still untested. At this initial boot trial,
the ESP had a single UKI. A later [Btrfs UKI A/B trial](btrfs-uki-ab-20261026.md)
exercised boot selection, promotion and rollback with two independently signed
copies of the same boot payload. Mutable userspace and Btrfs snapshots still
need a coordinated update policy before calling rollback atomic. A subsequent
[root-slot trial](btrfs-root-slot-20261026.md) tested separate `@` and
`@trial` root contents with signed UKI selection.

## Runtime image archive · 2026-10-28

The stopped, self-contained `qemu-run/btrfs-luks-trial-20261026/btrfs-encrypted.qcow2`
was moved to the private `legacy-qcow2-archive-20261028/` directory under
the external encrypted Btrfs validation volume. The archive is mode 0400;
its SHA-256 is
`420efefdad6a882b730776ddbc9225a18c3ce109abf215704f8a102490c3fe62`.
Before removing the local file, the copy matched the source hash and a full
byte comparison, both images passed `qemu-img check`, and the source hash
was rechecked. The archive has no QCOW2 backing file. Removing the local
copy increased `/home` free space from 70 to 85 GiB. This is runtime
storage housekeeping; the VM boot evidence above is unchanged.
