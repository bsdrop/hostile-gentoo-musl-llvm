# Whole-release module signature trial · 2026-10-27 UTC

The earlier [module verifier](../scripts/verify-module-signatures.py) only
walked `lib/modules/RELEASE/kernel/`. That could report success while a
loadable external module in `updates/` or `extra/` was neither inventoried
nor signature-checked. The verifier now scans the entire installed release
tree. External modules require an exact relative-path allowlist, a separate
public certificate and independent SHA-256 pins for both signing
certificates. It rejects symlinked module paths and compressed formats that
the current signature parser does not support.

For a read-only source trial, two preserved signed Gentoo 7.3 modules were
reflinked into a disposable Btrfs release tree:

| Installed path in the trial | Signer and SHA-256 of module |
| --- | --- |
| `kernel/net/netfilter/nf_log_syslog.ko` | In-tree build signer; `9034318315a6c8d1066a3202eeaf936ea21e8b66e783dd9c6d9f77f876af6767` |
| `updates/gentooshit_probe.ko` | Separate external signer; `b8267d14e1bc5b1300c5264e01247a76f5e9eacf41cc1199b6a7f98796fed3f2` |

The first run supplied only the in-tree allowlist and was refused with
`unreviewed external modules outside kernel/` (exit 1). The second supplied
both exact path lists, the in-tree certificate pin
`333440a2d74a8be9bafe37e628041e9e184cc9e2a95d0de7037750d62571b0ab`
and the distinct external certificate pin
`913bb7e2172a14cd32821d900a3d66762409a213d045ff71656df7ba2a7dd5ac`.
It verified both PKCS#7 signatures and matching full vermagic (exit 0).
The verifier snapshots module and certificate bytes before `modinfo` and
OpenSSL inspect them.

As a compatibility check, all 11 signed in-tree `.ko` files in the preserved
strict Gentoo export were reflinked into a disposable release tree and passed
with the pinned in-tree certificate and no external allowlist. This confirms
that the new outside-`kernel/` refusal does not break that existing module
set.

A third run substituted a separately signed older probe with the **same**
`7.3.0-gentoo-strict` release but a different full vermagic (no `modversions`).
That probe passes an individual PKCS#7 check against the external certificate,
yet the whole-release gate rejected the mixed ABI with exit 1 before it could
be accepted as part of this kernel's module set.

This is a two-module fixture, not a complete NVIDIA install. It proves the
external module is no longer silently skipped and that two signer paths
work on the preserved signatures. A physical driver stack still needs its
own build, exact module inventory, `depmod` metadata, firmware, runtime load
and device probe checks. No live VM, original module or host module tree was
changed.
