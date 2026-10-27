# Signed root/home dm-verity sidecar · 2026-10-27 UTC

The [current independently keyed root/home bundles](btrfs-keyed-full-restore-20261027.md)
were reauthenticated as an exact signed pair before preparing this sidecar.
Their manifest SHA-256 values are `7db87f6d747e95012753fdfd3387abfb48f04306c31482b77ff2882b39e43f59`
and `37741d76d55b3cc0efe8e99333e01c313bbd6014bae37cc1c0040f0435610eb6`.
Neither source bundle was edited. `cp --reflink=always` made private data
copies on the same encrypted NVMe Btrfs filesystem, and `truncate` added
zero-filled sector padding. The root padded file retained 18.80 GiB of
shared extents and zero exclusive data bytes; the home file is 12 KiB.

| Stream | Original bytes | Padded bytes | Data blocks | Hash bytes | Signed root hash |
| --- | ---: | ---: | ---: | ---: | --- |
| Root | 20,188,620,973 | 20,188,622,848 | 4,928,863 | 158,973,952 | `6f9829c4f16d749780f86325762dbc50aaba934ba7ab963f54693de9cae52294` |
| Home | 10,149 | 12,288 | 3 | 4,096 | `f7431cc542aafb68d9285fa4e5393ceab2909a8dfcd7c965f42b709beddd9575` |

`veritysetup 2.8.8` built separate format-1 SHA-256 trees with 4,096-byte
data/hash blocks, no superblock and independent random 32-byte salts. Both
`veritysetup verify` calls passed. The padded data was hashed again: each
unpadded prefix matched the corresponding original signed send-stream
SHA-256, all padding bytes were zero, and the entire padded-file and hash-tree
SHA-256 values were recorded in
[`keyed-verity-20261027.meta.json`](../config/backup/keyed-verity-20261027.meta.json).

The five-payload [exact profile](../config/backup/keyed-verity-20261027.files)
contains both padded files, both hash trees and that metadata. The existing
dedicated Ed25519 recovery signer published a new sidecar bundle with
`SHA256SUMS` SHA-256
`231a4e728a1d8b1888ab3976cd3dec492574a49ad3abf39a6eba735cad241eef`.
The public [manifest](../config/backup/keyed-verity-20261027.SHA256SUMS)
and [detached signature](../config/backup/keyed-verity-20261027.SHA256SUMS.ed25519)
are tracked byte-for-byte in the repository; the private key remains outside
it. The sidecar was copied with reflinks into a Btrfs read-only subvolume;
the sealing helper reauthenticated it before and after setting `ro=true`.
The root tree copy shared 151.61 MiB of extents with its source and had zero
exclusive bytes. This sidecar shares the original backup disk and is **not**
an independent off-device copy.

[`verify-recovery-verity.py`](../scripts/verify-recovery-verity.py) passed on
the sealed original root/home and sidecar directories. It authenticated the
source pair and sidecar signatures, required canonical metadata, matched
the signed source manifest and stream digests, checked full padded data and
zero padding, then verified both Merkle trees. It reported the sidecar
manifest digest above and the two root hashes in the table. All heavyweight
work used host affinity CPUs 4–5 and `nice 10`.

Two separate reflink negatives each changed one byte at offset 4,096. With
the **unchanged signed root hash**, the altered root data failed `veritysetup
verify` with exit 2 at position 4,096; the altered root hash tree failed with
exit 2 at position 16,384. Each negative clone used 4 KiB of exclusive data.
The sealed sidecar remained `ro=true`; after both negative tests its exact
five-file Ed25519 bundle still authenticated with manifest SHA-256
`231a4e728a1d8b1888ab3976cd3dec492574a49ad3abf39a6eba735cad241eef`.
The original project VMs were not stopped or modified.

At this stage only host-side format, signing and verification were tested.
The later [signed rescue trial](keyed-verity-signed-rescue-20261027.md)
opened both current-generation dm-verity mappings in a VM and rejected
changed data and hash-tree reflinks. The earlier
[read-time rescue trial](btrfs-dmverity-stream-20261026.md) used a different
stream and root hash. Keep the recovery public-key fingerprint and
current-generation decision on independent media; a valid older signed
sidecar can otherwise be replayed. The signer presently lives on the same
host as this experiment, so its physical custody still needs separation.

The next [write-mode follow-up](keyed-verity-receive-20261027.md) received
both streams from those signed mappings into a fresh LUKS2/Btrfs target and
verified the persisted snapshots after a separate rescue VM boot.
