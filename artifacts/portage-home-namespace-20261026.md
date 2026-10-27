# Portage home-path isolation trial · 2026-10-26 UTC

The fresh separate-`@home` LUKS2/Btrfs guest booted with the project's own
Secure Boot keys and SELinux `strict`/`Enforcing`. Its `/home/desktop` was
`0700` and correctly labeled, but `sesearch` showed an installed rule granting
`portage_t` broad `file_type:file` read access; another rule grants
`portage_t` `dac_override` and `dac_read_search`. The home mount and Unix
modes therefore did not establish a boundary against a privileged package
merge. The existing home verifier's claim was narrowed to mount, login,
label, and SSH behavior.

The first `unshare --mount` probe failed because its default propagation
change attempted `mounton` over `/`, denied by strict SELinux. With
`--propagation unchanged`, changing only `/home` to a private mount and
overmounting it with empty tmpfs worked. That alone was insufficient:
`/proc/1/root/home/desktop/.ssh/authorized_keys` still existed through the
host PID namespace. A second probe added `unshare --pid --fork` and a new
private procfs. Both the normal home path and `/proc/1/root/home` were then
hidden, while the outer guest's `@home` mount remained intact.

[`emerge-without-home.sh`](../scripts/emerge-without-home.sh) applies those
steps on a reviewed separate-home root and refuses to start Portage unless
both paths are hidden. It also rejects another visible Btrfs top-level or
`@home` mount. The installed `/usr/local/sbin/gentooshit-emerge` copy was
root-owned, `0700`, and `bin_t`. It ran `emerge --version` and a binary-only
`-pK --oneshot sys-fs/btrfs-progs` dependency preview successfully. During an
actual binary reinstall, `/proc/PID/root/home` for the running `emerge`
process reported `tmpfs`; the desktop authorized-key path was absent there,
while the outer guest still reported `/@home` at `/home`.

The real `FEATURES=-test gentooshit-emerge -K --oneshot sys-fs/btrfs-progs`
reinstall completed with exit 0. Portage ran its post-merge SELinux relabel
hook, and `btrfs-progs v7.3` remained installed. The desktop authorized-key
SHA-256 stayed
`da1097cd4252c98c48aaf41786912a468870f0350ae74b8531c99fd7ec3000ae`.
After staging the final wrapper and verifier in the guest, `--check` and
`verify-secure-guest.sh` both passed; the latter reported **0 failures**.
The wrapper refused four negative probes: starting with the working directory
inside `/home`, inheriting an open home file descriptor, an alternate
top-level Btrfs mount, and a missing `@home` mount. Each probe left the outer
`@home` visible and its key file intact.

This is a reduction in ordinary path exposure, not confinement of malicious
root package code. The already-unlocked Btrfs block device is still visible
to privileged code in the namespace, and the installed `portage_t` retains
`sys_admin` and DAC bypass. In a separate private namespace, a trusted
`sysadm_t` root shell mounted the same already-unlocked `/dev/mapper/cryptroot`
with `subvol=@home` at `/mnt/btrfs-top` and read the test key file despite
the tmpfs over `/home`. This demonstrates a real privileged-device path, but
does not by itself prove that an ebuild running in `portage_t` can use the
same mount operation. An independently keyed, locked home volume or a
reviewed policy redesign is needed for a stronger package-code boundary.
