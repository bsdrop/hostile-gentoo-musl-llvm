# Encrypted A/B UKI cross-version trial, 2026-10-26 UTC

This trial used a disposable reflink clone of the encrypted A/B guest and a
separate clone of the plaintext kernel-build guest. The original images were
unchanged. One project VM ran at a time, with two vCPUs, host CPU affinity
4–5, and nice level 10. The unrelated host libvirt guest stayed running.

## Distinct kernel payload

The known A slot remained `7.3.0-gentoo-strict` with SHA-256
`0092f01e47eded3e802bf7ce6d0159f7397b6c4adf40652411f19390c8750693`.
The previous B slot had SHA-256
`f41709a92b3fd7e7279216ab3b85b6b1dc89c2248506c70c5a6ccf7d6b61ef49`.

A Gentoo live ISO mounted the plaintext source disk read-only and unlocked the
encrypted clone with a host-held test key. `stage-versioned-kernel.sh` copied
the new kernel, config, complete build tree, and module metadata as a distinct
`7.3.0-gentoo-u20261026M-strict` release. The old release and both old UKIs
stayed in place. The new kernel's config has zero `=m` entries; its module
tree has no `.ko` files. The live guest built a release-specific dracut
initramfs, checked its crypt and SELinux modules and sensitive-file inventory,
then exported only public UKI inputs to tmpfs. The host verified their hashes
and signed a new B UKI with its own db key. The new B SHA-256 is
`ff74935b6b765fcf1d97181a80ef0d121a2e18f395962f19d87d0a62db7856a9`.
The signing key and LUKS key were not copied into the encrypted root or UKI.

The live ISO shut down after unmounting both guests and closing cryptroot.
Its QEMU process exited; the launcher reported a shell parser error after
QEMU exit because its file was edited while the shell was still running.
The current launcher passes `bash -n`. `qemu-img check` on the destination
passed before its boot trial.

## Boot selection and rollback

The encrypted clone booted A with own-key Secure Boot, LUKS2 root, strict
SELinux Enforcing, and kernel taint 0. `publish-uki-slot.sh` required the
known A, old B, and new B hashes, verified the current firmware entry and
encrypted root, and replaced only inactive B through a synchronized temporary
file and rename. A remained the default and removable fallback. The full
`verify-secure-guest.sh --ab` passed with zero failures. The A release had 11
signed modules installed, none loaded; their VM-specific alias-autoload
blacklist passed `verify-vm-module-policy.sh`.

With `BootNext=0008`, the new B booted as
`7.3.0-gentoo-u20261026M-strict`; `BootCurrent=0008`, BootOrder still began
with A (`0007`), strict SELinux was Enforcing, cryptroot was mounted, taint
was 0, and zero modules were loaded. The full secure-guest verifier passed
with zero failures using B's release-specific build tree. The module verifier
found zero `=m` options, installed `.ko` files, and loaded modules. A normal
reboot consumed BootNext and returned to `7.3.0-gentoo-strict` on A, again
Enforcing with taint 0; its full secure-guest and module checks passed.

A second B trial was promoted by placing Boot0008 first. A further reboot
selected B by default. Explicit rollback placed Boot0007 first; the next
reboot selected A and the old kernel again. The test guest then shut down
cleanly. Final `qemu-img check` found no image errors, the OVMF varstore
still contained the project's own PK/KEK/db, and no project VM remained
running.

## Limits

This proves boot selection and kernel rollback for this VM clone. It does
not snapshot mutable userspace, automatically detect a hung guest, prevent
rollback to an older *signed* vulnerable UKI, or prove behavior on physical
firmware and Intel/AMD/NVIDIA hardware. The module-free B profile is for the
known virtio VM; it retains `CONFIG_MODULES=y` and an external-module trust
certificate. The blacklist on A prevents alias autoload only, not direct
insertion of a correctly signed module.
