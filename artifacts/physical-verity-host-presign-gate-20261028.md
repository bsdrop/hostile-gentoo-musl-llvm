# Physical service B host pre-sign gate · 2026-10-28 UTC

The first [physical service B signature](physical-verity-service-own-key-nvme-20261027.md)
predated the [complete guest content audit](physical-verity-service-full-content-audit-20261027.md).
This run established the same complete delta **on the signing host** and
made it a mandatory gate in `build-exported-uki.sh` for any subsequent
`--physical-verity-service-trial` signature. It did not issue a new UKI.

## Export and sealed inputs

A stopped copy of the separate-media physical service VM was booted with
its own-key OVMF varstore, NVMe ESP and LUKS root, plus a disposable third
NVMe export disk. It used 2 vCPUs on host CPUs 10–11 at nice 10, no guest
network, and left the pre-existing server VM running. The guest reached
strict SELinux Enforcing as `sysadm_t`; `BootCurrent=0004` selected its
signed physical service B UKI. The candidate B subvolume remained
`ro=true`. The guest copied `root.ext4` and `root.hash` to the export disk,
unmounted it and shut down normally. A temporary keyslot on only the VM
clone was removed afterward; the original binary key still unlocked it.

The host attached that disk read-only, confirmed the mount was read-only at
both VFS and superblock levels, then checked the full candidate data SHA-256
`e28118aabd66bbc5a45e8e2d398bb35f3dba867e9a3cf0d158c3daf668621104`,
tree SHA-256
`30c584daacf45e15fe17055cf35a78782e43032f63b5162de5c5f444860f623f`,
and all 8,388,608 data blocks with `veritysetup verify` against root hash
`e35b193c9e0ec37b100f2634da56b717a591057f159eff032628b116a4656e3c`.
The host detached the export disk after copying its files. The export disk
was transport; its bytes were not taken as an authority.

The private host bundle on encrypted Btrfs contains exactly five mode-`0400`
files: the previously sealed VM service-v2 B ext4 image and tree, exported
physical B image and tree, and the independently reviewed physical module
tar. Its subvolume is mode `0700` and `ro=true`. Host fs-verity protects
both trees and the module tar. Their measurements were, respectively,
`08a9c770db38ad4e773849e54d84a01907ffbe5112c57d856b4b71f5fb3a35eb`,
`49665d587b5829f7c0200e9853e1def8ff91cc5c41932d7d285288e250f3c98a`
and `fa7915b37564c279b5275fe7a1f5ef76874d8436e7255af47c1f543c3e4ddaec`.
The large image files use complete dm-verity passes because this host's
fs-verity path returned EIO on earlier large sparse image experiments.

## Complete host result

[`audit-physical-verity-host-presign.py`](../scripts/audit-physical-verity-host-presign.py)
accepted the independently pinned physical manifest SHA-256
`d4073344b6484f97e96b9c14cf2d88d03e42aa986d0f8eeba7fa8e0489af7df3`.
It checked the old and new 32 GiB data ranges against their distinct pinned
dm-verity roots before mounting image reflinks through read-only `fuse2fs`.
The complete `diff -qr --no-dereference` output was exactly the two reviewed
file changes and one added module tree. The complete `rsync -aHAXn` output
was exactly 50 expected lines. Its independent walk compared **742,152
common entries**, including full xattr values, SELinux labels, ACLs,
symlinks, hardlink topology and directory membership. It checked all 47
module archive entries, then verified both 32 GiB reflink views against the
pinned roots again. It remeasured the fs-verity files and rechecked the
sealed bundle. The run exited 0; its private JSON report SHA-256 is
`b0e5b4156540da7bd13156dfc339f4d7dc7d03029ffd53b685ee5ec1cb471996`.
Its error log is empty. No FUSE audit mount, image view or host loop device
remained after the run.

The first host run failed closed after the old 20-minute `diff` timeout;
it produced no success report. The FUSE comparisons on this two-core host
were slower than the direct guest mounts. The first successful run allowed up to two
hours per comparison while keeping the 1 MiB output cap and exact output
requirements. It took about two hours and twelve minutes. After it
had started, the dependency loader was strengthened to hash exact source
bytes *before* compiling them, preventing an unreviewed source or poisoned
bytecode from executing first. That loader change was covered by focused
tests; that first successful full-image run used the preceding loader revision
and the same content comparison logic.

A second **complete** host run used the strengthened loader from the start
under `python3 -I`. It again accepted all 742,152 common entries, 47 module
archive entries and both complete 32 GiB dm-verity ranges before and after
FUSE inspection. It exited 0 with an empty error log and the **same** report
SHA-256, `b0e5b4156540da7bd13156dfc339f4d7dc7d03029ffd53b685ee5ec1cb471996`.
The new-image FUSE metadata walk paused for several minutes with one pending
request, then resumed without intervention; the two final verity passes
completed. Its old/new FUSE mounts and temporary reflink views were gone
after exit, and the source bundle remained `ro=true`. A queued new-key B
signer has started its **own** mandatory repeat of this gate; that signature
is not claimed here.

## Signer gate and limits

The physical service signer now requires the sealed bundle and pinned
`fuse2fs`, `fsverity` and `libfsverity` paths, then invokes the host auditor
before `build-uki.sh`. A real physical B export passed kernel config,
embedded kernel config and initrd checks, then was rejected for a missing
audit bundle; no output UKI was created. The complete Python suite passed
168 tests, `check-repo.py` passed, and the README AI disclaimer digest stayed
`70a7138139d95c96d4748134fc4ca100497e7ac97facaf142bf9194d2a573c12`.

A further host negative control reflinked only the five files into a
disposable encrypted Btrfs subvolume, flipped one byte of the copied module
tar at offset 1024, then made a private read-only snapshot. The altered tar
had SHA-256
`cff90b2d8e5f728843c036a48d53a11c26b56c6c289e04098e8e2b24e3658334`.
The final `python3 -I` host auditor exited 1 with `module archive differs
from independently reviewed tar` and wrote no success report. Both
disposable negative-control subvolumes and their reflinked files were
removed afterward; the original sealed five-file bundle remained `ro=true`.

This is a fixed trial with pinned old/new roots, manifest, module archive
and parser sources. It does not certify source or compiler provenance,
approve a new production signature, test physical Intel/AMD/NVIDIA hosts,
or provide automatic A/B rollback. A future release needs an independently
reviewed manifest and new pins before this gate can authorize signing.
