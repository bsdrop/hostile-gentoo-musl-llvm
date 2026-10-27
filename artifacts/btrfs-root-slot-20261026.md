# Signed Btrfs root-slot trial · 2026-10-26 UTC

## What changed

The running disposable own-key Secure Boot/LUKS2/Btrfs VM already had two
signed UKI slots but both selected the same `@` root. This trial gave B a
separate writable root subvolume, `@trial`, while A kept `@`. The QEMU process
and the other two Gentoo VMs stayed running; all remained nice 10 and affined
to host CPUs 4–5. The host's physical disks and UEFI variables were not
modified.

The host signer now accepts `--root-fs btrfs --root-subvol @NAME`. It permits
only a direct top-level `@NAME` (or the original `@`) and still compares the
**entire** exported command line against the reviewed Btrfs template after
UUID and subvolume substitution. `--root-subvol ../escape` was rejected before
signing. The secure guest verifier now requires the mounted Btrfs FSROOT,
signed `rootflags=subvol=...`, and `/etc/fstab` root mount to agree, while its
single-UKI mode remains pinned to `@`. In A/B mode the verifier also checks
that `BootCurrent` points to an active A or B entry on this ESP; the caller
pins B's expected root with `GENTOO_UKI_B_ROOT_SUBVOL=@trial`.

## Root and UKI preparation

From a healthy A boot, a Btrfs snapshot of `/` created the top-level `@trial`
subvolume. The separate `@swap` mount was not included. The snapshot's
`/etc/fstab` root entry was changed from `subvol=@` to `subvol=@trial`; a
root-only file contained `B trial root`, while its original A counterpart
contained `A original root`. The fstab and marker retained their expected
SELinux xattrs. This was an **online** root snapshot; no application-specific
quiescing or database consistency claim is made.

The host made a private reflink copy of the already static, verified UKI
export. Only `boot.cmdline` was changed to end in
`rootfstype=btrfs rootflags=subvol=@trial ro`; the six-file manifest was
recomputed. [`build-exported-uki.sh`](../scripts/build-exported-uki.sh) checked
the embedded bzImage config, release, manifest, Btrfs driver, and exact
command line, then signed and rechecked the PE sections with the project's
own db certificate. The new signed B SHA-256 was
`2df16551b1b2c7050872d7aa451ec1bd9a75cfd85e2860bf17d0c3b72bc9dd03`;
its `.cmdline` SHA-256 was
`f932dc123a505bffe3c551168166d1c5f9380a1443bb1dd15f5cbfe7ce46f3b6`.
A remained
`f6a7a709753e0b904920b04864b5eb4d7cb01aed5b65ab60eeff99e13f335646`.

The signed B was transferred into guest tmpfs and
[`publish-uki-slot.sh`](../scripts/publish-uki-slot.sh) replaced the previous
B only after checking the current A boot, secure firmware state, encrypted
root, ESP path, staged file mode and all three pinned hashes. The removable
fallback stayed identical to A. The A/B guest verifier reported zero failures
before setting one-shot `BootNext=0008`.

## Boot and isolation evidence

On the B trial boot, `BootCurrent=0008`, the default BootOrder still began
with A's Boot0007, and `findmnt /` reported
`/dev/mapper/cryptroot[/@trial] btrfs /@trial`. `/proc/cmdline` contained
`rootflags=subvol=@trial`; `/etc/fstab` matched. The B marker was visible.
The full secure-guest A/B verifier and hardware-candidate verifier reported
zero failures; strict SELinux remained enforcing and the separate encrypted
8 GiB Btrfs swapfile was active.

The latest verifier was rerun from B with the pinned `@trial` expectation and
passed. Deliberately passing `GENTOO_UKI_B_ROOT_SUBVOL=@` made the root-layout
check fail. The same updated verifier passed on the older ext4 A/B guest.

A file created while B was running was visible in B. The next normal reboot
used Boot0007 and mounted `/dev/mapper/cryptroot[/@]`; A still showed its
original marker and **did not contain** B's new file. Both verifiers again
reported zero failures, encrypted swap was active, and kernel taint was 0.
A subsequent read-only mount of `@trial` confirmed B's new file persisted
there. The test mount was unmounted. The VM remains running from A.

## Boundary

This establishes separate Btrfs root contents selected by signed UKI
command lines and one-shot fallback in this VM. Both slots use the same
PAMD5B kernel and initramfs; a cross-version kernel/package update is still
untested on these root slots. The ESP and `@swap` are shared, and this online
snapshot did not coordinate databases, user homes, or package transactions.
It does not prove application-consistent rollback, automatic recovery after
a hang, anti-rollback, or physical motherboard behavior. A production update
needs a quiesced snapshot or a documented application-consistency policy,
versioned kernel/module payloads, and tested recovery media.
