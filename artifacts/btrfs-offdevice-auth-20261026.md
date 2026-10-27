# Authenticating the off-device recovery bundle · 2026-10-26 UTC

The [separate-disk data restore](btrfs-offdevice-backup-20261026.md) and
[signed restored boot](btrfs-offdevice-boot-20261026.md) had a checksum list
stored beside the data. Anyone able to replace both could have forged an
apparently clean result. This follow-up adds a separate Ed25519 signature to
the exact `SHA256SUMS` bytes. It uses a dedicated key, **not** the Secure Boot
db key, a module-signing key, or a LUKS unlock secret.

The private Ed25519 key was generated under the host owner's mode `0700`
state directory with mode `0600` and was not copied to the repository or
external disk. The public PEM in
[`config/backup/recovery-ed25519.pub.pem`](../config/backup/recovery-ed25519.pub.pem)
has SHA-256
`4ebb3e37dc5ec1a0e506116825faf1cd0e938532cde940df21b528227c3d876c`.
Its duplicate on the backup disk is not independently trustworthy; a real
recovery needs that fingerprint from a separate trusted record. The private
key's physical residence on the source host means a compromise of that host
could authorize forged future manifests.

The signed list includes the canonical 20,240,404,268-byte
`offline-a-pamd5b.send` stream, signed A/B and restored UKIs, source LUKS2
header backup, public certificates and GUID, recovery procedure, both
validation records, guest verifier, command-line template, public backup key,
and a source tar containing the exact verifier and
[`18-name profile`](../config/backup/offdevice-20261026.files). The mutable
`received.raw`, `boot-trial.raw` and `boot-trial-esp.raw` remain outside the
canonical signed set. The stream SHA-256 is
`e40f61fb4825ecb23980fbe8fa1b6e44bea2cefeecfd1e4e1a33fd7e8cf0376f`.

[`verify-recovery-bundle.py`](../scripts/verify-recovery-bundle.py) first
checks the public PEM against its pinned SHA-256 and verifies the detached
signature. It rejects an altered or missing file list against a trusted
profile, duplicate or unsafe filenames, symlinks, and nonregular files. It
then hashes every listed file by a descriptor opened relative to the bundle
directory and checks that file identity and timestamps did not change while
reading. A future bundle must receive a reviewed new profile and signature;
an unreviewed profile from the backup medium is not a trust root.

The verifier's seven focused tests passed: one correct bundle plus separate
mutations of the payload, signed manifest, path, filename profile, symlink,
and trust-key fingerprint. The general repository suite passed 27 tests, and
`scripts/check-repo.py` passed while preserving the README AI disclaimer.
On the actual external LUKS/Btrfs disk, OpenSSL verified the 64-byte Ed25519
signature and the full verifier reported **18 files authenticated**, including
the 20 GB send stream. The full hash run used `taskset -c 4,5 nice -n 10`.
The three existing Gentoo QEMUs remained running and were not changed.

This is backup **authenticity relative to that dedicated public key** and
integrity of the listed bytes at verification time. It does not prove the
source host was uncompromised before signing, defend against theft of the
private backup key, make a same-disk reflink an independent backup, recover
excluded application data, authenticate the unsigned rescue ISO under the
project's Secure Boot keys, or establish real Intel/AMD/NVIDIA host boot.
See the [recovery procedure](../docs/15-btrfs-offdevice-backup.md) for trust
bootstrap and restore ordering.
A [later signed rescue trial](btrfs-signed-rescue-20261026.md) used that
authenticated stream in an own-key booted VM; it still lacked an in-image
manifest verifier and a nested-LUKS destination.
