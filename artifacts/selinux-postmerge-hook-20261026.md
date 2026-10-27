# SELinux labels after live Portage merges · 2026-10-26

An enforcing PAMD5B VM installed `sys-fs/btrfs-progs-7.3` and left two udev
rules with `portage_tmp_t`; udev logged denied `getattr` operations. The
guest verifier's old `find -context` pattern missed them. The corrected
verifier rejects a deliberately mislabeled rule, and restoring the rule to
`udev_rules_t` returns it to a passing state.

The global [Portage bashrc](../config/etc-portage/bashrc) now uses the
`post_pkg_postinst` phase hook. When SELinux is loaded on the live root, it
reads the installed package's VDB manifest, enumerates its files and
directories with `qlist`, and applies `restorecon` to existing paths. It
fails the merge if the manifest or relabel operation fails. It skips an
alternate Portage root and a disabled policy; the installer retains its
separate final `setfiles` pass. Empty `CONTENTS` files are valid for virtual
packages and are handled without relabel work. Gentoo documents the
[`post_pkg_postinst` hook](https://wiki.gentoo.org/wiki/Handbook:PPC/Portage/Advanced).

Evidence in the 2-vCPU PAMD4 guest:

- Before the fix, the updated verifier rejected a udev rule deliberately
  changed to `portage_tmp_t`.
- A direct hook test changed `/usr/include/btrfs` to `portage_tmp_t`; the
  hook restored its `usr_t` label. This caught an initial implementation
  error where `qlist`'s default output omitted package-owned directories.
- An actual `sys-fs/btrfs-progs-7.3` remerge invoked the hook. Its Portage
  phase log (`/var/log/portage/sys-fs:btrfs-progs-7.3:20261026-150301.log`)
  records the hook message and seven `Relabeled` entries, including shared
  library symlinks. `matchpathcon -V` passed for every recorded package
  file and directory afterward.
- `virtual/libiconv-0-r2` has an empty VDB `CONTENTS`; an actual remerge
  completed with the hook installed.
- The final `verify-guest.sh --hardware-candidate` run reported zero
  failures with SELinux Enforcing.

This hook corrects paths recorded for the merged package. It does not replace
a whole-system relabel after policy migrations or recover files created by
an unrelated service under the wrong context. The periodic security sweep
still performs a full persistent-filesystem relabel after an applied update.
