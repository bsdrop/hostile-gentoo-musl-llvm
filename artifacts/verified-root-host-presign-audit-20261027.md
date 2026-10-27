# Host pre-sign verified-root audit · 2026-10-27 UTC

The [A/B VM trial](verified-root-ab-reflink-trial-20261027.md) signed a B UKI
before its [logical content audit](verified-root-content-audit-20261027.md).
This follow-up adds a **host-side gate for subsequent B signatures**. It does
not retroactively approve the first B signature or establish trusted source
and build provenance. The profile and its fixed root hashes are VM-only.

## Input boundary

The isolated verified-A VM exposed its encrypted read-only A and B image
subvolumes. Its existing A files could not be read by the confined
`sysadm_t` SSH process because those backing files lacked usable SELinux
labels. A temporary Btrfs reflink snapshot of A was given
`mount_loopback_t`, made read-only, and used **only for export**. The original
A subvolume and its signed root hash were not changed. B already had readable
backing-file labels. SSH used the pinned guest host key.

The A ext4 image and both hash trees were copied into a private subvolume on
the host's LUKS-backed Btrfs filesystem. The B ext4 destination was created
with `cp --reflink=always A.ext4 B.ext4` on that same filesystem. `rsync
--checksum --inplace --sparse` then transferred B's changed blocks over SSH.
This avoids a second complete stored copy of the mostly identical 32 GiB
image. The SSH channel is transport; the host checks each received tree
against a pinned SHA-256 and recomputes each complete dm-verity root from the
received image and tree. It does not trust the guest's success report.

The host parser tools were extracted without system installation from signed
Arch packages. A private copy of the Arch keyring verified the detached
package signatures with full trust: `fuse2fs 1.47.4-1` by Christian Hesse
(`0429897DE5F3BDAC537A30696D42BDD116E0068F`) and `fsverity-utils 1.7-2`
by Christian Heusel (`F00B96D15228013FFC9C9D0393B11DAA4C197E3D`). The
package SHA-256 values were
`9bcf7e2543e7419ab2b3711e310d9e5dbff1141cdfc139a46c1796f2db328d90`
and `9d3a3f47a9145113e20ffabb4f044a827afe1583428659d2576a1ac757077bec`.
The auditor pins SHA-256 of the exact `fuse2fs`, `fsverity` and `libfsverity`
binaries it invokes. System `veritysetup`, `diff`, `rsync`, Python, FUSE and
their runtime libraries remain part of the trusted signer host. This run used
host kernel `7.2.11-1-cachyos`, `veritysetup 2.8.8`, `rsync 3.5.1` and GNU
`diffutils 3.12`.

## Sealing and independent audit

The two hash-tree files have host Btrfs fs-verity enabled and pass complete
SHA-256 reads. Both ext4 images and both trees are mode `0400` in a private,
read-only Btrfs snapshot. The [host auditor](../scripts/audit-verified-root-host-b-trial.py)
requires an encrypted Btrfs mount, a read-only bundle subvolume, exactly four
owner-only regular files of the fixed sizes, working fs-verity on both trees
and the pinned parser binary hashes. It validates the exact repository
manifests, both tree SHA-256 digests and both **complete 32 GiB dm-verity data
ranges**. The first pass reads the sealed snapshot. For inspection,
`fuse2fs` requires a file on a writable Btrfs subvolume despite a read-only
mount request, so the auditor reflinks each `0400` image into a private
temporary directory on the same encrypted filesystem. It verifies those
exact reflink views against the pinned dm-verity roots after inspection,
then removes them. The hash trees remain in the sealed snapshot.
The first direct `fuse2fs` attempt on the read-only snapshot failed with
`Read-only file system; Please run e2fsck -fy`. A host `e2fsck -fn` found A
clean. A mode-`0400` reflink of that same image in a writable private
directory mounted successfully with `ro,norecovery` and exposed the original
`shadow_t` label, so the auditor uses that read-only view and verifies its
complete dm-verity root afterward.
The first coded clone attempt also failed closed: a 1 MiB subprocess
file-size limit meant for diagnostic output applied to `cp`'s 32 GiB reflink
ioctl. The clone call now keeps bounded captured output without that file-size
limit. A 32 GiB reflink using the corrected call passed the owner, mode and
size checks. No failed attempt produced a UKI.

The auditor mounts those A/B reflink views through `fuse2fs` with
`ro,norecovery,nosuid,nodev,noexec,fakeroot`. It checks the mount source and
flags, then requires a complete byte comparison to find only the reviewed
`usr/lib/os-release` append. `rsync -aHAXn --delete --numeric-ids` checks the
ordinary metadata and hardlink layout. Because nonroot `rsync -X` does not
cover every `security.*` xattr, a separate walk checks every exposed xattr
(including SELinux labels and ACLs), type, mode, owner, group, size, mtime,
ctime, device number, link count, symlink target and hardlink topology. The
release file alone may change size, mtime and ctime; its exact new bytes are
checked. The trees' fs-verity measurements and the read-only subvolume
property are rechecked after inspection.

[`build-exported-uki.sh`](../scripts/build-exported-uki.sh) now requires the
sealed bundle and parser paths for `--verified-root-service-v2-trial` and
executes that audit before it calls the UKI signer. It rejects audit options
for every other profile. The tests cover a missing or incomplete bundle
request. A separate ext4 fixture changed only `security.selinux` and the
host metadata walker rejected that change while accepting identical images.

## Failed full-image fs-verity experiment

The first sealed bundle enabled fs-verity on all four files. Its measurements
were stable, but the host `veritysetup verify` failed on both images with
`EIO`. The host kernel logged `fs-verity ... FILE CORRUPTED` for image reads,
including A at offset 4 MiB. A reflink clone of each image without the
fs-verity flag shared the **same Btrfs data extents** and passed a complete
32 GiB dm-verity verification against the original signed A/B root hashes.
After a full verification and filesystem sync, enabling fs-verity again on a
fresh A reflink produced the same fs-verity measurement
(`94048f167b7fdc8167c883862d7efbf15502a0110fe08a46019bd6a1f452bec3`)
and the same read
failure. A separate 64 MiB sparse ext4 fixture did *not* reproduce it.

This evidence isolates the failure to the fs-verity path on this
`7.2.11-1-cachyos` host for these large sparse, shared Btrfs files; it does
not establish a general upstream
kernel bug or a physical media fault. The failing encrypted bundles were
retained for diagnosis. The reviewed signer path uses the working tree-file
fs-verity plus a read-only Btrfs snapshot and two full dm-verity passes for
the ext4 images. It fails closed on a read error. This exception must be
retested on any different kernel, filesystem or physical host before using
fs-verity for large image files there.

## Observed result

The signer rejected a B attempt with no audit bundle (exit 2, no UKI). The
first full-image fs-verity bundle failed during host verification and also
created no UKI. Reflink clones of the same A and B image extents without that
fs-verity flag each passed a complete `veritysetup verify`. The second bundle
keeps the large images unmodified and protects its hash trees with fs-verity.
After B delta transfer, B had 2.64 GiB exclusive and 17.61 GiB shared extents
in a 20.25 GiB allocated image. The two exported hash trees matched their
independently pinned SHA-256 digests:

- A: `f9c0ab29b5d1a34d057f6bd575d5604db194377801de59ea71d82d3108e101fd`
- B: `1779e3808ad6cbf0a87dff204a29c2512e0c4dd885413ac284493c433a96de2c`

Their working host fs-verity measurements were A
`8026a28b7586774038872fbae7374e7b3639c478dc8382d10c10b5d5ac71ff3f`
and B
`08a9c770db38ad4e773849e54d84a01907ffbe5112c57d856b4b71f5fb3a35eb`.
The first complete host audit passed: it compared every file byte, checked
metadata for **742,152 entries**, and verified both exact inspected reflink
images against the pinned A/B dm-verity roots. It found only the reviewed
`usr/lib/os-release` append. The old and new file SHA-256 values were
`e71e9336b233dd41c01a09006f787d1ab8a3caaf7ac302e7cd590f02fdceb309`
and `785931a2f2fefc96e46e961e738d46a4bb7c07fd8ab275cb8d850cf05a273c4b`.

That signer invocation then exited 127 before creating a UKI. The Bash
signer file was edited while the long-running Python audit subprocess was
active; when Bash resumed it attempted a `-fuse2fs` command absent from the
current source. The in-flight edit is the likely cause. The current source
passes `bash -n`, all 123 unit tests and the repository checker. A second
attempt reached the last `/var` content comparison, but its interactive tool
session closed. A later process check found no signer, no UKI and no final
audit result. Its unmounted, private temporary reflinks were removed. A
third attempt ran as a detached user systemd service. It started on CPU cores
4-5; its workers were moved sequentially to less busy cores 10-11, with each
worker's affinity limited to two cores.
That run independently repeated the complete audit, including the dm-crypt
device-type check, found the same single changed file and **742,152** checked
entries, and exited successfully after signing. The first complete audit
result is retained as separate evidence; neither interrupted signer attempt
is treated as a completed signature.

The new VM B UKI is `0600`, 24,145,784 bytes, SHA-256
`044ac65f778f81eac2a368ae8e6ad742758ee80268fb915ef4f750894a24b0a3`.
After `source scripts/secure-tool-env.sh`, the separate
[`verify-signed-uki.py`](../scripts/verify-signed-uki.py) accepted the pinned
UKI and own-key db certificate, checked its PE signature and sections against
the six reviewed exports, and rechecked the bzImage and `service-v2` initrd.
It reported the same UKI SHA-256, db certificate SHA-256
`41ebc2a6b853f447ed53db2e8e47187ba6d013524443a92ca0812f306fe1b24e`
and DER SHA-256
`34c2ece77113299ee7559664b2c46f30caaa333c75f091c6b6ec6183c95917b5`.
The signed artifact remains in the private VM trial directory; this follow-up
did not install it to an ESP or repeat a guest boot. A separate
[isolated boot follow-up](verified-root-host-audited-boot-20261027.md) later
put this exact UKI on a cloned ESP and observed B and the return to A.

## Limits

This is an independent host inspection of a **fixed VM candidate**. The
candidate's B root hash had already been approved in an earlier experiment;
the new gate applies to future signatures. A malicious or defective signer
host, parser, kernel, build input or key custodian can still defeat it. It
does not solve update atomicity, anti-rollback freshness, physical watchdog
behavior, home-key separation in this verified-root profile or hardware
bring-up. The imported images contain private guest state and must remain on
encrypted, owner-only storage.

The current images carry four complete `/usr/src` kernel trees and populated
`/var/cache` and `/var/db` contents. A separate writable `/var` hides the
embedded `/var` contents at boot, but the verifier still must inspect them.
A future build should keep only the required labeled mountpoints in the
verified root and decide explicitly whether developer source trees belong in
that root or in separately labeled development state. This candidate is
audited in full as exported.
