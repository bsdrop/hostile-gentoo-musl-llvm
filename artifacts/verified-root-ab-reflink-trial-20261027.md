# Reflinked verified-root A/B VM trial · 2026-10-27 UTC

This trial updates a complete Gentoo root while retaining the previous
verified root. It uses a disposable VM disk and the project's VM Secure Boot
identity; it does not install a physical-host boot entry.

## Isolated disk and candidate

The stopped 64 GiB LUKS2 raw disk and 256 MiB GPT ESP were copied on the
same outer Btrfs filesystem with `cp --reflink=always`. Immediately after
copying, the root file shared 42.03 GiB with its source and had no exclusive
extents; the ESP shared 47.52 MiB. The original disks and five pre-existing
VMs stayed untouched. The new QEMU had one vCPU, 4 GiB RAM, `nice 10`, and
host affinity restricted to CPUs 4–5.

Inside the clone, `@verity-service-v1` was a private, read-only Btrfs
subvolume. `btrfs subvolume snapshot` made a writable
`@verity-service-v2-stage`; its 32 GiB `root.ext4` initially shared all
20.46 GiB of allocated extents with A, with zero exclusive data. The
candidate's subvolume root was labeled `mnt_t`; `root.ext4` and `root.hash`
were labeled `mount_loopback_t`, the strict policy's existing filesystem-image
type. Before that label, `losetup` could only attach the unlabeled image
read-only; with it, a writable loop attachment worked under SELinux
Enforcing. No permissive mode or broad `/home` rule was used.

The candidate ext4 image was mounted `rw,nosuid,nodev,noexec` through its
own loop device. One `GENTOOSHIT_VERIFIED_RELEASE="B-trial-20261027"` line
was appended to the existing `/etc/os-release` inode; its `etc_t` label
remained intact. After unmount, Btrfs reported only 16 KiB exclusive data
for the image. `e2fsck -fn` completed all five passes without errors.

A new no-superblock SHA-256 dm-verity tree was generated over all 8,388,608
4 KiB data blocks. `veritysetup verify` reread the entire 32 GiB image and
returned success. The 270,553,088-byte tree replaced the staged copy of A's
tree. The subvolume was renamed `@verity-service-v2` and set read-only,
with root-owned 0700 directory and root-owned 0600 image/tree files. The
image and tree retained `mount_loopback_t` labels.

| B identity | Value |
| --- | --- |
| Btrfs subvolume UUID | `6835a669-b076-a04e-84e6-4e2dbb3a0758` |
| Salt | `4bdd7e5905e476b7eee84e0d80a85d6a433952d1ca00c8b0a03520b15ba6a9c0` |
| Root hash | `4621f49468f62ac5c38dcdb7fcafaabd4e0f8842df4b8743cd6a5dc6bb58a441` |
| Tree SHA-256 | `1779e3808ad6cbf0a87dff204a29c2512e0c4dd885413ac284493c433a96de2c` |

The [B manifest](../config/verified-root/service-v2.manifest) fixes the
existing LUKS2 and Btrfs UUIDs, B subvolume path, data/tree geometry,
tree digest, salt and root hash. The separate writable state remains
`@verity-state-v1`; A and B do not roll back `/var` or `/home` content.

## Signed UKI and A/B boot

The [derived-initrd tool](../scripts/derive-verified-root-b-initrd.py)
started with the approved A service initrd. It changed exactly six
equal-length CPIO member payloads and renamed the equal-length manifest
member; every other expanded-archive byte and entry metadata stayed the
same. The B hooks are explicit [versioned source files](../scripts/verified-root-v2/)
that differ from A's hooks only in the signed manifest and subvolume selector.
The new archive still has 1,005 members. The host [approval gate](../scripts/verify-verified-root-initrd.py)
accepted it as `service-v2` and rejected it under the `service-v1` flag
before signing; the rejected attempt created no UKI. The independently
reviewed approval record pins the complete new archive and boot-critical
members.

| Signed payload | SHA-256 |
| --- | --- |
| B initrd | `9d59a72448a49ce3534a5419054f625ed8268df96f25a941929cabac4a205d07` |
| B UKI | `eecadadb8f15e56a83bb56630f35618ce5443242e2d27ec8a83a0655a394bdb0` |
| A UKI | `1eeec5261b14bea416192c6032e65d3b8b4d8bf936af917418c086a63538d531` |
| Enrolled VM db DER | `34c2ece77113299ee7559664b2c46f30caaa333c75f091c6b6ec6183c95917b5` |

The host signed B with its own VM db key. The independent postcopy verifier
checked its PE signature, db certificate, embedded kernel/initrd/command
line, storage UUIDs and `service-v2` approval. Both signed UKIs were
installed on the clone ESP; its GPT partition UUID was
`e1fe58c9-4732-4853-a083-894a9a2bf462`. The ESP is not mounted by the
verified roots. It was mounted read-only only to check the slot files, then
unmounted before reboot.

The A one-shot boot reached OpenRC as `BootCurrent=0008`, with its original
root hash `0008a8098c16a499d47bb977e15288bcf553405b41138ef267b8da22a233de64`.
The B one-shot boot reached OpenRC as `BootCurrent=0009`, with the new root
hash and B marker. Both kept `/` on read-only dm-verity ext4, SELinux
Enforcing, Secure Boot on and SetupMode off. `/var`, `/home`, labeled
`/etc/resolv.conf` and the 2 GiB swapfile came from the encrypted writable
Btrfs state, while `/tmp` was restricted tmpfs. DHCP assigned `enp0s4`
10.0.2.15; `sshd`, `auditd` and DNS resolution worked. On B, audit reported
zero lost records, zero backlog and no AVC/USER_AVC since boot. A's older
unlabeled backing files still caused narrow udev inspection denials; B's
`mount_loopback_t` files did not.

After B passed service checks, BootOrder was changed to put B first. An
ordinary reboot returned to `BootCurrent=0009` and the same B root hash.
The next BootOrder change put A first; another ordinary reboot returned to
`BootCurrent=0008`, the original A hash, and no B marker. The two root
generations therefore survived a signed trial, promotion and manual
rollback without rewriting A's image or UKI.

## Failure boundary and remaining work

The B subvolume was temporarily renamed to `@verity-service-v2-held` on
the disposable disk, leaving its data and read-only flag intact. With A
first in BootOrder and `BootNext=0009`, the signed B initrd unlocked the
store but could not find its pinned subvolume. Dracut reported a fatal
verified-root failure and refused the writable Btrfs root before pivot.
The trial VM was then reset manually. Firmware consumed BootNext and booted
default A as `BootCurrent=0008`; its original root hash, SELinux Enforcing,
DHCP, SSH and auditd were checked again. The B subvolume was renamed back
without changing UUID `6835a669-b076-a04e-84e6-4e2dbb3a0758`, read-only
status or tree SHA-256. The VM shut down cleanly. After all trials, the
outer reflinked LUKS raw file had 309.74 MiB exclusive and 41.90 GiB shared
extents; the ESP had 45.66 MiB exclusive and 46.80 MiB shared. The original
five QEMUs were still running. The stopped trial OVMF varstore again passed
the exact own-key PK/KEK/db check.

This demonstrates one-shot firmware fallback after a manual reset, not an
automatic hang watchdog. It does not give application-consistent rollback
for shared `/var` and `/home`, anti-rollback freshness, a separate home key
in this verified-root profile, or physical Intel/AMD/NVIDIA boot evidence.
The candidate was assembled in the running guest. The host approval gate
authenticates the *selected hash and boot code*, but it does not independently
audit all 32 GiB of Gentoo file contents or prove that the marker was the
only logical file change. A production signer needs an independently
verifiable build and change inventory before approving a new root hash.
The VM-only signer profile still refuses physical signing.
