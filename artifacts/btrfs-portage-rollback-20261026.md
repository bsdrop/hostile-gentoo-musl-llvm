# Btrfs root-slot Portage rollback probe · 2026-10-26 UTC

## Scope

The encrypted VM began on default A, Boot0007, `@`, PAMD5B. Its active `/usr`,
`/etc/portage`, `/var/db/pkg` and `/var/lib/portage` all resolved to the same
`/@` Btrfs root on `/dev/mapper/cryptroot`. Only the swap subvolume and ESP
were separate persistent mounts. This layout matters: a Btrfs subvolume
snapshot copies the directory tree and metadata together while unchanged file
data uses copy-on-write sharing. Reflinking files individually would also
share blocks, but would require independently reproducing the full root tree,
metadata and package-state boundary.

With no Portage merge running, the guest synced and made read-only
`@snapshots/pre-hello-20261026` from A (ID 267, UUID
`88883a3e-d93a-3844-bcc5-1167e4b24c42`).
[`create-btrfs-root-slot.sh`](../scripts/create-btrfs-root-slot.sh) made writable
`@hello-probe` (ID 268, UUID
`ed308b4f-adf1-a84e-b91a-065d653d39fb`) and changed only its root fstab
entry. The host reflinked the pinned A **UKI export** into a private work
directory, changed its reviewed cmdline from `rootflags=subvol=@` to
`rootflags=subvol=@hello-probe`, rebuilt the six-input hash manifest and
signed a new UKI with the project's own db key. The signed probe UKI SHA-256
was `407880ab03331faa3a1739b6812ffc44a3738b0ae65800d8d7fb77c75e07c399`;
the original A and B SHA-256 values were
`f6a7a709753e0b904920b04864b5eb4d7cb01aed5b65ab60eeff99e13f335646`
and `43b83fd947ae326914841d251fdedfb87f1d7e02efcccc70a573e8edb081fc3e`.
The original B EFI was preserved in a separate private reflink and verified
against the db certificate. A and the fallback EFI stayed unchanged.

## Package transaction and rollback

The guarded publisher temporarily put the probe UKI in B. A full secure A/B
guest verification reported zero failures before the guarded BootNext trial.
The one-shot boot entered Boot0008, PAMD5B, `@hello-probe`, LUKS2 and strict
SELinux enforcing. A second full verifier reported zero failures. There was
no `app-misc/hello` package, binary or world entry before the merge.

In that running root, `nice -n 10 emerge --jobs=1 --load-average=2 --verbose
app-misc/hello` built and installed `app-misc/hello-2.12.3`. Portage recorded
it in `/var/db/pkg/app-misc/hello-2.12.3` and `/var/lib/portage/world`;
`/usr/bin/hello` executed and had the expected `bin_t` SELinux label. The
post-merge hook relabeled installed files. The full secure verifier still
reported zero failures, `ausearch -m AVC,USER_AVC -ts boot` found no matches,
and audit lost/backlog counters were zero.

An ordinary reboot returned to default A, `@`: the `hello` binary, package
database entry and world entry were all absent. The host-signed original B
EFI was restored with the guarded publisher and its exact hash checked. A
guarded one-shot then booted the restored B, PAMD5D, `@trial`; `hello` was
absent there too, and its full secure verifier reported zero failures. The
next ordinary reboot returned to A. BootOrder again began with 0007, no
BootNext remained, and A/B/fallback EFI hashes matched their originals.
All running QEMUs remained on, with two vCPUs, nice 10 and host affinity
CPUs 4–5.

The package evidence is archived outside the guest in the ignored private
runtime directory at
`qemu-run/btrfs-luks-trial-20261026/hello-probe/package-evidence.tar`
(SHA-256 `262b6fd626fd1901891a5d1413c6aa131846c2c6e63876ebb8f2cfcc8b4e7664`).
It contains the binary, Portage CONTENTS record, world file, merge log and
fstab with SELinux xattrs. After checking subvolume UUIDs and the archived
state, the disposable `@hello-probe` and its read-only source snapshot were
deleted. A, original B and the earlier read-only firmware fallback snapshot
remain.

## Boundary and follow-up

The helper now refuses to prepare a slot when `/etc`, `/etc/portage`, `/usr`,
`/var/db/pkg` or `/var/lib/portage` is on a different mount. On this VM layout
the new guard reached its existing-target check as expected. An isolated
negative mount-namespace probe was unavailable under enforcing SELinux;
the policy was not relaxed for the test.

This proves rollback of one real Portage installation and its package state
on the tested layout. It does not establish atomic application data, live
database consistency, an entire `@world` upgrade, automatic hang recovery,
physical-device boot, or an off-machine backup. A snapshot or reflink sharing
the same Btrfs device also shares its failure domain.
