# Offline LUKS2/Btrfs release-pair trial · 2026-10-27

The complete production `verify-release-pair.py` gate passed in the running
enforcing-SELinux Gentoo VM against a **separate, inactive-before-inspection**
LUKS2/Btrfs volume. This is a release-content fixture with the reviewed
kernel, configuration, OS identity, fstab, SELinux configuration and all 13
signed PAMD5B modules. It is not a bootable full Gentoo installation and
does not establish physical-device or firmware support.

## Independent inputs and topology

The disposable 1 GiB loop image lived in the guest's `/run` tmpfs. A random
64-byte test passphrase stayed inside that guest. The image was opened as
`/dev/mapper/gentooshit-offline-pair`; its Btrfs subvolume `@offline` held
the 41 MiB minimal release tree. The new LUKS2 and Btrfs UUIDs were
`fc55bfac-6d36-4c76-8d2b-56cf495404d5` and
`bc6f2260-4f7d-422f-99fd-73e0f31ad9a0`. The reviewed release was
`7.3.0-gentoo-u20261026PAMD5B-strict`.

The preserved PAMD5B export was cloned on the host's Btrfs filesystem with
`cp -a --reflink=always`. Only its reviewed command line was updated for the
new UUIDs and `rootflags=subvol=@offline`; a new own-key **VM test** db
signature was applied to `Offline.efi`. Its SHA-256 was
`3ec533103fde7e2ce794a3bde6fa8de4317851c03d84a0d52149b2ed43c12d96`.
The db PEM and module build certificate file SHA-256 pins were
`41ebc2a6b853f447ed53db2e8e47187ba6d013524443a92ca0812f306fe1b24e`
and `cc10e31d3616550bdb2f1027769705773f57ba8920e2d359759216d215306725`.
The public export, signed UKI, db certificate and module path allowlist were
copied into the guest separately from the encrypted target; no signing key
was copied. The export's six SHA-256 manifest entries matched.

After populating the volume, the write mount was removed. In a private
mount namespace, the verifier mounted `@offline` **once** at
`/gentooshit-offline-pair` with `ro,noatime,subvol=@offline`. `findmnt`
reported VFS `ro,noatime` and Btrfs superblock `ro,seclabel,...`. The
loop-backed test disk had no natural `/dev/disk/by-id/` entry, so a
namespace-local tmpfs supplied a labeled alias to `/dev/loop0`. This alias
was for exercising the gate; it is not evidence for a stable physical disk
identifier. The mapper had exactly one slave, and the LUKS/root UUID udev
aliases and Btrfs device list pointed to the expected devices.

The gate returned:

```json
{"modules":"signed","release":"7.3.0-gentoo-u20261026PAMD5B-strict","root_subvol":"@offline","root_uuid":"bc6f2260-4f7d-422f-99fd-73e0f31ad9a0","topology":"mounted-luks2-ro","uki_sha256":"3ec533103fde7e2ce794a3bde6fa8de4317851c03d84a0d52149b2ed43c12d96"}
```

Two production-mode negative runs used the same fixture. Changing the
independently supplied root UUID to all zeros failed because no such udev
alias existed. Mounting the target writable and then remounting only the
VFS bind read-only produced VFS `ro,noatime` with superblock `rw,seclabel`;
the gate rejected it with `filesystem superblock remains writable`.

## Integration fixes and limits

The first genuine Btrfs read-only mount exposed a false rejection in the
shared mount-isolation helper. Btrfs may report a subvolume `stat().st_dev`
different from the mount record's `major:minor`; this VM reported `0:40`
and `0:38` respectively. The helper now selects the exact target record
from `/proc/self/mountinfo`, then uses that record's device identity to
find other mounts of the same filesystem. The writable-superblock and
alias checks remain in place.

Under strict SELinux, `modprobe --dirname` could not traverse the first
fixture mount beneath a private 0700 `/run` ancestor, and the copied root
had overly restrictive directory modes. Giving the fixture normal Gentoo
directory modes and labels and placing its mountpoint beneath `/` let the
module dependency-index check run. This was a fixture correction, not a
policy-wide allowance. The guest root mount has `private` propagation; no
test mount persisted outside the short-lived namespace.

The result checks signed bytes, release consistency, module signatures and
loader indexes, LUKS2/Btrfs topology and one read-only superblock in the
verifier's namespace. A privileged actor with raw block access or a mount in
another namespace can still modify the device. The trial does not validate
a complete boot, physical GPU/NIC input paths, real firmware Secure Boot
enrollment, offline custody of production private keys or a physical ESP.
No pre-existing VM was stopped for this trial. It used the already running
Gentoo VM pinned to host CPUs 4–5 with `nice -n 10`.
After the checks, the test mapper was closed, its loop device detached and
the guest's temporary image, passphrase, mountpoint and public inputs removed.
The signed test UKI and public export remain in ignored host trial storage.
