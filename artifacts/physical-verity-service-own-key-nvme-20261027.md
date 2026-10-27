# Physical-profile verified-root service boot · 2026-10-27 UTC

## Scope

The earlier [physical pre-pivot probe](physical-verity-own-key-nvme-probe-20261027.md)
stopped before init. This follow-up used a new manifest, a separately signed
physical-only UKI and a disposable two-NVMe clone to reach **OpenRC login**
with dm-verity root and separate encrypted state. It also booted an otherwise
identical clone with one required resolver file missing and observed rejection
before pivot. No physical motherboard, production key, original VM disk or
pre-existing VM was changed.

## Candidate B image

A stopped 64 GiB LUKS2 raw VM disk and GPT ESP were reflinked on encrypted
host Btrfs. Its existing VM-key UKI booted the clone's known A slot with
SELinux Enforcing. From confined `sysadm_t`, the read-only
`@verity-service-v2` B image was snapshotted to a new writable
`@physical-service-B-stage`; the 32 GiB ext4 image initially shared the
source extents. A separate writable loop mount retained its owners, ACLs,
xattrs and SELinux labels.

The image's `/etc/fstab` root entry was changed in place to
`/dev/mapper/gentooshit-physical-verified-root`, and a physical-service
trial marker was appended to the existing `/usr/lib/os-release` inode. The
physical-only `7.3.0-gentoo-u20261027PAMD4HVZ-strict` module tree was added
from a pinned 29,982,720-byte tar archive SHA-256
`a60db2de34ffd44218d37f667716cf270146f611d2659c3b6430c2f4e6a72708`.
The tar inventory had 47 safe, root-owned entries. All 13 installed `.ko`
files passed the repository's PKCS#7 verifier against build-certificate
SHA-256
`d3ff18aa3a7b7a8af7b1d0d5b27a96cb6ba4291f831a4f7a3797cd786d903eee`
and the exact physical AMD module-path allowlist. The module files were
labeled `modules_object_t`; `fstab` remained `etc_t` and `os-release`
remained `lib_t`. A read-only five-pass `e2fsck` succeeded before and after
assigning a distinct ext4 UUID
`dab50f26-7014-4a96-8ae2-310b0552af8e`.

The new no-superblock format-1 SHA-256 dm-verity tree used 4 KiB blocks and
the following identities:

| Candidate item | Value |
| --- | --- |
| LUKS2 UUID | `391b7412-33d0-4387-a894-960de0ccd888` |
| Btrfs store UUID | `8a1f76df-b194-4dc9-a884-f2bec8789d1c` |
| Read-only subvolume | `@physical-service-B`, UUID `9027bba3-36f8-9c42-80e5-b2c89b6a0721` |
| Data bytes and blocks | `34359738368`, `8388608` |
| Tree bytes and SHA-256 | `270553088`, `30c584daacf45e15fe17055cf35a78782e43032f63b5162de5c5f444860f623f` |
| Salt | `f284dd7dea616b41212ab1038272e5ce0cee31dd7eedd2f2870feb1f597c9866` |
| Root hash | `e35b193c9e0ec37b100f2634da56b717a591057f159eff032628b116a4656e3c` |
| Manifest SHA-256 | `d4073344b6484f97e96b9c14cf2d88d03e42aa986d0f8eeba7fa8e0489af7df3` |

`veritysetup verify` read the full 32 GiB data range and passed. The
candidate was renamed and marked read-only, with root-owned `0700` slot and
`0600` image/tree files labeled `mount_loopback_t`. The independent
candidate checker then read and hashed the full image **twice**, verified the
complete dm-verity range once more, and rechecked the tree, manifest, UUID,
geometry and file identities. It reported data SHA-256
`e28118aabd66bbc5a45e8e2d398bb35f3dba867e9a3cf0d158c3daf668621104`
and `complete-data-and-tree`. This was explicit `--file-only` mode inside
the running A clone; it did **not** prove an exclusive read-only LUKS mount or
perform a full content-difference audit before signing. The staged VM shut
down normally before any physical-profile clone was made.

## Signed service path and boots

The new service-trial initrd had 1,001 entries and SHA-256
`7b39d4911d4300b8132da3a8e05189f1df494fdbf7c92180fa609df5ee6bcccc`.
Its base was the pinned physical Btrfs initrd; four reviewed userland tools
were copied with byte-identical shared libraries, and the service hooks were
exactly the reviewed repository scripts. The normal physical and pre-pivot
probe profiles rejected the service archive. The physical signer required the
file-backed dm-verity kernel config, exact fail-closed command line, manifest
pin and service profile. A separate postcopy verifier checked the db PE
signature, all UKI payload sections, manifest and root hash. The signed UKI
SHA-256 was
`905a34543982a5731eb13e7ed7f0d3b0e8b19b35c08a5c498fd55ad0ea2bb72f`.

Disposable RSA-4096 PK/KEK/db keys were generated in private tmpfs. An empty
OVMF varstore was enrolled with only these certificates using `--no-microsoft
--microsoft-kek none --sb`. DER SHA-256 pins were PK
`acb4c57fd815a8625e6dc165dcd4b14e964803fcb6d073e030dfeb38817f514e`,
KEK `0f4bc07d36770f1fe6566eadcf27a6bc12f51ddb86ec7467f583befa30e64a0c`,
and db `206318ef8c4ae34912d4bf07c180a96d3cf1f77f14eb33ccb9b408cfb603570c`.
The exact public-certificate varstore gate passed before and after boot. The
OVMF Secure Boot code SHA-256 remained
`cc150d941d4f1d39e596dedc545384a66ccfb3c9ba5cf9bc3a54d8d427d4d88f`.

The stopped staging disk was reflinked again. Only the clone's ESP fallback
was replaced with the checked service UKI. QEMU exposed the encrypted disk
and ESP as separate NVMe devices, with no Virtio disk or NIC. The resource
gate limited it to 2 guest vCPUs, 4 GiB RAM, host CPUs 10–11 and nice 10;
QMP confirmed its exact clone paths. A temporary printable LUKS passphrase
was added **only** to the staging clone's header before it was reflinked,
because the original binary key cannot be typed through the emulated UART.
Neither key was logged or placed in the command line.

A first serial attempt was rejected despite the key passing a header-level
test. On a fresh boot with the serial observer connected throughout, one
paced attempt succeeded. It saw the physical dm-verity mapping-ready marker,
`PHYSICAL_VERITY_SERVICE_PREPARED`, `switch_root`, OpenRC startup and a
console login prompt. The service marker is emitted only after checking the
read-only ext4 root, healthy dm-verity mapping, live SELinux `enforce=1`,
strict policy selection, exact writable resolver bind, encrypted `/var` and
`/home`, tmpfs `/tmp` and encrypted swap layout. This is strong pre-pivot and
normal-init evidence. It is **not** a live postboot audit of every mount,
firmware variable, module or service.

For the negative branch, a separate stopped copy of the staging disk was
booted under the VM key solely to rename the single labeled resolver file
inside its writable state. Its B image, root hash and signed physical service
UKI were unchanged. The VM-key boot shut down normally. The same physical
service UKI and separate copy of the own-key varstore then booted the
negative clone as NVMe. Initial UART attempts were inconclusive; a fresh
boot with 250 ms character pacing unlocked the clone and reported the
dm-verity mapping ready, then `Physical verified resolver:` rejection.
Neither the service-prepared nor `switch_root` marker appeared. The test
therefore exercises a missing encrypted-state dependency without changing
the authenticated root image.

Only the trial QEMU processes were stopped after observation.
No QEMU process held their disk or ESP images afterward. Both postboot
varstores still passed the exact own-key public certificate gate, and
`fsck.fat -n` passed on separately extracted ESP partition copies. Full
postboot ESP SHA-256 values were
`f739bd60e303bfb0750c205a04eca3206dacc32d52eafc9886dd1119e7c105b8`
and
`90c163ff5f788021d809c77548b212f0e4b43365fc4d1c30a0c0719e005146f7`.
The disposable private signing keys and printable LUKS key were unlinked
from tmpfs after both branches stopped.
The temporary LUKS keyslot was then removed from all five stopped probe,
staging and service clones. Each header returned to the source disk's three
keyslot IDs, and the separately held original binary key still passed
`cryptsetup open --test-passphrase` on every clone. The original source disk
was never modified.

## Remaining limits

The service layout still pins the VM trial's `@verity-state-v1` and `@swap`
state subvolumes and does not constitute a portable physical installer. The
root-content audit was limited to selected changes and signature checks;
the full file-level change set was not independently compared before
signing. The physical-only kernel did not initialize the intended AMD GPU or
Realtek NIC in this emulated machine, and Intel/NVIDIA variants were not
booted. No production Secure Boot keys were enrolled. No live postboot
verified-root acceptance gate, ordinary clean shutdown from the physical
service boot, physical A/B promotion or automatic rollback was proved.

A [later complete content audit](physical-verity-service-full-content-audit-20261027.md)
compared every logical file and original SELinux xattr against the sealed
source B, then fully reverified both data ranges. It is after-signing
evidence and does not provide a pre-sign release transaction.
