# Verified root direction

The normal A/B UKIs currently select writable Btrfs subvolumes inside one
LUKS2 root. The [physical handoff](23-physical-boot-trust.md#two-boot-environments-before-a-physical-trial)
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
The [service boot trial](../artifacts/verified-root-service-boot-20261027.md)
reflinked that stopped LUKS disk and full ext4 image, changed the verified
image's `fstab`, and signed a new root hash into a VM UKI. It reached OpenRC
with strict SELinux enforcing: `/` stayed read-only on dm-verity, `/var` and
`/home` came from a separate writable subvolume inside LUKS, `/tmp` was
tmpfs, the existing encrypted Btrfs swapfile activated, and DHCP updated a
single labeled writable DNS file bound over `/etc/resolv.conf`. A disposable
clone missing that file stopped in the initrd before policy load or pivot.
`Probe-Verity-Auto.efi` and `Full-Gentoo-Verity-FinalTrial.efi` belong only
to isolated VM trials and stop in the initrd. The service-trial UKI does
reach normal init, but is also VM-only and must not be installed as a
physical A/B boot entry.

The [reflinked verified-root A/B trial](../artifacts/verified-root-ab-reflink-trial-20261027.md)
then snapshotted the read-only service image to a candidate sharing
20.46 GiB of extents. Under strict SELinux Enforcing, the candidate image
was edited through a `mount_loopback_t` loop file, checked with `e2fsck`,
given a new dm-verity tree and full verification, and sealed as another
read-only subvolume. A separate signed VM UKI carried the B root hash and
versioned initrd hooks. A and B each reached OpenRC with the expected
read-only verified root; B passed a one-shot boot, promotion and ordinary
reboot, then A booted again after rollback. When the B subvolume was
temporarily unavailable, its one-shot boot failed before pivot and a manual
reset returned to default A. This tests a candidate generation and firmware
selection together. A later [VM supervisor trial](../artifacts/verified-root-automatic-fallback-20261027.md)
automatically reset a missing-B one-shot boot exactly once and confirmed A's
original dm-verity hash, while a healthy B trial required no reset. This is
a host-side QMP harness; a physical watchdog and production update mechanism
still need work.
The [content-audit follow-up](../artifacts/verified-root-content-audit-20261027.md)
mounted A and B through separate read-only dm-verity mappings for byte and
metadata comparison. It used temporary, private SELinux mount contexts to
read `shadow_t` while policy stayed Enforcing, and kept the original
contexts for label, ACL and xattr comparison. Its VM-only checker requires
the pinned root hashes and exactly the reviewed `os-release` marker addition.
That inspection happened after B was signed. A later
[host pre-sign audit](../artifacts/verified-root-host-presign-audit-20261027.md)
exports both encrypted VM images to a private host Btrfs filesystem, reflinks
the B destination from A, and requires a read-only audit bundle before the
VM-only B signer can run. The host verifies both entire dm-verity data ranges
against the fixed signed roots, compares all logical file bytes and exposed
metadata, then verifies the inspected reflink views again before signing.
Hash trees use host fs-verity. Full-image fs-verity returned reproducible
`EIO` on this host's large sparse shared files, so the audit uses the
read-only Btrfs snapshot and two complete dm-verity passes for image data.
The completed host-gated B signing run checked 742,152 filesystem entries;
the resulting own-key UKI also passed the separate signed-UKI verifier.
A subsequent [isolated VM boot](../artifacts/verified-root-host-audited-boot-20261027.md)
selected that UKI as B with its pinned root hash, Secure Boot on and SELinux
Enforcing, then returned to unchanged A after an ordinary reboot.
The [raw A/B VM launcher](../scripts/launch-verified-root-vm.sh) now checks
the own-key varstore, encrypted host Btrfs for both images and runtime,
LUKS UUID, OVMF code digest, full ESP image digest and the two-core/RAM
budget before QEMU starts. A later
A-only boot changed the raw ESP digest. An isolated
[byte-level replay](../artifacts/verified-root-host-audited-boot-20261027.md#esp-mutation-replay)
found only the 32-byte `/loader/random-seed` update and two FAT directory
write times, already present before LUKS unlock. Its EFI payload hashes and
FAT check stayed the same. The launcher still requires an explicit new pin
after reviewing every change; it does not silently exempt seed sectors.
This gate does not retroactively approve the first B signature or certify
source and build provenance for a physical release.

For another VM-only boot, first reflink a **stopped** 64 GiB LUKS raw disk and
256 MiB GPT ESP onto encrypted host Btrfs. Put a copy of the own-key
`OVMF_VARS.fd` in a private `0700` runtime on encrypted host Btrfs; all three
files must be owned regular `0600` files. Inspect the ESP's EFI file hashes
before pinning its complete raw-image SHA-256. The launcher then accepts only
the reviewed inputs:

```sh
GENTOO_VERIFIED_VM_RUNTIME_DIR="$PRIVATE_RUNTIME" \
GENTOO_VERIFIED_VM_ROOT_IMAGE="$CLONED_LUKS_RAW" \
GENTOO_VERIFIED_VM_ESP_IMAGE="$CLONED_ESP_RAW" \
GENTOO_VERIFIED_VM_ESP_SHA256="$REVIEWED_ESP_SHA256" \
GENTOO_VERIFIED_VM_OVMF_SHA256="$REVIEWED_OVMF_SHA256" \
GENTOO_VERIFIED_VM_LUKS_UUID="$REVIEWED_LUKS_UUID" \
GENTOO_HOST_CPUSET=10,11 GENTOO_CPUS=1 GENTOO_MEMORY_MB=4096 \
GENTOO_SSH_PORT=2250 scripts/launch-verified-root-vm.sh
```

Use an available pair of host CPUs and an unused loopback SSH port. The
private serial unlock helper supplies the separately held test key after
firmware starts; the launcher never reads it. The cloned ESP and varstore
are mutable during a boot, so inspect and repin them before another run.
For an expected seed refresh, retain the previous stopped ESP as a private
baseline. Compare the *entire* raw image, map every changed byte to the FAT
entries and seed file, recheck the EFI inventory and hashes on a read-only
mount, and run `fsck.fat -n` against a separately extracted partition image.
Only then record the new full-image SHA-256. A copied ESP and OVMF varstore
also copy entropy state. Reinitialize per-installation seeds and EFI secrets
before using such clones as independent installations.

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
the full-root trial. The
[physical kernel config gate](../scripts/verify-physical-kernel-config.py)
now has `--verified-root-backing files|partitions` to require these as
built-ins for a physical candidate; the file-backed layout also requires
built-in loop and Btrfs store support. A resolved
[AMD host-only candidate](../artifacts/physical-verified-root-kernel-gate-20261027.md)
passed that static gate, and an
[isolated build](../artifacts/physical-verified-root-kernel-build-20261027.md)
produced a matching bzImage and 13 signed modules. The current PAMD5B
normal kernel has dm-verity disabled. At that stage, no physical verified-root
UKI had been signed or booted; the later pre-pivot probe is described below.
The first physical-only build could not consume the current host's `.zst`
AMDGPU files. A [distinct zstd-enabled build](../artifacts/physical-verified-root-zstd-firmware-build-20261027.md)
passed the 14-file host hash/format gate; it still has not booted on the
physical GPU.
That kernel was later used in a
[normal Btrfs/LUKS UKI signing trial](../artifacts/physical-uki-signing-trial-20261027.md).
The signed trial initrd contains no physical verified-root manifest or hook;
this does not exercise dm-verity at boot.
The same physical-only bzImage later reached normal login through an
[emulated NVMe/LUKS/ext4 direct boot](../artifacts/physical-nvme-direct-boot-20261027.md).
That run did not use UEFI Secure Boot or the Btrfs verified-root profile.
A [follow-up VM UKI boot](../artifacts/physical-only-uki-nvme-secureboot-20261027.md)
did execute the physical-only kernel from an NVMe ESP under own-key OVMF
Secure Boot and reported strict SELinux Enforcing after pivot. It still
used a normal ext4 root, not a dm-verity mapping.
An additional [physical-profile signer run](../artifacts/physical-profile-own-key-nvme-boot-20261027.md)
booted that normal ext4 image under a separate disposable PK/KEK/db hierarchy
and confirmed exact live firmware anchors. It likewise did not enable a
physical verified-root opener.
The [offline physical candidate checker](17-physical-verified-root-candidate.md)
now accepts a separately pinned manifest and verifies a variable-size ext4
image and its complete dm-verity tree without the VM's fixed UUIDs or 32 GiB
geometry. A small real-image corruption test passed. That checker alone does
not bind a physical initrd or signed UKI to the manifest. A later
[own-key physical-profile NVMe probe](../artifacts/physical-verity-own-key-nvme-probe-20261027.md)
did bind the manifest to a separately pinned initrd and signed UKI. It reached
read-only dm-verity ext4 and strict SELinux Enforcing before pivot; a distinct
signed wrong-root-hash boot was rejected by the opener. The probe intentionally
stops before normal init and does not approve a physical service release.
A later [physical service trial](../artifacts/physical-verity-service-own-key-nvme-20261027.md)
reflinked the stopped encrypted VM image, staged the matching physical kernel
modules and a distinct ext4 UUID, sealed a new root hash and signed a separate
own-key UKI. It reached OpenRC login from read-only dm-verity root with
encrypted `/var` and `/home`, tmpfs `/tmp`, and a checked resolver bind.
Removing the resolver file only in another encrypted-state clone was rejected
before pivot. This remains a disposable VM-state layout. At that stage no
physical-host service release or postboot verified-root gate had passed.
A [live postboot follow-up](../artifacts/physical-verity-live-boot-gate-20261027.md)
then logged into the physical-profile service clone as confined `sysadm_t`
and checked exact own-key UEFI anchors, the running dm-verity/LUKS loop chain,
root hash, encrypted state mounts, audit counters and 13 signed modules. A
wrong independently supplied ext4 UUID failed. The gate's test transport was
an extra hash-pinned ESP directory; physical hardware and the release
promotion transaction remain unproven.

The VM trial UKI signs `rootfstype=ext4 rootflags=noload` while the UUID points
to the encrypted Btrfs image store. Its pre-mount hook replaces that root
with the dm-verity ext4 mapping. In a signed **no-hook** negative boot, Dracut
detected Btrfs but the kernel rejected `noload` for Btrfs, so the mutable
store did not mount as `/sysroot`. The [trial signing gate](../scripts/build-exported-uki.sh)
and [independent UKI verifier](../scripts/verify-signed-uki.py) require this
fixed fail-closed command line. This profile is VM-only. The physical normal-boot
signer has a separate [`verify-physical-initrd.py`](../scripts/verify-physical-initrd.py)
gate with an independent SHA-256 pin and rejects these VM trial hooks. Its
normal-root mode also rejects physical verity hooks; the separate physical
probe mode approves only the exact manifest and pre-pivot hooks. Neither mode
approves a physical verified-root service release protocol.

The [initrd approval gate](../scripts/verify-verified-root-initrd.py) now
runs in both the host signer and the independent postcopy UKI verifier.
`--verified-root-trial` selects the pinned `full-v1` initrd;
`--verified-root-service-trial` selects `service-v1`;
`--verified-root-service-v2-trial` selects the B candidate `service-v2`. The
[approval record](../config/verified-root/approved-initrds.json) pins the
complete compressed archive and the hashes and modes of the manifest,
opener, SELinux loader and boot hooks, and requires root ownership. It parses
the bounded zstd/newc archive, rejects duplicate or unsafe paths, compares
the embedded manifest with this repository and the signed storage UUIDs,
and checks the service hooks against the reviewed source files. A rebuilt
initrd needs an explicitly reviewed new approval record before signing. The
[negative signing trial](../artifacts/verified-root-initrd-approval-20261027.md)
confirmed that the no-hook image and a wrong profile no longer produce a
UKI. The B trial repeated the wrong-profile rejection. These are VM
approvals, not a physical-host signing profile.

## Decisions required before a physical trial

The [physical A/B release contract](20-physical-verity-ab-transaction.md)
lists the exact B-only code paths and the evidence required to make a
second signed service slot safely trialable.

- Choose and test a production block layout. The full trial mounted a
  complete Gentoo image and tree held as private files inside unlocked Btrfs,
  using read-only loops and dm-verity. Dedicated block volumes reduce file
  lookup complexity. The file-backed layout completed a normal VM service
  boot; dedicated volumes and physical storage remain untested.
- Define an authenticated boot manifest with exact LUKS UUID, filesystem
  identity, slot, data size, block geometry, hash algorithm, salt, root hash,
  and release. Bind it to a normal signed UKI and reject missing, duplicate
  or override parameters. Independently inspect the candidate's complete
  file-level change set before signing its new hash; the fixed VM B candidate
  now has a host audit gate, while a production build and review process is
  still missing. Keep private signing
  material off the candidate root and ESP.
- Turn the tested VM state split into a production profile. Provision and
  label `/var`, `/home`, swap and resolver state reproducibly; review the
  remaining boot AVCs and OpenRC warnings without weakening enforcement.
  Define an offline build, promotion and rollback path for the verified root
  and its policy before installing it on physical hardware.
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
attached disks; later trials kept those files inside disposable LUKS2
roots. Reflinked raw LUKS disk copies
retain the same key and UUID, so keep each clone isolated and never present
two copies to one guest. This is test encryption, not a full physical
disk-loss or live-tamper result.
