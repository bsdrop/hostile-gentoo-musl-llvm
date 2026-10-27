# PCI module-alias gate trial · 2026-10-27 UTC

The read-only [`verify-pci-module-aliases.py`](../scripts/verify-pci-module-aliases.py)
gate compared live PCI modaliases with the **running host kernel's**
`/lib/modules/7.2.11-1-cachyos/modules.alias` (1,779,926 bytes, SHA-256
`5922441d66aa43f2ed89616893ebb794f0fccd8047198a3d2df385f1c6ba0ec6`).
This exercised the gate; it is not an acceptance test of a Gentoo candidate.

| PCI address | ID | Requested module | Result |
| --- | --- | --- | --- |
| `0000:07:00.0` | `1002:7590` | `amdgpu` | Matched; sole alias candidate |
| `0000:04:00.0` | `10ec:8168` | `r8169` | Matched; sole alias candidate |
| `0000:07:00.0` | `1002:7590` | `i915` | Rejected with exit 1; `amdgpu` was the matching candidate |

Two focused tests also passed: they check a matching and mismatched saved
modalias, a duplicate request and malformed inventory. The full host suite
passed 46 tests, and `scripts/check-repo.py`
passed. Only temporary test files were written; no module was loaded, VM
stopped, backup bundle changed or host kernel replaced.
The gate must be rerun with the **installed Gentoo kernel's** `modules.alias`
after `modules_install` and `depmod`. An alias claim alone does not establish
firmware availability, module signing, successful probing or physical boot.
