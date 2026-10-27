# Signed UKI and root release pair · 2026-10-27

Added a read-only file-content gate that verifies a signed UKI and compares
its independently named release with one target root tree. It requires one
matching fstab root UUID, filesystem and direct Btrfs subvolume; strict
SELinux settings; exact copies of the exported kernel, config and OS
identity; and the corresponding installed module release. For a modular
kernel it verifies every `.ko` against a pinned build certificate, exact
module path allowlist and depmod loader indexes. A module-free root must
contain no `.ko` files and supplies no signing certificate.

## Trial

- Copied the preserved `7.3.0-gentoo-strict` Gentoo module release into a
  temporary root with `cp --reflink=always` on the same Btrfs filesystem.
  `depmod` regenerated indexes for the temporary root. The existing module
  verifier accepted all **11** signed in-tree modules.
- Built a disposable UKI from the matching preserved kernel, config, initrd,
  release and OS identity. Its command line used the current reviewed strict
  ext4 template with the trial's LUKS and root UUIDs. The own-key VM test db
  signed this image; it was never published to an ESP or booted.
- `verify-release-pair.py --file-only` passed the complete temporary combination, then
  failed when the root fstab UUID was changed to the LUKS UUID and when the
  module directory was moved to a different release name. Unit tests
  reject a different Btrfs subvolume, duplicate root entry, permissive or
  duplicate SELinux mode, stray compressed module and absent matching
  module release.
- Temporary UKI and root tree were removed. Work ran under host CPUs 4–5
  with `nice -n 10`; all pre-existing VMs remained running.

## Mount topology follow-up

The production CLI now requires a read-only mountpoint and explicit mapper
plus stable `/dev/disk/by-id/` backing path. It checks mount source, filesystem
and Btrfs `FSROOT`, the active device-mapper LUKS2 UUID, exactly one slave,
and the root/LUKS UUID aliases. It compares the topology again after scanning.
Only `--file-only` permits a copied directory without those claims.

On the present host, a read-only observation of the *running host's* Btrfs
root confirmed that mountinfo, the active LUKS2 mapper, its single NVMe
backing partition, the filesystem UUID and `@` subvolume agree. The same
mount was **correctly refused by the production gate** because it is `rw`.
This verifies the parser against a real kernel/device-mapper state but is
not a Gentoo physical boot and did not remount or change the host. A positive
production-mode run against an offline read-only Gentoo root is still needed.
The mount lookup uses the exact mountpoint mode described by
[`findmnt(8)`](https://man7.org/linux/man-pages/man8/findmnt.8.html); the
device-mapper name and UUID are kernel-visible identifiers documented in the
[device-mapper interface](https://docs.kernel.org/admin-guide/device-mapper/dm-uevent.html).
