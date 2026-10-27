# Host-audited B UKI boot trial · 2026-10-27 UTC

This follow-up boots the VM B UKI produced by the
[host pre-sign audit](verified-root-host-presign-audit-20261027.md). The
candidate A/B root hashes and signed payloads were already fixed. The trial
checks whether the newly signed PE file actually passes own-key firmware
verification and reaches the selected verified root. It uses private clones;
no original trial disk, ESP or pre-existing VM was changed.

## Isolated boot inputs

The stopped 64 GiB LUKS2 raw disk and 256 MiB GPT ESP from the
[A/B trial](verified-root-ab-reflink-trial-20261027.md) were copied with
`cp --reflink=always` into a new owner-only directory on the host's encrypted
Btrfs filesystem. Immediately after cloning, the root file shared all
42.20 GiB of allocated extents and the ESP shared all 92.46 MiB; neither had
exclusive data extents. QEMU later reported the exact two clone paths over
its private QMP socket. The original images had no QEMU user before copying.

A separate OVMF varstore copy passed the exact enrolled own-key PK, KEK and db
check. Its `BootOrder` put A (`0008`) before B (`0009`), with no `BootNext`.
The B entry referenced GPT ESP PARTUUID
`e1fe58c9-4732-4853-a083-894a9a2bf462` and
`\EFI\Gentoo\VerifiedB.efi`. On **only the cloned ESP**, that file was
replaced with the host-audited UKI SHA-256
`044ac65f778f81eac2a368ae8e6ad742758ee80268fb915ef4f750894a24b0a3`.
The A slot remained
`1eeec5261b14bea416192c6032e65d3b8b4d8bf936af917418c086a63538d531`;
the fallback remained
`3d199745cc218690c65adcc7a4831d1f5468f8a1725f67bb9f42470f20db1107`.
The ESP still contained exactly its four expected EFI files. A read-only
postcopy mount rechecked all three hashes, and `fsck.fat -n` passed on a
separately extracted 254 MiB partition image. The host user could mount the
loop-backed ESP through UDisks but could not run `fsck.fat` directly on its
root-owned loop device; the extracted regular-file check did not write to
the ESP.

The VM resource gate admitted **1 vCPU, 4 GiB RAM, host CPUs 10-11 and
nice 10**. QEMU used own-key Secure Boot OVMF code, the cloned varstore,
the two raw clone files, a private serial and QMP socket, and SSH forwarded
only on host loopback. The guest's Ed25519 SSH key was pinned from the
earlier boot of the same cloned root. A newline-free trial unlock key first
passed `cryptsetup open --test-passphrase` against the cloned LUKS header and
was submitted through the private serial helper. Its bytes were not put in
the command line or serial log.

## Observed boots

The initial default A boot reported `BootCurrent=0008`, no `BootNext`, root
hash `0008a8098c16a499d47bb977e15288bcf553405b41138ef267b8da22a233de64`,
dm-verity status `verified`, SELinux `Enforcing`, `SecureBoot=1` and
`SetupMode=0`. `/` was read-only ext4, `/var` and `/home` were Btrfs state,
and `/tmp` was tmpfs. The B release marker was absent. Auditd was running
with `lost=0` and `backlog=0`.

From A, `BootNext=0009` was set and read back while A remained first in
`BootOrder`. After an ordinary reboot and a second private LUKS unlock, the
guest reported `BootCurrent=0009`, no remaining `BootNext`, root hash
`4621f49468f62ac5c38dcdb7fcafaabd4e0f8842df4b8743cd6a5dc6bb58a441`,
dm-verity status `verified`, SELinux `Enforcing`, `SecureBoot=1` and
`SetupMode=0`. The exact
`GENTOOSHIT_VERIFIED_RELEASE="B-trial-20261027"` line appeared once. `/`
remained read-only ext4, `/var` and `/home` came from writable Btrfs state,
and `/tmp` remained tmpfs. SSH and auditd were running; audit reported
`lost=0` and `backlog=0`. An `ausearch` query printed no AVC/USER_AVC
matches, but its error output was discarded, so this is not a complete
denial audit.

Running `rc-service auditd status` from the confined SSH `sysadm_t` domain
returned `Permission denied`. This matches the repository's
[authenticated `run_init` service-management boundary](../config/selinux/setup-enforcing.sh):
`pgrep` found `/sbin/auditd`, OpenRC listed auditd as started, and kernel
audit was enabled. No broad SELinux permission was added for the status
query.

Because A remained first in `BootOrder`, a normal reboot from B returned to
`BootCurrent=0008`, the original A root hash, SELinux Enforcing and Secure
Boot. The B marker was absent and auditd remained healthy. The VM then shut
down normally with service exit status 0. The stopped varstore still passed
the exact own-key check and again showed A before B with no `BootNext`.
A read-only postboot ESP mount confirmed the same A, B and fallback hashes
and exactly four EFI files. No QEMU process held either cloned raw file.
After the trial, the cloned root had 17.03 MiB exclusive and 42.19 GiB shared
extents; the ESP had 23.77 MiB exclusive and 91.71 MiB shared extents.

## Reusable VM launcher and ESP pin

The [VM-only launcher](../scripts/launch-verified-root-vm.sh) makes the tested
QEMU layout reproducible: separate raw LUKS and GPT ESP drives, own-key OVMF,
private serial and QMP sockets, loopback-only forwarded SSH, and the existing
two-core/RAM admission gate. It requires private owner-only images and
varstore, an encrypted host Btrfs mount, the independently inventoried LUKS
UUID, and full ESP and OVMF code SHA-256 pins. The OVMF code used here was
`cc150d941d4f1d39e596dedc545384a66ccfb3c9ba5cf9bc3a54d8d427d4d88f`.
A wrong ESP pin was rejected before QEMU launch. With the correct pin, the
launcher started a second isolated 1-vCPU/4-GiB VM on host cores 10-11.
Private QMP inspection matched the exact two raw files; after LUKS unlock,
the guest again reached verified A with Secure Boot and SELinux Enforcing.
That VM shut down normally with service exit status 0.

The full cloned ESP image digest immediately before that launcher test was
`fe0a0fb51faf856303a647947c3fe7debc5601d638f9f7177ed4da778312156d`.
After the A-only boot, the raw digest was
`eff4cab11ea9413f7ce18b2b279686816be83b4282fc1dd65d6d70fabd102c50`.
A read-only remount still found the same four EFI files and the exact A, B
and fallback payload hashes; another `fsck.fat -n` on an extracted partition
passed. A later isolated replay identified the changed bytes; see below. The
launcher deliberately refuses an earlier full-image pin until the changed
ESP is inspected and its new digest explicitly supplied.
After this second VM shutdown, the root clone had 17.18 MiB exclusive data
and the ESP still had 23.77 MiB; most allocated extents remained shared with
their stopped source images.

## ESP mutation replay

To resolve the full-image digest change without touching the stopped source,
the postboot ESP was reflinked into three independent owner-only files on the
encrypted host Btrfs filesystem. A read-only UDisks loop and FAT mount of one
clone left its complete 256 MiB raw image byte-identical to the baseline:
SHA-256 `eff4cab11ea9413f7ce18b2b279686816be83b4282fc1dd65d6d70fabd102c50`.
The other clone was booted with a separate reflinked LUKS disk and own-key
OVMF varstore, still limited to 1 guest vCPU and host cores 10-11. The ESP
digest had already become
`04fdd21bd8900a9bc725bc4c21764120732078412f3cf413590aa2a680203a65`
**before the LUKS key was submitted**. The boot then reached A with
`BootCurrent=0008`, its pinned dm-verity root hash, `SecureBoot=1`,
`SetupMode=0` and SELinux `Enforcing`; it shut down normally. A full raw
comparison after shutdown found exactly the same 36 changed bytes in the
same three 512-byte sectors as the pre-unlock comparison:

| Raw disk sector | Changed bytes | FAT32 interpretation |
| --- | ---: | --- |
| 10084 | 2 | `LOADER` directory entry, DOS write-time field |
| 99278 | 2 | `RANDOM~1` entry in `/loader`, DOS write-time field |
| 99279 | 32 | Complete content of `/loader/random-seed` |

The FAT32 BPB places the data area at raw sector 10084. The `RANDOM~1`
entry is 32 bytes long and points to cluster 89197, raw sector 99279.
After shutdown, a read-only mount found `/loader/random-seed` still 32 bytes
and the same four EFI files. A, B and fallback UKI hashes were unchanged;
`fsck.fat -n` passed on a separately extracted partition. No other raw
sector changed. The [systemd boot random-seed documentation](https://www.freedesktop.org/software/systemd/man/latest/systemd-boot-random-seed.service.html)
describes EFI boot components refreshing this file before handing control to
the OS. The direct-UKI setup and the pre-unlock timing are consistent with
that behavior; the byte comparison alone does not identify the executing
component. The cloned varstore carried source EFI variable state, including
an observed `LoaderBootSecret` entry; this replay is a boot-integrity test,
not evidence that separately deployed clones have independent entropy state.

The launcher also gained a host-storage check for its private runtime, which
holds `OVMF_VARS.fd` and may hold firmware secrets. It now requires the runtime
itself, as well as both raw images, on encrypted host Btrfs. An owner-only
tmpfs runtime with a dummy varstore was rejected before any digest check; the
real encrypted runtime passed that gate and then rejected a deliberately wrong
OVMF code pin. Neither negative test started QEMU.

## Boundary

This is a VM boot of the fixed `service-v2` root and the new host-audited UKI.
It links the signer result to firmware selection and a live Enforcing guest.
It does not establish independent source/build provenance, physical
Intel/AMD/NVIDIA bring-up, anti-rollback freshness, a hardware watchdog or
an application-consistent rollback of the shared writable state.
