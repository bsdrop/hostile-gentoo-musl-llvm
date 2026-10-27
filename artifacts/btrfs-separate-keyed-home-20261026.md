# Separate-key LUKS2 home boot trial · 2026-10-26–27 UTC

## Scope and copy boundary

This is a **VM trial** derived from a stopped, encrypted, strict/enforcing Btrfs
recovery image. The source raw disk was copied with `cp --reflink=always` on
the same external Btrfs filesystem and attached read-only to the live ISO.
`btrfs filesystem du -s` reported 20.32 GiB total and shared, 0 exclusive,
for both source and clone. The reflink is a cheap disposable source image;
it is on the same physical disk, so it is not another backup.

The new root and home are **different LUKS2 containers and different Btrfs
filesystems**. A reflink cannot cross those boundaries. `rsync -aHAXS
--numeric-ids --one-file-system` copied the old root while excluding `/home`,
`/boot`, runtime mounts, swap, Portage's temporary build tree, and the private
module signing key. It transferred 19,846,242,254 bytes across 742,120 file
entries. A separate rsync copied the seven regular home files and their
directories; the old and new `authorized_keys` SHA-256 both equal
`da1097cd4252c98c48aaf41786912a468870f0350ae74b8531c99fd7ec3000ae`.
Both copies preserved ownership, ACLs and SELinux xattrs. After closing home,
the underlying root `/home` was empty, mode 0711, labeled `home_root_t`, and
the root Btrfs filesystem had only `@`, `@swap` and `@snapshots` top-level
subvolumes. Its old plaintext home content was not copied into the new root.

## New trust inputs and layout

| Item | Trial identity |
| --- | --- |
| Root LUKS2 UUID | `09d8a38d-6923-4393-860a-7de9259c73f1` |
| Home LUKS2 UUID | `8f06c745-23c7-4039-9547-2363d6834b32` |
| Root Btrfs UUID | `9eaa5ead-00b5-495e-99f2-3cd7e6c780c9` |
| Home Btrfs UUID | `337ae50d-027d-4718-aa78-f1db04c63a10` |
| ESP FAT UUID | `5C2E-E23D` |
| Signed UKI SHA-256 | `a98f2be7c4d757222caad012a476c7f4473c72dd0b08eab43cc0e18368bf9093` |
| Running kernel | `7.3.0-gentoo-u20261026PAMD5B-strict` |

Root and home each have a newly generated 64-byte test key. Both root-key and
home-key files and their separate 16 MiB LUKS header backups live outside the
repo in an owner-only host state directory, each mode 0600. The keys were
accepted by only their corresponding LUKS container in cross-key negative
tests. The live ISO held transient copies in `/run` only. The final UKI embeds
**only the root** LUKS and Btrfs UUIDs. It contains no home key or home LUKS
UUID. The 256 MiB ESP holds the signed UKI and boot-created seed files. The
8 GiB NOCOW swapfile is in root's `@swap`, inside root LUKS. `/home` has
`noauto,nosuid,nodev` in fstab and is closed at boot. The booted guest's
`luksDump` reported LUKS version 2 on both disks, 512-bit `aes-xts-plain64`
volume keys and Argon2id keyslots with 1,048,576 KiB memory and two KDF
threads. The calibrated time costs were 4 for root and 6 for home.

The host created a new OVMF varstore with exactly the project's own PK, KEK
and db certificates, using `--no-microsoft --microsoft-kek none`; the exact
certificate verifier passed both before and after boot. At installation the
ESP contained only the signed UKI; the stub later added `loader/random-seed`
and `loader/boot-secret-mixin`, both 32 bytes. The host verified the
six exported UKI inputs, embedded kernel config, command-line template and
signed PE sections before installing the new UKI. No Microsoft trust anchor,
shim or GRUB was used in this VM boot.

## Boot and access checks

The new VM boots with two vCPUs, host CPU affinity 4–5 and nice level 10;
the earlier project VMs remained running. Its root was unlocked over a
private serial socket before attaching the serial logger. The SSH host key
was regenerated and pinned to the fingerprint observed through the migration
live ISO. The installed guest reached OpenRC and a login prompt. The
`gentooshit-verify-keyed-home --locked` check passed with firmware Secure Boot
on, strict SELinux Enforcing, root `cryptroot[/@]`, a separate closed home
mapper, the reviewed fstab and empty root `/home`. Encrypted swap was active;
the VM's default-deny nftables firewall verifier passed. The 13 installed
AMD/R8169 candidate modules matched the exact path allowlist and every
PKCS#7 signature matched the installed build certificate; none was loaded.
The old generic VM module-inventory checker targets a different 12-module
fixture and therefore does not apply to this candidate.

`gentooshit-homectl unlock` took the home key from a mode-0600 file on `/run`
tmpfs, verified the home filesystem UUID and SELinux labels, mounted
`crypthome[/@home]`, and removed the key file. `--unlocked` verification
passed: `/home/desktop` was mode 0700, `user_home_dir_t`, and its `.ssh` was
`ssh_home_t`. The Portage launcher rejected `--check` while home was open.
`gentooshit-homectl lock` unmounted and closed home; `--locked` verification
passed again, and Portage `--info` ran through the guarded launcher while
home stayed closed. A separate attempt to lock while a `desktop` user process
was running was rejected; after that process exited, lock succeeded. An
incorrect random key was rejected, the transient key file was deleted, and
home remained locked.

An initial unlock exposed a real strict-policy interaction: an SSH-created
file under `/run` received `httpd_runtime_t`, which the cryptsetup `lvm_t`
domain could not read. The home controller now checks the key file's owner,
mode and tmpfs location, relabels it `lvm_tmpfs_t` for the cryptsetup
transition, and removes it on failed or successful attempts. The corrected
open/close round trip and wrong-key cleanup both passed under enforcing mode.
The separately mounted home obscured an unlabeled root mountpoint during
initial relabeling. `close-keyed-home-migration.sh` closes the mapper, labels
that empty mountpoint `home_root_t`, and checks the absence of root `@home`;
it passed in the live ISO before Secure Boot.

## Reproduction and limits

The trial's fixed-device finishing, closing, runtime and verification logic
is in [`finalize-keyed-home-migration.sh`](../scripts/finalize-keyed-home-migration.sh),
[`close-keyed-home-migration.sh`](../scripts/close-keyed-home-migration.sh),
[`keyed-homectl.sh`](../scripts/keyed-homectl.sh),
[`emerge-with-locked-home.sh`](../scripts/emerge-with-locked-home.sh), and
[`verify-keyed-home.sh`](../scripts/verify-keyed-home.sh). The first two are
specific to this live-ISO VM's `/dev/vda`–`/dev/vdd` layout and pinned kernel
release; they are not a physical host installer. The source reflink and new
disks remain outside Git; the encrypted VM is left running with home locked.

Closing home before Portage is a real cryptographic boundary for ordinary
package execution without the home key. A trusted root process can bypass the
launcher, and a privileged process can read home while it is deliberately
unlocked. The host can inspect guest memory and disk activity. Removing a key
file from tmpfs does not erase keys already held by processes or the kernel.
The test keys are on this host; a physical deployment needs separate offline
recovery custody. This trial has no automatic TPM unlock, no anti-rollback
counter for old signed UKIs, and no physical UEFI, GPU, NIC, keyboard or
storage boot evidence.
