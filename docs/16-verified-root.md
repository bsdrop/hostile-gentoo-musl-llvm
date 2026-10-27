# Verified root direction

The normal A/B UKIs currently select writable Btrfs subvolumes inside one
LUKS2 root. The [physical handoff](13-physical-host-port.md#two-boot-environments-before-a-physical-trial)
checks an offline B and later checks the ESP from A, leaving a time window
where B can change. A reflink is a fast copy for experiments, not an integrity
root. The [signed rescue probe](../artifacts/verity-root-image-boot-probe-20261027.md)
proved a small ext4 filesystem can be mounted and read through dm-verity,
and that one changed byte makes the mount fail. It did not implement the
normal-root boot path.
The [follow-up signed initrd probe](../artifacts/verity-root-embedded-auto-20261027.md)
placed the data and tree inside the test LUKS2/Btrfs disk and bound their
root hash to a signed UKI. A pre-mount hook opened the verified image
automatically and stopped before pivot; both data corruption and tree
corruption were rejected on disposable clones. That first image contained
only two probe files.
The [full Gentoo image trial](../artifacts/full-gentoo-verity-root-trial-20261027.md)
then reflinked a stopped, encrypted VM disk, copied the complete root with
owners, ACLs, hardlinks and SELinux labels into ext4, verified its full
dm-verity tree, and booted a signed UKI. Dracut mounted the image at
`/sysroot` and loaded its strict SELinux policy with enforcement active.
Separate clones with changed tree or data bytes failed before pivot. A UKI
without the opener also failed to mount the old Btrfs root. This trial still
stops before normal init, and the ordinary A/B boots remain mutable.
`Probe-Verity-Auto.efi` and `Full-Gentoo-Verity-FinalTrial.efi` belong only
to isolated VM trials. They stop in the initrd and must not be installed as
physical A/B boot entries.

## Trust path to build

1. Firmware enrolled with this installation's own PK, KEK and db verifies a
   normal UKI. The UKI carries the kernel, initrd and exact boot parameters.
2. The signed initrd unlocks the expected LUKS2 volume and locates the exact
   A or B data image and hash tree. The selected image and tree should live
   under encryption; the source paths, filesystem UUID and block sizes must
   be fixed by the signed boot profile and checked before use.
3. A per-slot **root hash and salt authenticated by the UKI** open a read-only
   dm-verity mapping. The hash tree is untrusted input; the trusted root hash
   authenticates blocks as the kernel reads them. The initrd mounts the root
   filesystem from that mapping only, never from the underlying writable
   image or from an unchecked fallback path.
4. The strict SELinux policy comes from that verified root and is loaded
   before pivot. Writable `/var`, user data, secrets and swap need their own
   encrypted storage and narrowly scoped mounts. Portage builds a complete
   candidate image and policy off-line, then publishes a new hash tree and
   signed B UKI. Reflinks can make candidate image staging cheap.
5. A one-shot UEFI trial leaves the previous signed A UKI and root image
   bootable. Promotion follows actual B boot and health checks; rollback must
   be exercised for a corrupted data block, a missing image, a wrong root
   hash, and a failed policy load.

The [kernel dm-verity documentation](https://docs.kernel.org/admin-guide/device-mapper/verity.html)
defines the target as read-only and describes the root digest, salt, block
layout and corruption modes. It also notes that an on-disk verity header is
not authenticated by the kernel; the signed initrd must use reviewed
parameters. `CONFIG_DM_VERITY=y` and `CONFIG_DM_BUFIO=y` exist in the separate
[V1 trial kernel fragment](../config/kernel-verity.fragment) and were used in
the full-root trial. They must be selected and verified for a normal
verified-root profile; the current PAMD5B normal kernel has dm-verity disabled.

The trial UKI signs `rootfstype=ext4 rootflags=noload` while the UUID points
to the encrypted Btrfs image store. Its pre-mount hook replaces that root
with the dm-verity ext4 mapping. In a signed **no-hook** negative boot, Dracut
detected Btrfs but the kernel rejected `noload` for Btrfs, so the mutable
store did not mount as `/sysroot`. The [trial signing gate](../scripts/build-exported-uki.sh)
and [independent UKI verifier](../scripts/verify-signed-uki.py) require this
fixed fail-closed command line. This profile is VM-only.

## Decisions required before a physical trial

- Choose and test a production block layout. The full trial mounted a
  complete Gentoo image and tree held as private files inside unlocked Btrfs,
  using read-only loops and dm-verity. Dedicated block volumes reduce file
  lookup complexity. Neither layout has completed a normal service boot yet.
- Define an authenticated boot manifest with exact LUKS UUID, filesystem
  identity, slot, data size, block geometry, hash algorithm, salt, root hash,
  and release. Bind it to a normal signed UKI and reject missing, duplicate
  or override parameters. Keep private signing material off the candidate
  root and ESP.
- Decide the writable-state split and strict SELinux labels before normal
  pivot. The full trial contains `/var` and policy files but keeps the whole
  image read-only; OpenRC, logs, package state and user data need separate
  writable homes before it can boot services.
- Decide corruption behavior and recovery. The default tested behavior
  returned I/O errors and left status `corrupted`. A restart-on-corruption
  option needs a boot-loop-safe rollback design; never use
  `ignore_corruption`, `ignore_zero_blocks` or a writable bypass for the
  authenticated root.
- Protect against rollback to an older but still correctly signed UKI and
  image if that is in the threat model. Secure Boot signature validation and
  dm-verity alone establish authenticity of one selected generation, not
  freshness. Test the policy against real firmware, Intel/AMD storage and
  graphics combinations, and NVIDIA module signing before declaring a
  physical host ready.

The image, its hash tree and any reflinked staging copy can share a device.
dm-verity supplies read integrity when the trusted root hash is anchored in
the signed boot path; it does not supply device-loss redundancy, update
atomicity, or confidentiality by itself. The first probe used unencrypted
attached disks; both follow-ups kept those files inside disposable LUKS2
roots. This is test encryption, not a full physical disk-loss or live-tamper
result.
