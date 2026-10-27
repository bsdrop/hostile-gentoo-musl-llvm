# Booting the off-device restore under own-key Secure Boot · 2026-10-26 UTC

## Protected working copy

The [separate-disk restore trial](btrfs-offdevice-backup-20261026.md) left a
read-only received snapshot in `received.raw` on the outer LUKS-encrypted
Btrfs disk. To test booting without editing that validation image, the host
made `boot-trial.raw` with `cp --reflink=always` **on that same external Btrfs
filesystem**. `btrfs filesystem du -s` reported 20.32 GiB of shared extents
and zero exclusive bytes for each file immediately after cloning. This is the
appropriate use of a reflink: a disposable working copy on one filesystem.
The canonical off-device backup remains the separately stored, checksummed
`btrfs send` stream.

Only `boot-trial.raw` was attached writable. A second, initially blank
256 MiB raw disk became a GPT ESP. The setup VM checked both virtio serials,
exact sizes and LUKS UUID before formatting **only the ESP disk**. The ESP's
partition UUID is `e1fe58c9-4732-4853-a083-894a9a2bf462`, and its FAT UUID
is `4CC1-B791`. An offline `fsck.vfat -n` passed.

The received subvolume remained ID 256, read-only, with Received UUID
`c3037622-76fb-454b-9ffa-63c69be40655`. A writable snapshot of it became
`@restored`, ID 257, UUID `20e336f0-9522-2442-aa4e-11ed80ea71aa`, parent
UUID `903c0399-9137-4d4f-92b4-a9733cf19032`. Its `/etc/fstab` was edited
in place to point to the new Btrfs UUID
`8a1f76df-b194-4dc9-a884-f2bec8789d1c`, `@restored`, and the new ESP.
The edited fstab retained owner, mode and SELinux xattr and has SHA-256
`f04a0ca6f148df2fd2e2bc801695ccda87cac81e9baaae9f7354164abbce48a0`.
The read-only source's fstab stayed at its original SHA-256
`5f9aa79495c89cf285aaf4d59835c7f4a61f889a7243b5af99b891f1b6c0038c`.

The root stream intentionally excluded `@swap`, so the setup VM created a
fresh `@swap` (ID 258), generated a 2 GiB Btrfs-compatible swapfile, assigned
`var_lib_t` and `swapfile_t` labels and tested `swapon`/`swapoff`. The installed
guest later mounted `@swap` and activated that file at boot. This recovery
test does not preserve old swap contents.

## Signed UKI and encrypted boot

The host rechecked the pinned PAMD5B export's six-input manifest and
embedded kernel config, changed the reviewed Btrfs command-line template to
the **new** LUKS UUID `391b7412-33d0-4387-a894-960de0ccd888`, new Btrfs
UUID, and `rootflags=subvol=@restored`, then built a UKI with the host-held
db key. The builder checked its PE signature and exact kernel, initramfs,
command-line, OS-release and uname sections. The resulting UKI SHA-256 is
`3d199745cc218690c65adcc7a4831d1f5468f8a1725f67bb9f42470f20db1107`.
Both `/EFI/BOOT/BOOTX64.EFI` and `/EFI/Gentoo/Restored.efi` on the new ESP
matched that hash after transfer.

The test root's original LUKS key was binary and could not be typed at the
serial prompt. A new random 64-character ASCII key was added to **only the
reflinked trial LUKS header** as slot 1 and passed `cryptsetup open
--test-passphrase`. It remained in owner-only host state, outside the repo and
backup directory. The original received image and canonical send stream were
not given this test keyslot. A later direct header inspection showed only
slot 0 in `received.raw`, and slots 0 and 1 in `boot-trial.raw`.

The setup live ISO was SHA-256 pinned, but Secure Boot correctly refused its
unsigned direct kernel when first tried with the project's own-key OVMF
varstore. Setup therefore used a separate plain OVMF varstore; the restored
system's boot used the independently verified own-key PK/KEK/db varstore,
Secure Boot OVMF code, signed UKI, no live ISO and no direct `-kernel` path.
The VM had one vCPU, nice 10 and host affinity CPUs 4–5. The three earlier
project QEMUs were not stopped.

The fallback path first booted as `BootCurrent=0002`. A guarded explicit
`GentooshitRestored` entry was created for the new ESP and trialed with
`BootNext=0003`; the guest returned as `BootCurrent=0003`. After the trial,
the unused old test entry was removed from **this test varstore only**, and
BootOrder was promoted to `0003,0002,0000,0001`. An ordinary reboot again
entered `BootCurrent=0003` without BootNext. After a clean shutdown, the host
again checked the OVMF varstore against the exact project PK/KEK/db
certificates; its SHA-256 was
`5f86541fcb2053be645e794066fb123b0efc9a706c27de5d17a883e7326a82e9`.

## Guest evidence

Both explicit-entry and ordinary boots ran
`7.3.0-gentoo-u20261026PAMD5B-strict`. The guest reported Secure Boot on,
SetupMode off, a present PK and db, strict SELinux **Enforcing**, kernel
confidentiality lockdown and `CONFIG_SECURITY_SELINUX_DEVELOP=n`. Its root
was `/dev/mapper/cryptroot[/@restored]`, the LUKS2 mapper was backed by
`/dev/vda`, the ESP was `/dev/vdb1`, and `@swap` plus the 2 GiB swapfile were
active. The kernel command line named the exact new UUIDs and `@restored`.

`/var/lib/portage/world` and the RX 9060 XT license line matched the source
hashes `f45a001ac88db04689bd812bf8fa6051699fab67b7e6dd0e20de2d7ec07e8fce`
and `743ba7547276973d5986cd1bda39829d59403a6825f3c759f987caa12782e747`.
All 14 plain AMDGPU firmware files passed the pinned
[byte manifest](rx9060xt-firmware-raw-20261026.sha256). `/etc/gshadow`
retained owner/group `0:42`, mode `0440` and `shadow_t`; fstab and swap labels
passed `matchpathcon -V`. Boot audit reported zero lost events, zero backlog
and no AVC/USER_AVC matches since boot.

[`verify-secure-guest.sh`](../scripts/verify-secure-guest.sh) now has an
explicit `--restored` mode requiring the expected LUKS device/UUID, root
UUID/subvolume, ESP UUID and UKI hash. Every security check passed on the
promoted restored boot: **0 failures**. Its pre-existing `--ab` mode was then
run against the original encrypted Btrfs A/B VM and also reported **0
failures**. After the boot trial, the received source subvolume inside the
working image was still read-only with the same Received UUID and original
fstab hash; `@restored` still named it as parent. Supplying a deliberately
wrong UKI SHA-256 to `--restored` produced an ESP failure, confirming that the
digest is enforced. The updated script was installed in the restored guest
and passed again from its documented `/root/verify-secure-guest.sh` path.

## Remaining deployment work

This is an actual **VM boot** from independently restored data under the
project's own Secure Boot keys, LUKS2 and strict SELinux. It does not prove
boot on a physical Intel/AMD/NVIDIA machine, firmware enrollment there, a
trusted signed rescue medium, automatic rollback, recovery of separate
application data, or protection if both host and outer backup-disk unlock
secrets are lost. The trial keyslot is deliberately absent from the canonical
backup; a real restore needs an independently protected recovery secret and
fresh destination-specific signed UKI.
A [later signed rescue trial](btrfs-signed-rescue-20261026.md) closed the
unsigned-ISO boot gap for a VM receive, while exposing a pre-policy root
shell and leaving physical and nested-LUKS recovery unproven.
