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
The production topology check also refuses nested mounts below the target.
It permits the exact Gentoo merged-`/usr` links `/lib -> usr/lib` and
`/etc/os-release -> ../usr/lib/os-release` while rejecting other links in
reviewed paths. The module verifier was updated for strict SELinux: when
`modinfo` cannot read its private `user_tmp_t` snapshot, it labels only that
0700 temporary directory and 0600 module copy as `modules_object_t` and
retries. The PKCS#7 signature and complete module inventory checks still run.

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

## Running Gentoo VM trial

The running encrypted Btrfs Gentoo VM on host PID 3459779 supplied its real
PAMD5B A UKI, `@` root, LUKS2 mapper and 13 signed modules. The independently
retained export, db certificate and module path list were copied as **public
verification inputs** to the guest's `/run` tmpfs. SHA-256 pins were
`f6a7a709753e0b904920b04864b5eb4d7cb01aed5b65ab60eeff99e13f335646`
for the A UKI, `41ebc2a6b853f447ed53db2e8e47187ba6d013524443a92ca0812f306fe1b24e`
for the db PEM file, and
`cc10e31d3616550bdb2f1027769705773f57ba8920e2d359759216d215306725`
for the PAMD5B module build certificate. The installed kernel and config
matched export SHA-256
`03d3820a6b3924976dcf8ca54fad2864bf3c48917c6bdb130648874b7910fcaa`
and `2d6d65098de8e51ab20d7abb171bd8d2c507857664469b78597c6be1467e123a`.

Two real Gentoo integration issues appeared before the full pass. The first
version rejected the normal merged-`/usr` links as unsafe. After allowing
their exact in-root targets, the module verifier's `modinfo` call failed on
its private `/tmp` snapshot under enforcing SELinux. The snapshot's type
was `user_tmp_t`; the installed `.ko` used `modules_object_t`. A narrowly
scoped relabel of the private snapshot allowed `modinfo` to read it, and the
full root content and 13-module signature/index gate passed. The guest
installed `app-crypt/sbsigntools-0.9.5` and its needed Gentoo dependencies
to run the complete signed UKI gate. Its Portage `FEATURES=test` setting
initially ran Tcl tests that were denied local sockets by strict SELinux; the
trial package installation completed with `FEATURES=-test`, `-j2`, one emerge
job and the QEMU process pinned to host CPUs 4–5.

For the topology gate, a short-lived private mount namespace contained a
read-only **bind mount** of the real `@` root at a separate exact mountpoint.
The Virtio disk lacks a udev `/dev/disk/by-id/` alias, so a labeled tmpfs in
that namespace held one synthetic alias to its real `/dev/vda2` LUKS backing
partition. The checker inspected the actual kernel mount source, mapper LUKS2
UUID and sole slave, root and LUKS UUID aliases, and the Btrfs device list.
It completed the signed PE/UKI, root file, 13-module and topology checks:

```json
{"modules":"signed","release":"7.3.0-gentoo-u20261026PAMD5B-strict","root_subvol":"@","root_uuid":"e178575b-afd7-426d-bb56-c2e91ff4d52e","topology":"mounted-luks2-ro","uki_sha256":"f6a7a709753e0b904920b04864b5eb4d7cb01aed5b65ab60eeff99e13f335646"}
```

A separate namespace test bind-mounted a tmpfs directory underneath the
read-only target root. The new submount gate rejected it before file scanning;
the nested mount disappeared when that namespace exited.

The original running root remained writable through `/`; the read-only bind
mount and synthetic alias existed only for this trial. Thus the result proves
the full production-mode **code path on a real Gentoo VM** but does not prove
offline immutability or a physical by-id path. A separate offline target
root on actual hardware still needs the same checks before booting it.

## Mount isolation follow-up

The [subsequent mount-isolation gate](mount-isolation-gate-20261027.md)
requires the filesystem superblock itself to be read-only and excludes other
mounts of that filesystem in the verifier's namespace. It now **rejects the
read-only bind arrangement above**, so the historical pass is not a current
production-mode positive result. The signed UKI, root-content and module
checks from that run remain evidence for those components.
The [later DER bridge](db-enrollment-bridge-20261027.md) lets a physical
release-pair invocation carry the same enrolled-db DER pin as the firmware
and postcopy UKI checks.
