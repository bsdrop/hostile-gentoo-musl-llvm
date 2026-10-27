# Reflink and Btrfs slot handoff boundary · 2026-10-27

The repository already uses `cp -a --reflink=always` for disposable **stopped**
qcow2 images on the host's Btrfs filesystem. This is a fast copy-on-write
test fixture. Source and clone share extents until either file changes, but
the clone is a normal writable file. Its LUKS header, Btrfs UUID, GPT disk
and partition GUIDs, and installed UKIs start out identical. Reflinking a
live qcow2 without a coordinated snapshot does not yield a consistent VM
image. Both files still depend on the same host filesystem and device.

For the physical A/B handoff, the B root is a writable subvolume of the same
unlocked LUKS2/Btrfs filesystem as A. The offline rescue gate checks it at one
time; the A boot and ESP gate run later. Reflinking a B image or file would
only create another writable copy. It would not make the verified B bytes
immutable until the firmware boots B, nor would it cause the kernel to
authenticate those bytes at boot.

We tested a **disposable** subvolume in the running strict/Enforcing Gentoo
VM, leaving its existing A and B roots and all five pre-existing QEMU
processes running. The guest command was pinned to host CPUs 4 and 5 at nice
level 10. With the subvolume marked read-only, an ordinary file write failed
with `Read-only file system`. The privileged guest administrator then changed
the Btrfs `ro` property back to false and wrote the file successfully. The
temporary subvolume and mount were removed afterward. This demonstrates the
useful accident barrier and its limit under a privileged writer. No physical
firmware or host disk was modified.

In a separate disposable subvolume test, the `Generation` line from `btrfs
subvolume show` did **not** advance after a file write followed by `btrfs
filesystem sync`. Another test that toggled the read-only property did change
the reported value. We therefore do not use that field as a handoff seal or
claim it reliably detects all file changes. The physical design still needs a
reviewed immutable or verified root scheme, plus a tested rollback path,
before treating the two-boot process as a secured update transaction.
