# Full separate-home migration and restore trial · 2026-10-26 UTC

## Migration boundary

The stopped plain Gentoo qcow2 was copied with `cp --reflink=always` on its
host Btrfs filesystem. `btrfs filesystem du` reported 29.65 GiB shared and
zero exclusive bytes at creation. The original image and the three already
running project VMs were left untouched. A live Gentoo ISO saw the reflinked
plain disk as read-only `/dev/vda` and a new 64 GiB qcow2 on an external,
encrypted physical Btrfs disk as writable `/dev/vdb`. This is a new virtual
disk, not a reflink across physical filesystems. The migration VM and later
secure VM each had two vCPUs, `nice 10`, and host affinity CPUs 4–5.

`migrate-to-luks.sh --root-fs btrfs --wipe` exited zero. It copied
12,781,538,219 bytes into LUKS2/Argon2id and separate `@`, `@home`, `@swap`,
and `@snapshots` subvolumes. Its source and target desktop SSH key hashes
matched. The new root's `/home` mountpoint was empty without `@home` mounted;
`@home` held the account and its restrictive modes and SELinux xattrs.
The destination LUKS UUID was
`2d2d5157-decb-4cb0-9ea9-17b98df94a93`, the Btrfs UUID was
`74342532-a468-4992-a6e1-645c7360f32c`, and the `@home` UUID was
`e041f712-cdb1-7241-95b3-5d18e3978e55`. The 16 MiB header backup was
copied from live tmpfs to an owner-only directory outside the repository;
both copies hashed to
`4edafa8ab508bf2408fa3efae99a84a2b7a78af234cbae78fef564eb346c2046`.
The LUKS key, header backup, and Secure Boot private keys were not put in the
repository or guest ESP.

The original plain source predates Btrfs support: it had neither btrfs-progs
nor a Btrfs-capable strict kernel. The trial installed a verified local
btrfs-progs binary package into the new root and copied a previously tested
PAMD5B strict kernel, its matching build tree and all 13 signed modules.
Module signatures, kernel/config hashes, and the absence of the module
signing private key were checked. After this discovery, the migration script
gained a read-only source preflight that requires those boot prerequisites
*before* `--wipe`; this later gate was not used by the already completed
migration. A separate one-vCPU live ISO VM then used another reflink of the
same old source and a blank 64 GiB destination. Its `--wipe` request exited
1 with `Source root lacks btrfs-progs for a Btrfs target`; the destination
qcow2 SHA-256 was unchanged before and after
(`19eb403b49ebb8007177a5f8cc49713c69a517d81c30fb31673336e5dd298cc3`).

`build-secure-initrd.sh` initially failed while labeling the top-level
`@snapshots` subvolume: `restorecon` under the non-SELinux live ISO reported
`No data available`. `setfiles -F` with the installed strict policy labeled
it successfully; the script now uses that method and the complete rerun
exited zero. The six exported UKI inputs passed their SHA-256 manifest check.
The host signer checked the embedded kernel config and command-line template,
then signed the UKI with the project's own `db.key`. The resulting
`BOOTX64.EFI` hashed to
`d4e83d92bbaabcd1e9963b79aaed590d3033dc66cab3e0eb055ee83d2ac9f367`;
the transferred tmpfs copy and the sole EFI file on the new ESP matched.

A newly enrolled OVMF varstore passed exact PK/KEK/db certificate checks,
with no Microsoft certificate. Its initial SHA-256 was
`bfb2a00411f06ca38d99a6a40a3b9602c4bcd788415d740f93fc85d4439357d1`.
The signed UKI booted the new disk, unlocked LUKS2 through a private serial
socket, and reached `7.3.0-gentoo-u20261026PAMD5B-strict` with Secure Boot
on and SELinux `strict`/`Enforcing`. The encrypted guest's new Ed25519 SSH
host key was pinned against the fingerprint emitted by the migration serial
console: `SHA256:5RfBTe0Xy/nLxOh+Uy9/BIX4WFV3bkp7XI6u6M/pCIE`.
`verify-secure-guest.sh` reported **0 failures**, including the separate
`@home` mount, SELinux labels, confined logins, encrypted swap, module
signature enforcement, and SSH authentication policy.

## Authenticated home backup and restore

No desktop process was running when the guest took a read-only snapshot of
`@home`. Its UUID was `0c09a256-826f-7342-9bea-1522303d9042`. The guest
sent it with Btrfs send protocol 1 over pinned SSH to the host's internal
encrypted Btrfs filesystem, a different physical disk from the migration
target. The 10,141-byte stream's SHA-256 was
`3576bddbdffe8bcbbae282b8e905930d3ebe5460d783456d8464458098ea2de7`.
The owner-only trial bundle contains that stream and `HOME-METADATA.txt`;
an independent recovery Ed25519 key signed their exact hash manifest.
`verify-recovery-bundle.py` accepted both names against the trusted
[`home-20261026.files`](../config/backup/home-20261026.files) profile and
the pinned public-key fingerprint. The private recovery key stayed outside
the repository and backup directory.

A separate one-vCPU live ISO VM received the authenticated stream onto a
new 512 MiB Btrfs virtual disk. Btrfs recorded the expected Received UUID
`0c09a256-826f-7342-9bea-1522303d9042`; the received subvolume remained
read-only. After a cold read-only remount, `/home` and the desktop directory
retained `0711` and `0700`, their numeric ownership matched, and the
desktop and authorized-key SHA-256 hashes matched the source. The received
desktop directory had `user_home_dir_t`; `authorized_keys` had `ssh_home_t`.
A same-filesystem reflink of the bundle was changed by one byte. Verification
rejected it with `home-20261026.send: SHA-256 mismatch`, while the original
bundle still passed. The restore VM was shut down after the test.

## Limits

The new signed `@home` stream complements a root/UKI/header backup; it is
not a complete system image. The source home was small and idle; consistency
of an actively written multiuser home was not tested. This VM exercise does
not establish firmware, GPU, storage-controller, or policy behavior on a
physical Intel, AMD, or Nvidia host. The trial still uses a trusted host to
verify the signed bundle before a live ISO receives it; a compromised host
between those steps remains in the trust boundary.
An [operational Portage follow-up](portage-home-namespace-20261026.md)
installed and exercised a private-home package launcher on this encrypted VM.
It reduces ordinary package path exposure but does not prevent privileged
package code from attempting to reopen the unlocked Btrfs device.
