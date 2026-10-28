# Force-off physical kernel own-key UKI boot · 2026-10-28 UTC

This is a disposable QEMU **UEFI Secure Boot** trial of the clean
[Gentoo 7.3 physical-only kernel](physical-force-module-off-clean-build-20261028.md).
It advances the earlier [direct NVMe boot](physical-force-module-off-nvme-boot-20261028.md)
by booting a signed UKI under a fresh PK/KEK/db hierarchy. Its root is a
normal **mutable ext4 inside LUKS2**. It is not the dm-verity A/B service
release or a physical motherboard/GPU result.

## Independent inputs and key custody

The pinned physical-only `bzImage` SHA-256 was
`e9a5fb2a224bfb627e311804984f750f9c286287199ab37cce19306bfca8484e`.
Its matching-release 983-member ext4/LUKS/SELinux initrd SHA-256 was
`367d82d4a7de2988a79a71d267b3ed03cbb2c786e436d4e1fcf25b2d0d9c2be7`.
The six-input private export had SHA256SUMS digest
`f2becad612684f751568c0e2251e48db341654275e12d801cb35ede5b5174bed`.
The command line was byte-identical to the reviewed ext4 template with
independently observed LUKS UUID
`506514ef-8692-449b-9ee6-6d6114f2160e` and ext4 root UUID
`7562d444-b585-4afb-9228-09dfa5e1965f`.

Fresh **test-only** RSA-4096 PK/KEK/db private keys were generated on
owner-only host tmpfs with a distinct `GentooForceOffTrial2026` certificate
subject. Their public DER SHA-256 pins were PK
`8903f6b1509bc1be76f44fc7c86b10d86a75f6d28ddfbfc5359cd8c17f3ef7d6`,
KEK `18b2a517943fd7b62d8898f7e3efe5e4a5646eaf843f36702dc56d018dc77c53`,
and db `11b1ab4782c46519ce52bda113a149160a4ba36d01aa0148e0709b8471dbe84d`.
Enrollment into a fresh OVMF varstore passed the exact-own-key offline gate
with Microsoft trust absent. Its preboot SHA-256 was
`5d64989b6f280f5c2fca366da88002c55aa128e4576d4014c9262e3fb54a81e1`.

The physical-profile signer checked the independently pinned kernel,
initrd, resolved config, hardware module choices, UUIDs, db DER and exact
export before signing. Signed UKI SHA-256 was
`43c62606cc5ec33299acaf3fea9fd58e9d42b4c6e85c5e75a79753e8274f3f84`.
An independent postcopy verifier accepted its PE signature and every
embedded payload; report SHA-256 was
`a57edafacb73c364f5ff3fc007523edd951b329b8cf6583ddf083129879916f2`.
The signed input log SHA-256 was
`1ac432d93ebfa58d1d395a95cd12696589827e32d644cd5e5ef02c838d5511b5`.
Only public certificates were retained in private runtime storage. All
three new private keys and their tmpfs directory were retired **before**
the first VM boot. The separate pre-existing LUKS test key was submitted
over a private serial socket, never logged or copied into the UKI.

## Disposable ESP and live boots

A new 256 MiB raw GPT disk held one 128 MiB FAT32 EFI System Partition,
PARTUUID `44392464-943f-46be-8962-4d4ddf467f85`, beginning at LBA 2048.
Before boot it contained only `EFI/BOOT/BOOTX64.EFI`, the pinned new UKI.
The stopped read-only ESP mount passed exact GPT/FAT inventory, UKI hash,
PE signature and payload gates. Preboot whole ESP SHA-256 was
`5a046fabb6c6c4c6635a79896015b45d0a17a0a781c6aaa3c35f92df9e06361b`.
The root qcow2 was a stopped reflink of the direct-boot trial with the
new release's installed signed modules; it began with zero exclusive
extents. QEMU used separate NVMe ESP and root devices, an xHCI keyboard,
no guest NIC, 2 vCPUs/4 GiB, host CPUs 10–11 and nice 10. Its Secure Boot
OVMF code SHA-256 was
`cc150d941d4f1d39e596dedc545384a66ccfb3c9ba5cf9bc3a54d8d427d4d88f`.

OVMF loaded the new ESP's removable fallback as `BootCurrent=0003`, named
`UEFI QEMU NVMe Ctrl FORCEOFFESP01 1`. The first two 120 ms/character serial
LUKS submissions were rejected. After Dracut dropped to its debug shell,
the **same** private key opened `/dev/nvme1n1p2` at 300 ms/character and
the *same boot* continued to OpenRC. This isolates the failure to serial
input delivery in this VM setup; it is not evidence of a different key or
LUKS header. The shared private unlock helper now waits for the passphrase
prompt, lets it settle for one second and paces at 300 ms/character. An
orderly reboot tested that modified helper: its first key submission
reached OpenRC login and the full live
gate passed again.

The guest hashed the **entire** read-only gate CD-ROM before mounting it:
ISO SHA-256
`bb800be4ff09a2b3a89bcf11d8b9f860fb139928e02c86d8be765d34e6084ec7`.
The 8-file ISO was extracted and compared byte-for-byte with its staged
bundle; internal SHA256SUMS digest was
`545c834cda441bc16c29fa2638c06fa661bc345b98e90bf7099e22851eb4099d`.
Both full guest gates reported exact **active** PK/KEK/db with
`SecureBoot=1`, `SetupMode=0`, the new kernel config SHA-256
`a5fb3fcc6cb7b010d3040f7e1d775410d2dd450a0113127343083b415027b2a6`,
LUKS2 mapper and reviewed ext4 UUID, confined `sysadm_t`, strict SELinux
Enforcing and audit enabled/lost/backlog `1/0/0`.

The source root carried an older internal ESP mounted writable at `/boot`.
In the **disposable root clone only**, `/etc/fstab` was changed to mount
the currently booted external ESP by its PARTUUID at `/boot` with
`ro,nosuid,nodev,noexec` and private FAT masks. A reboot proved that mount
was automatic and read-only, the UKI still matched its pin and BootCurrent
still selected the new ESP. This normal mutable-root test does not give the
fstab entry integrity against a compromised root. After boot the ESP also
contained two 32-byte `loader/` seed files; its postboot inventory was
exactly those files plus the original signed UKI. The old internal ESP
remained inside the root qcow2 but was unmounted after the fstab change.

Under active Secure Boot the signed `r8169.ko` loaded and unloaded through
normal `modprobe`, both exit 0, while kernel taint remained 0. The second
boot's audit log still had **three nonfatal AVCs**: one `local_login_t`
read of OpenRC's `initrc_state_t` tmpfs directory and two `lvm_t` self
`getsched` requests during the live LUKS chain gate. The live gate passed;
no blanket allow rule was added to suppress these denials.

The VM shut down through OpenRC and QEMU exited 0. Both stopped source and
trial qcow2 passed `qemu-img check`; the stopped OVMF varstore again passed
the exact-own-key check and had SHA-256
`980d1e4084e3798d0e228685fbe57593d5193fe8a40c6f8a8d6706c0e6b0a022`.
The stopped postboot ESP SHA-256 was
`64dbb248a1514a1a3abd6cae3b798bd9c454a0f9ebfdad14df545574093de266`.
Its GPT, FAT filesystem, three-file inventory and UKI PE/payload gate passed
read-only postboot checks. No loop mount or new private signing key remained.
The root trial qcow2 had 1.86 MiB exclusive and 27.52 GiB shared Btrfs
extents; `/home` had 67 GiB free, and the unrelated server VM stayed alive.

The next acceptance boundary is a **new verified-root A/B generation** with
the clean kernel's module tree, matching physical dm-verity initrd, fresh
host audit and signing. Validly signed failure recovery, application-state
rollback, antirollback policy, real AMD GPU/NIC and Intel/NVIDIA hardware
remain unverified.
