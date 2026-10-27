# Current-generation root stream consumption check · 2026-10-27 UTC

The VM-only [full restore](btrfs-keyed-full-restore-20261027.md) first
authenticated the signed root/home bundles, then reopened the root stream
for `btrfs receive`. The receiver could therefore consume bytes different
from those read by the earlier verifier if the trusted host changed the
source in between. The [bundle verifier](../scripts/verify-recovery-bundle.py)
now has `--stream-payload`: it verifies the signed manifest and exact file
profile, opens the named regular file without following its final symlink,
and hashes the exact bytes written to stdout. A size, timestamp, identity or
signed SHA-256 mismatch makes it exit nonzero. The
[VM restore helper](../scripts/restore-keyed-system-vm.sh) pipes that output
to `btrfs receive` under `set -o pipefail` before creating a writable root.

The existing sealed root subvolume reported `ro=true`. The new mode delivered
its complete 20,188,620,973-byte `keyed-root-20261027.send` to a `/dev/null`
consumer and exited 0 using this read-only command:

```sh
set -o pipefail
taskset -c 4,5 nice -n 10 python3 scripts/verify-recovery-bundle.py \
  qemu-run/keyed-root-sealed-20261027 \
  --profile config/backup/keyed-root-20261027.files --exact-directory \
  --stream-payload keyed-root-20261027.send | \
  taskset -c 4,5 nice -n 10 dd of=/dev/null bs=4M status=none
```

Its manifest entry is SHA-256
`78034df5eb4edf80610eaa6d1db3953518a5aee6e6756b4484f02e986571c143`.
The producer and consumer ran with host affinity CPUs 4–5 and `nice 10`.
The same producer then fed the entire stream to
`taskset -c 4,5 nice -n 10 btrfs receive --dump >/dev/null`; both processes
exited 0 under `pipefail`. This exercised the Btrfs stream parser without
writing a receiving subvolume.
A small valid signed fixture emitted only its payload bytes. After that
fixture's payload changed without resigning, the mode emitted the changed
bytes but exited 1 with a streamed-hash mismatch. An invalid manifest
signature or extra bundle entry caused exit 1 **without emitting bytes**.
The 52 host tests and `scripts/check-repo.py` passed. The VM helper's
`pipefail` is configured to stop before writable-root creation when either
the producer or `btrfs receive` fails.

This follow-up did **not** rerun a write-mode 20 GB Btrfs receive or cold boot. Even
with the new check, `btrfs receive` may process untrusted bytes before the
final digest is known; the target must be fresh and discarded after any
failure. A dm-verity mapping or physically write-protected source would
authenticate blocks before the receiver processes them. The older
[dm-verity trial](btrfs-dmverity-stream-20261026.md) covered a different
stream and its metadata cannot be reused for this generation.

A [subsequent signed rescue trial](keyed-verity-receive-20261027.md)
authenticated this generation with its own dm-verity sidecar, received both
streams in write mode and read them back after a separate VM boot.
