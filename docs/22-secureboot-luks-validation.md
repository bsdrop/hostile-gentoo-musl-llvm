# Own-key Secure Boot and LUKS2 VM validation

These are dated observations from disposable VM images. Follow [the build and migration procedure](12-secureboot-luks.md) for commands; use the linked artifacts for exact inputs, failures and hashes. A VM result does not certify physical firmware or hardware.

## Host probe before the real migration

On 2026-10-25, host key generation succeeded; each private key and certificate was mode `0600`.
An OVMF varstore was generated and inspected: it contained one local PK, KEK, and db certificate,
SecureBootEnable ON, and no Microsoft certificate. A test UKI built from an unrelated host kernel
and dummy initrd passed `sbverify --cert` and `ukify inspect` showed `.linux`, `.initrd`, `.cmdline`,
`.osrel`, and `.uname` sections. A tiny OVMF/QEMU probe with the enrolled varstore accepted that
signed test UKI and started its host test kernel; the kernel then panicked because the deliberately
dummy initramfs cannot mount a root. Changing one byte in the signed `.cmdline` made `sbverify`
fail and OVMF refused that modified EFI file with `Access Denied -- rejected probably by Secure
Boot`. These were separate disposable varstore copies, and the two probe VMs were stopped afterward.
The commands, hashes, and short serial excerpts are in
[artifacts/secureboot-probe-20261025.md](../artifacts/secureboot-probe-20261025.md).
The exported-input wrapper was also tested with a disposable host-kernel fixture: a complete
six-file manifest led to a signed EFI output, while a one-byte change in the staged command line
was rejected before signing. This tests the transport-integrity gate, not Gentoo's final kernel.
**At that stage this proved a signed/modified UKI acceptance difference in OVMF, not a bootable Gentoo image.** An empty private
60 GiB destination qcow2 and its enrolled OVMF varstore are prepared. The migration launcher
correctly refused to open the source while its installer VM was using it. The encrypted filesystem
had not yet been created or booted at that stage. The subsequent run is recorded below and in
[11-refresh-validation.md](11-refresh-validation.md).
The migration's `ssh-keygen -A -f ROOT` command was separately exercised with a
disposable private root prefix and generated a new Ed25519 host key there; this
does not test the full copy or encrypted boot.
Separately, the running live ISO formatted a disposable 256 MiB tmpfs-backed file with the exact
LUKS2/AES-256-XTS/Argon2id options in `migrate-to-luks.sh`, opened it through a temporary
`/dev/mapper/luksprobe` mapping, and created ext4 inside it. `cryptsetup status` reported LUKS2
and `aes-xts-plain64`; the mapping, loop attachment, and temporary files were removed. This
checks the live ISO's cryptsetup/kernel path, not the destination disk or initramfs boot.

## Real encrypted Gentoo run, 2026-10-26

The finished strict/enforcing source disk was shut down and snapshotted before
the live ISO attached it read-only beside a new 60 GiB destination. Source
finalization, migration, and encrypted boot each used two vCPUs, nice level
10, and host CPU affinity 4–5; they never ran together. The live ISO's
Ed25519 SSH key was pinned from serial before the
test unlock key was transferred to tmpfs. `migrate-to-luks.sh --preflight`
passed, the source ext4 check was clean, and the copy completed with owners,
ACLs, and SELinux xattrs. The LUKS2 header backup was saved privately off
guest and its SHA-256 matched the live copy. Its Argon2id keyslot uses 1 GiB
memory and two lanes. The new SSH host key's fingerprint was read separately
from the live serial console.

The first generated initramfs omitted dracut's optional `selinux` module.
The builder was corrected to force `crypt selinux` and check both its module
list and `pre-pivot` policy-load hook. A later clone update also exposed an
online dracut run that returned success despite omitting essential `/dev`
nodes under strict SELinux; the builder now checks all five required device
nodes. The host signed the exported final
kernel, corrected initramfs, and template-checked UUID command line. The
final signed UKI has SHA-256
  `6a7566f31e03c2d2db40a242455470c7c4180aa7bc928e4f79e34a531755384e`,
which matched the only EFI file on the destination ESP. The earlier signed
UKI lacking the SELinux hook was removed from that ESP and retained only as
an identified private failed-build artifact.

The first serial unlock attempts failed despite a host
`cryptsetup --test-passphrase` check succeeding against the saved LUKS
header. Sending the 64-character key in one write to QEMU's emulated serial
port did not reliably deliver it. The direct socket helper now sends the
characters with a short interval, keeps the connection open through the
KDF, and detects an explicit wrong-key reply. That helper unlocked the
root on a reset and again after a full guest reboot. Its success message
is only a submission result; the booted guest supplied the actual evidence.

After reboot, `verify-secure-guest.sh` returned zero failed checks:
SecureBoot was `1`, SetupMode `0`, the LUKS2 mapping and embedded LUKS/root
UUIDs matched, the `-strict` kernel enforced module signatures, OpenRC was
PID 1, strict SELinux was enforcing, and `/var/swap` was the only active swap.
That was the verifier available at the time. A
[2026-10-29 current-script recheck](../artifacts/selinux-postmerge-hook-20261026.md#2026-10-29-full-installed-context-sweep)
also compared all installed `/etc`, `/usr` and `/opt` paths against strict
policy contexts and found zero mismatches in a disposable clone.
The original encrypted fixture still carries the old type-wide WirePlumber
`etc_t:file map` rule. The [current narrow-policy recheck](../artifacts/selinux-postmerge-hook-20261026.md#2026-10-29-wireplumber-config-type)
first failed that one new verifier gate on a disposable clone, then passed
after applying the dedicated `.conf` label and policy; the confined HDA sink
remained available after reboot. The original encrypted disk was unchanged.
`dmesg` showed dracut loading the SELinux policy before switching root.
The initial `/swapfile` had received `default_t`, so OpenRC could not read it;
moving it to the stock policy's `/var/swap` path, applying `swapfile_t`, and
updating fstab made swap activation persist across reboot. An SSH
password-only probe was denied with `Permission denied (publickey)`.
A `desktop` login entered `user_t`; Sway's headless output, `foot`, the HDA
analog stereo sink, and session cleanup passed again after reboot. The raw
audit log still has enforced denials for other operations. Physical display,
audible playback, and Intel/NVIDIA/AMD host boot remain outside this VM run.
The compact run record is in
[artifacts/secureboot-gentoo-20261026.md](../artifacts/secureboot-gentoo-20261026.md).

A [2026-10-28 recheck](../artifacts/selinux-postmerge-hook-20261026.md#separate-encrypted-vm-recheck)
booted a disposable clone of this encrypted image. The current installed-path
label check passed; the old image lacked the newer home-boundary helper, so
the full current secure-guest verifier passed only after that helper was
copied into the clone. The original qcow2 was not changed.

## Updated UKI in a disposable encrypted clone

The follow-up [update run](../artifacts/secureboot-update-20261026.md) kept
the original encrypted image intact and updated a reflink clone. Its new UKI
passed own-key Secure Boot and LUKS unlock on two boots. The running strict
kernel trusted a separately host-signed external module while refusing an
unsigned and a one-byte-modified copy. After a second reboot, the secure
guest verifier reported zero failures, the kernel source config matched
`/proc/config.gz`, the kernel taint was zero, and the confined Sway/PipeWire
session passed. This proves the VM update path tested there; a physical host
still needs an atomic UKI replacement and recovery design.
Signing the same exported inputs twice produced identical inspected UKI
sections but different whole-file hashes because Authenticode included a
different `signingTime`. Record and verify the exact signed EFI artifact
being installed; byte-for-byte deterministic PE signing is not established.

## A/B signed UKI boot selection in a separate clone

A further [A/B run](../artifacts/uki-ab-trial-20261026.md) used a second
encrypted clone. Its signed A and B files live at `EFI/Gentoo/A.efi` and
`EFI/Gentoo/B.efi`; the original removable fallback remains at
`EFI/BOOT/BOOTX64.EFI`. `verify-secure-guest.sh --ab` requires explicit
`GENTOO_UKI_A_SHA256` and `GENTOO_UKI_B_SHA256`, inventories those exact
ESP files, checks both hashes, and requires the fallback to match one slot.
It also requires BootCurrent to point to an active A or B entry on this ESP.
The usual verifier mode still expects the original single-UKI ESP layout.

From a verified, enforcing guest, `scripts/uki-abctl.sh` changes only the
UEFI boot selection. Its arguments are an action, the known-good slot name,
the known-good Boot ID, the candidate Boot ID, and the exact A/B SHA-256
digests. Boot IDs are four hexadecimal digits from `efibootmgr -v`; do not
assume that another firmware uses the test VM's IDs. For example, the test
clone used:

```sh
A_SHA=0092f01e47eded3e802bf7ce6d0159f7397b6c4adf40652411f19390c8750693
B_SHA=f41709a92b3fd7e7279216ab3b85b6b1dc89c2248506c70c5a6ccf7d6b61ef49
scripts/uki-abctl.sh trial A 0007 0008 "$A_SHA" "$B_SHA"
# Reboot, unlock LUKS, and independently verify BootCurrent=0008 and guest health.
scripts/uki-abctl.sh promote A 0007 0008 "$A_SHA" "$B_SHA"
# After another boot, restore A as the default if needed:
scripts/uki-abctl.sh rollback A 0007 0008 "$A_SHA" "$B_SHA"
```

For a different kernel release, build with a fresh `--update-id`, preserve
the old release's `/lib/modules` tree, and use the migration live ISO to run
`stage-versioned-kernel.sh OLD_RELEASE NEW_RELEASE` with the plaintext source
disk read-only and the encrypted destination mounted. For a release with
loadable modules, add `--module-allowlist PATH` containing the exact installed
`.ko` paths relative to `lib/modules/RELEASE/kernel/`; the helper verifies
the module signatures and build certificate on both disks. Run
`build-secure-initrd.sh --release NEW_RELEASE`; verify its exported hashes
and sign the new UKI on the host with `build-exported-uki.sh`. In the booted,
known-good encrypted guest, `publish-uki-slot.sh` accepts the inactive slot,
the signed UKI staged on private tmpfs, its new SHA-256, the known slot's
SHA-256, and the inactive slot's previous SHA-256 (or `absent`). It verifies
UEFI state, the encrypted root, and all three hashes before replacing the
inactive file. Then run the guest verifier and use `uki-abctl.sh trial` with
the **new** hashes. The exact [cross-version run](../artifacts/uki-cross-version-20261026.md)
records the B candidate and boot results. Keep the LUKS key and UEFI signing
key outside the guest root.

The helper refuses wrong hashes, wrong ESP PARTUUID or boot paths, insecure
boot flags, inactive LUKS, or a wrong current slot before a trial or
promotion. The helper binds each Boot#### entry to the ESP's sysfs partition
number and LBA geometry, rejects duplicate or ambiguous entries, and
requires the removable fallback UKI to match the known-good image before a
one-shot trial.
The [2026-10-28 guard record](../artifacts/uki-ab-boot-selection-hardening-20261028.md)
shows the duplicate-entry, GPT-geometry and fallback negative controls.
UEFI BootNext is consumed after one attempt; a rejected modified
B fell through to A, and a valid B returned to A on the next reboot until
explicitly promoted. Promotion and later rollback were exercised. A boot
that hangs after firmware handoff still needs a manual or watchdog reset;
this is not an atomic disk-image update or an anti-rollback mechanism.
This helper requires `/` to be the unlocked `cryptroot` filesystem. The
physical dm-verity service instead boots from a verified ext4 mapping and
currently has only a B UKI; its A/B controller must validate two signed
manifests and the live verity chain before changing UEFI boot selection.
The two tested slots have the same kernel release and OS content. The earlier
kernel update had reused `7.3.0-gentoo-strict` and replaced its module tree;
therefore that experiment does **not** prove that an older kernel version
could be restored by changing only BootOrder. A real versioned update must
keep the old `/lib/modules/RELEASE` tree, the corresponding UKI, and any
userspace dependencies needed by both releases. The source build helper now
accepts `--update-id ID` to produce `-uID-strict` and refuses to overwrite
an installed or running kernel release. The optional
`--external-module-trust` flag preserves the reviewed external public
certificate and `CONFIG_MODVERSIONS` in that new kernel. In a
[separate source-VM clone](../artifacts/versioned-kernel-modules-20261026.md),
`7.3.0-gentoo-u20261026-strict` and the old release coexisted, and both
booted strict/enforcing with their own verified signed module trees. That
tests versioned source-VM fallback. A third, VM-only `-u20261026M-strict`
kernel was built and booted with zero `=m` options, zero installed `.ko`
files, and zero loaded modules. It passed the full guest verifier and remained
strict/enforcing. The [encrypted cross-version trial](../artifacts/uki-cross-version-20261026.md)
then staged that kernel beside the old release, signed it as a new B UKI,
verified a one-shot B boot and automatic A return, promoted B as the default,
and rolled the default back to A. Both releases booted from the encrypted
root under the project's own Secure Boot keys with strict SELinux Enforcing.
The kernel is still configured for externally signed modules and includes built-in
drivers that need a separate hardware-specific audit.

A later [linux-hardened candidate trial](../artifacts/kernel-candidates-20261026.md)
used the fully static `CONFIG_MODULES=n` VM profile and signed an independently
verified 7.2.10-hardened1 UKI into the inactive B slot of a separate encrypted
clone. One-shot B boot and normal return to A both passed the complete secure
guest verifier. That exercise corrected two helpers that had mistakenly
required `Module.symvers` from a clean static build. It does not promote
linux-hardened to the default kernel or establish physical hardware support.
A further [modern virtio trial](../artifacts/modern-virtio-surface-20261026.md)
confirmed that the project can boot an own-key signed, module-free UKI with
pre-1.0 virtio PCI support compiled out. The encrypted clone kept the A
slot and its OVMF disk path, booted the new P release through one-shot B,
then returned to A on the next boot. Physical firmware remains untested.
The later [S firewall and reduced-hardware trial](../artifacts/userspace-firewall-20261026.md)
staged a smaller `CONFIG_MODULES=n` Gentoo 7.3 kernel beside the existing
encrypted releases, signed its release-specific UKI on the host, booted it
once from B with strict SELinux Enforcing and zero secure-guest failures, and
returned to A on the following boot. Its VM-only hardware cuts and firewall
policy still require separate physical-host profiles.
The [PAMD4 modular integration trial](../artifacts/modular-uki-luks-20261026.md)
then staged a distinct AMD/R8169 release and all 13 signed modules in a
LUKS2 clone. Its own-key signed B UKI booted with strict SELinux Enforcing,
passed the complete secure-guest and hardware-candidate checks, persisted
after promotion, and returned to the old A kernel after rollback. The AMD
GPU and Realtek NIC were not attached to that VM.

## Independently keyed home VM trial

The earlier Btrfs variant above puts `@home` inside the root LUKS container.
A [later separate-key trial](../artifacts/btrfs-separate-keyed-home-20261026.md)
used a stopped encrypted image as a read-only source. Its host-side disk
clone was a same-filesystem reflink; copying files into the new root and
home LUKS2 filesystems required a real metadata-preserving transfer. The
new root has `@`, `@swap` and `@snapshots` but no `@home` and no old plaintext
home files. The separate home disk has its own LUKS2 key and `@home`. Only
the root UUIDs appear in the signed UKI command line.

The new VM booted with the project's own PK/KEK/db, a signed PAMD5B UKI,
strict SELinux Enforcing and an active encrypted swapfile while home stayed
closed. `gentooshit-homectl` validates a mode-0600 key on `/run` tmpfs,
labels it for the confined cryptsetup transition, opens the recorded home
UUID, checks mount and SELinux labels, and removes the transient key file.
It also closes home when the desktop user has no running processes. The
guarded Portage launcher allows an update only with the home mapper closed
and the key file absent; Portage `--info` ran in that state. Opening and
closing home, rejecting an incorrect key, and clearing the key file after
failure all passed in the booted guest. This is a manual-unlock VM path, and
trusted root can bypass the launcher or access home while it is open.
Its [separately signed home backup](../artifacts/btrfs-keyed-home-recovery-20261027.md)
was authenticated in a live ISO and restored into a newly keyed LUKS2 disk;
the received snapshot survived a cold remount with its UUID, modes, labels
and selected hashes. A [matching root bundle and full recovery trial](../artifacts/btrfs-keyed-full-restore-20261027.md)
pair that signed home generation with a new read-only root snapshot, current
root LUKS2 header, own-key UKI, and public owner certificates. The recovery
procedure verifies both bundles before writing a fresh root LUKS2 disk and
signs a UKI with the restored root's new UUIDs.
The physical-host work remains subject to the hardware and recovery gates in
[13-physical-host-port.md](13-physical-host-port.md).

