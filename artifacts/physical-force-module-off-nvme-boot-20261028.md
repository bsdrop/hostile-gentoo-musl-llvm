# Force-off physical kernel on emulated NVMe · 2026-10-28 UTC

This is a **direct Linux kernel boot** of the clean
[Gentoo 7.3 physical-only build](physical-force-module-off-clean-build-20261028.md).
QEMU `-kernel` bypassed UEFI Secure Boot and UKI signature verification.
The source qcow2 was stopped, passed `qemu-img check`, and was reflinked
into a separate private trial with initially zero exclusive extents.
Only that clone ran, on 2 vCPUs/4 GiB, host CPUs 10–11 and nice 10;
the unrelated server VM kept running. The root disk was exposed as NVMe,
with an emulated xHCI USB keyboard and no Virtio disk or guest NIC.

The launcher pinned the clean `bzImage` SHA-256
`e9a5fb2a224bfb627e311804984f750f9c286287199ab37cce19306bfca8484e`
and **matching-release** Dracut ext4/LUKS/SELinux initrd SHA-256
`367d82d4a7de2988a79a71d267b3ed03cbb2c786e436d4e1fcf25b2d0d9c2be7`.
The initrd was built under a private, labeled `gentooshit_dracut_tmp_t`
workspace in an Enforcing guest. Dracut exited 0; its log SHA-256 was
`baf53f7d0f6c7f795fe92f965ccb24db4e1db045015545fc1ead84c187db9942`
with no warning/error/failure text. The host
[initrd gate](../scripts/verify-physical-initrd.py) inspected the exact
11,229,528-byte copy: 983 members, `crypt`, `selinux`, `rootfs-block`, no
VM/Btrfs/systemd/resume Dracut modules, and required device nodes. The
build guest had audit enabled/lost/backlog `1/0/0` with no AVC query match.

The reviewed direct-boot command line had SHA-256
`219958a2293d4dcb0f2fcc22030206bf0110410976d2b03d4855ce8d67fd8720`.
Its independently checked LUKS UUID was
`506514ef-8692-449b-9ee6-6d6114f2160e` and ext4 root UUID was
`7562d444-b585-4afb-9228-09dfa5e1965f`. A private test key was submitted
through the serial socket without recording the echoed stream. The boot
reached the OpenRC login prompt and accepted a
`sysadm_u:sysadm_r:sysadm_t` root login. The running release was exactly
`7.3.0-gentoo-u20261028PAMD4HVZC-strict`, `/` was the ext4
`/dev/mapper/cryptroot`, SELinux was Enforcing, audit was enabled with
lost/backlog `0/0`, and both forced module Kconfig options were absent from
the running embedded config. Kernel taint remained 0.

The signed in-tree `r8169.ko` loaded through ordinary `modprobe` and
unloaded through `modprobe -r`, both exit 0, with taint still 0. A temporary
copy with one changed byte in the **appended signature** was then rejected
by `insmod` with `Key was rejected by service`; it was never loaded and was
removed. This tests the live signature-enforcement path without modifying
the reviewed module bytes. It does not exercise a physical Realtek NIC.

The root login's default `umask 077` had made `modules_install` create
module directories `0700` and regular files `0600`. The exact trial tree
contained only the 13 reviewed `.ko` files, public `modules.*` indexes and
one build symlink. In this disposable clone, all real directories were set
to `0755` and public regular files to `0644`; SELinux labels remained
`modules_object_t`/`modules_dep_t`. Normal signed load/unload still passed,
the tampered copy was absent, and taint stayed 0. A future release build
must explicitly normalize and verify these public-file modes without
changing any module-signing private key.

The direct-boot audit log did contain **two nonfatal AVC denials**: a
`local_login_t` read of OpenRC's `initrc_state_t` tmpfs directory during
login, and `cryptsetup` in `lvm_t` requesting `getsched` on itself during a
later manual `luksUUID` check. Login and UUID lookup succeeded. No policy
allow rule was added solely to silence these denials; their practical
impact still needs review before physical deployment. Audit `lost=0` is a
counter, not a claim of zero denials.

The guest shut down through OpenRC; QEMU exited 0. Both stopped source and
trial qcow2 passed `qemu-img check`. The trial had 1.09 MiB exclusive and
27.52 GiB shared Btrfs extents at stop, and `/home` had 71 GiB free.

This proves a direct NVMe/LUKS/strict-SELinux boot of the new kernel and
its live signed-module behavior in QEMU. A signed UKI, own-key UEFI boot,
dm-verity A/B release, validly signed failure recovery, real AMD GPU/NIC,
and Intel/NVIDIA hardware still require separate evidence.
