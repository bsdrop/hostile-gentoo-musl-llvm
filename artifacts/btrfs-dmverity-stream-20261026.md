# Read-time authenticated recovery stream · 2026-10-26 UTC

## Data and tree

The existing read-only Btrfs snapshot's `stream.raw` is a reflink of the
sector-padded 20,240,404,268-byte, Ed25519-manifest-authenticated Btrfs send
stream. Its block-device length is 20,240,404,480 bytes, or 4,941,505 blocks
of 4,096 bytes. The host generated a separate dm-verity format-1 SHA-256 tree
with 4,096-byte data and hash blocks, no superblock, and a fresh 32-byte salt.
The hash tree is 159,383,552 bytes. The exact parameters, salt, root hash,
tree SHA-256, and original stream SHA-256 are recorded in
[`recovery-stream-verity-20261026.meta`](../config/backup/recovery-stream-verity-20261026.meta).
Its 64-byte detached Ed25519 signature is checked against the pinned recovery
public key. The root hash is public; the signing key remains outside the
repository and backup disk.

`veritysetup verify` exited 0 after reading the full original data and hash
files. Two same-filesystem `cp --reflink=always` copies were then changed by
one byte each, leaving the original snapshot and tree untouched. A data-byte
change at offset 4,096 returned exit code 2, `Verification failed at position
4096`. A hash-tree-byte change at offset 4,096 returned exit code 2,
`Verification failed at position 16384`. Both are genuine data/hash-tree
negative tests, using the unchanged, signed root hash. The pristine inputs
were never passed to `btrfs receive` during these host tests.
`btrfs filesystem du` measured 18.85 GiB shared and only 4 KiB exclusive in
the data-byte clone, and 152 MiB shared and only 4 KiB exclusive in the
hash-tree-byte clone. The canonical tree itself had zero exclusive bytes
after reflinking it into the staged signed-bundle update.

## Rescue boundary

[`open-recovery-verity-stream.sh`](../scripts/open-recovery-verity-stream.sh)
is intended to live inside an own-db-signed rescue UKI along with the public
key, exact metadata, and detached signature. It pins their bytes, requires
read-only data and hash block devices of the exact recorded sizes, checks the
hash disk SHA-256, and opens a read-only `/dev/mapper/gentooshit-stream`.
Before returning success it verifies every stream byte through that mapping
against the separately signed send-stream manifest; failure closes the
mapping. A later host-side change is caught by dm-verity on the next read.
It never requests `--ignore-corruption`, `--ignore-zero-blocks`, or
`--check-at-most-once`. A receiver must consume only that mapping with
`btrfs receive -e`; a dm-verity read error must abort receive. The root hash
inside the signed UKI makes a later host-side change to either QEMU backing
file detectable at read time. The backup signing host and the own-key Secure
Boot signer remain trusted, and a host with VM control can still replace the
whole virtual machine or its presented devices. The trial verified the
own-key OVMF varstore, UKI sections, kernel config, and serial console.

## Signed Gentoo rescue VM

The versioned `7.3.0-gentoo-u20261026V1-strict` kernel was built from a
same-filesystem reflink clone of the PAMD5B source tree. Its `DM_VERITY` and
`DM_BUFIO` settings match the reviewed
[`kernel-verity.fragment`](../config/kernel-verity.fragment). The exact
resolved [V1 config](kernel-configs/verity-v1.config) SHA-256 is
`3f454a8960a2feed37ee8bd77c184cf50ff64ef06458170cb667273545d223bf`,
with `CONFIG_DM_VERITY=y`, `CONFIG_DM_BUFIO=y`, and SHA-256 built in. The
bzImage SHA-256 is
`bb5e131934e04f71cd018ce3c487cf33b47f5e8c91181fdda37c5a09a0768f1f`.
All 13 installed modules passed PKCS#7 verification against the build's
archived public certificate; the private module signer was removed from the
versioned source tree after installation. The older PAMD5B kernel had
`CONFIG_DM_VERITY=n`; installed A/B UKIs were not altered.

An own-db-signed rescue UKI booted that new kernel under the copied enrolled
OVMF varstore. The VM had one vCPU, `nice 10`, host affinity CPUs 4–5 and no
network. QEMU presented the snapshot stream as read-only `/dev/vdd` of
20,240,404,480 bytes and the tree as read-only `/dev/vde` of 159,383,552
bytes. The trusted script checked the in-image Ed25519 signature and exact
metadata, then opened `/dev/mapper/gentooshit-stream`; `veritysetup status`
reported `verified`, `readonly`, the expected root hash and the expected
underlying devices.

The first signed initramfs omitted `/usr/bin/env`, so direct script execution
failed at its shebang with exit 126. Calling the same embedded script through
`bash` succeeded, showing that the script and dm-verity mapping themselves
worked. The repository script now uses the initramfs-provided `/bin/bash`
shebang. A second initramfs was inspected for the corrected first line and
signed into an intermediate `Rescue-Verity-V1-Final.efi`, SHA-256
`e782e907cbfb33486386dc7721a0d3281bdc4e45cd75f71b45e23a3a43d28134`.
It booted and the corrected script opened the pristine mapping directly.
With a one-byte-corrupted data reflink attached instead, a read of the
mapping returned `I/O error` and `veritysetup status` changed to `corrupted`.
That exposed a usability flaw: mapping creation could print success before
the first later read found corruption. The opener was changed to perform the
full signed stream check through the new mapping before reporting success.

The resulting own-db-signed `Rescue-Verity-V1-Checked.efi` has SHA-256
`3870b60c680d76810bc599d6f91d4070ff57581c463f6501a9b17ab18c192b96`.
Its signed `.linux` and `.initrd` SHA-256 values are
`bb5e131934e04f71cd018ce3c487cf33b47f5e8c91181fdda37c5a09a0768f1f`
and `75df1c669e0260fd301e75bd8a631e640b63dfcea0260ec45c6fd9d6404a8de4`.
In a fresh boot with the corrupted reflink, direct opener invocation returned
1, printed the full-authentication failure, and left the mapping `inactive`.
With the pristine read-only snapshot, the same final UKI authenticated all
20,240,404,268 stream bytes, returned 0, and reported `status: verified`,
`mode: readonly`, and the pinned root hash. Both VM runs had one vCPU and no
network. The three original Gentoo VMs were left running.

On the first mapping, the previously embedded Ed25519 verifier hashed the
entire stream through dm-verity and passed. `btrfs receive -e -f
/dev/mapper/gentooshit-stream` returned 0 into a fresh 32 GiB Btrfs disk.
The received subvolume was read-only, UUID
`d3dbcec1-984c-d842-ae5e-36de34a152e9`, with `Received UUID`
`c3037622-76fb-454b-9ffa-63c69be40655`. `world`, the RX 9060 XT
package-license file, and fstab retained SHA-256
`f45a001ac88db04689bd812bf8fa6051699fab67b7e6dd0e20de2d7ec07e8fce`,
`743ba7547276973d5986cd1bda39829d59403a6825f3c759f987caa12782e747`
and `5f9aa79495c89cf285aaf4d59835c7f4a61f889a7243b5af99b891f1b6c0038c`.
`/etc/gshadow` remained owner `0:42`, mode `0440`, label
`system_u:object_r:shadow_t`. After clean unmount, mapping close and VM exit,
a cold read-only host loop mount preserved those three hashes, label and
`ro=true` property.
