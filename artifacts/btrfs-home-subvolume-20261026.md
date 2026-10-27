# Separate Btrfs home trial · 2026-10-26 UTC

## Why

The earlier encrypted Btrfs VM kept `/home` inside its `@` root. Its A/B root
snapshots and signed v4 root send stream therefore included private home data.
The updated [`migrate-to-luks.sh`](../scripts/migrate-to-luks.sh) creates a
separate `@home`, mounts it at `/home` with `nosuid,nodev`, and copies the
source home with owner, modes, ACLs and SELinux xattrs. Each new root slot
carries a `btrfs-home-v1` marker; the
[`home boundary verifier`](../scripts/verify-home-boundary.sh) requires the
matching fstab entry and active `@home` mount. Root-slot helpers reserve the
`@home` name so it cannot be selected as an update root.

## Disposable boot and copy

The stopped `boot-trial.raw` restored image and its ESP were reflinked on the
same external encrypted Btrfs filesystem. Their original files were not
attached writable. The correct own-key OVMF varstore from the earlier
off-device boot trial was copied into a private local runtime. The first boot
attempt used a different rescue varstore whose BootOrder did not select this
ESP; firmware attempted PXE. That test VM was stopped and its disposable disk
copies reset from the same pristine images before using the matching
varstore. The matching varstore passed `verify-secureboot-vars.sh`; the UKI
booted with Secure Boot, unlocked LUKS2, and reached `strict` SELinux in
`Enforcing` mode. The VM had one vCPU, 4 GiB RAM, `nice 10`, and host affinity
CPUs 4–5. SSH used the previously pinned restored guest Ed25519 host key,
fingerprint `SHA256:Do33Ef0OxkhBSOeXVKrSpquQaTQAye5dmFr2xMO9C5Y`.

The restored root was `@restored`. In this disposable guest, the first
`rsync -aHAXS --numeric-ids` into a new `@home` returned 23: strict SELinux
denied `sysadm_t` `setattr` on the initially `unlabeled_t` subvolume root.
The same pass copied its intended `home_root_t` label; a second pass then
completed with an empty checksum dry run. A separate fresh subvolume test
used `chcon --reference=/home` **before** rsync: its first copy passed under
Enforcing with no retry. The installer now prelabels `@home` first when its
live environment is enforcing.

After copying, the guest mounted `@home` at `/home`, verified a checksum dry
run against the old home, and removed the old home tree from its disposable
root. `/home` was root-owned `0711` and `home_root_t`; `/home/desktop` was
UID/GID 1000, `0700`, `user_home_dir_t`. A desktop SSH login reached
`user_u:user_r:user_t` and read its own `.bashrc`. A temporary read-only
snapshot of `@restored` had an empty `/home` mountpoint and no desktop files,
while `@home/desktop/.bashrc` remained present. That proof snapshot was then
deleted.

## Reboot and negative check

An ordinary guest reboot mounted `/home` as `/@home` from fstab, with
`rw,nosuid,nodev` and the expected labels. The new home verifier passed. An
intentional `umount /home` in this disposable guest made the verifier fail;
after remounting, it passed again. The updated full
`verify-secure-guest.sh --restored` then reported **0 failures**, including
the new home check. The three original project VMs were not stopped.

## Boundary

This validates the final filesystem layout and a reboot, including the
SELinux label ordering discovered in the guest. The modified full
ext4-to-Btrfs migration script was subsequently rerun end to end; see the
[full migration and home recovery trial](btrfs-home-full-migration-20261026.md). The
previously signed v4 recovery bundle is a historical point-in-time backup
whose root stream still includes the old `/home`; its signature and contents
were not changed. The later trial separately quiesced, signed and restored an
`@home` backup. The split keeps home out of root snapshots
and inactive root slots. It does not block a privileged live Portage process
from mounted `@home` under the installed reference policy. Physical hardware
and multiuser category isolation remain untested.
