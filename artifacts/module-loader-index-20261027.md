# Module loader index trial · 2026-10-27 UTC

The [module signature verifier](../scripts/verify-module-signatures.py)
previously authenticated installed `.ko` files but did not establish that
`modprobe` could resolve them. This follow-up requires `modules.dep` to name
exactly the inventoried files and only present dependencies. It also requires
`modules.dep.bin` and runs `modprobe --show-depends` with the candidate root,
release and an empty modprobe configuration for every reviewed module. The
dry run must resolve each module to its exact installed path and no unreviewed
file. It never inserts a module.

The trial reflinked one signed Gentoo in-tree module and one separately
signed external probe into a disposable Btrfs `lib/modules/7.3.0-gentoo-strict/`
tree. Both exact path lists and certificate pins were supplied throughout:

| Index state | Result |
| --- | --- |
| `depmod` run before the external `.ko` was added | Rejected: `modules.dep` lacked `updates/gentooshit_probe.ko` |
| Text `modules.dep` manually amended, binary index still old | Rejected: `modprobe` could not resolve `gentooshit_probe` |
| Text index named an extra module dependency, binary index still omitted it | Rejected: `modprobe` dry run omitted the declared dependency |
| `depmod -a -b DISPOSABLE_ROOT 7.3.0-gentoo-strict` rerun | Passed both module signatures and loader resolution |

A second disposable tree with all 11 preserved signed in-tree Gentoo modules
also passed with the **original Gentoo-generated** `modules.dep` and
`modules.dep.bin`, without regenerating them on the host. This is evidence
for the candidate metadata and dry-run module lookup. Actual module loading,
kernel symbol resolution, device probing and physical NVIDIA behavior still
require a boot trial.
No existing VM, original module or host module tree was modified.
