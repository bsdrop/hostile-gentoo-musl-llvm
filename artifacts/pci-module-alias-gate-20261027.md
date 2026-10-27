# PCI module-alias gate trial · 2026-10-27 UTC

The read-only [`verify-pci-module-aliases.py`](../scripts/verify-pci-module-aliases.py)
gate compared live PCI modaliases with the **running host kernel's**
`/lib/modules/7.2.11-1-cachyos/modules.alias` (1,779,926 bytes, SHA-256
`5922441d66aa43f2ed89616893ebb794f0fccd8047198a3d2df385f1c6ba0ec6`).
This first check exercised the gate against the host kernel. The separate
Gentoo module check below still does not constitute a physical boot test.

| PCI address | ID | Requested module | Result |
| --- | --- | --- | --- |
| `0000:07:00.0` | `1002:7590` | `amdgpu` | Matched a generic device wildcard; sole module candidate |
| `0000:04:00.0` | `10ec:8168` | `r8169` | Matched an exact device ID; sole module candidate |
| `0000:07:00.0` | `1002:7590` | `i915` | Rejected with exit 1; `amdgpu` was the matching candidate |

The earlier [PAMD5D Gentoo build](pamd5d-zstd-firmware-20261026.md) exported
its installed, signature-verified `amdgpu.ko`, SHA-256
`70d09d4dd28c0b594266772464b5fa01d149da27a72126578b688e9d136c2fdc`.
`modinfo` reports release `7.3.0-gentoo-u20261026PAMD5D-strict`, PKCS#7
signature metadata and 315 PCI aliases. The aliases were converted to a
temporary `modules.alias`-format file, then the same gate accepted the host's
`1002:7590` modalias for that **actual Gentoo module**. The match came from
AMDGPU's generic AMD display-class alias (`d*`), not an exact `7590` ID
declaration. It proves the kernel would consider the module for this PCI
class; its probe can still reject the card, and GPU initialization and
firmware behavior remain untested on physical Gentoo.

Three focused tests passed: they check a matching and mismatched saved
modalias, a duplicate request, malformed inventory and visible wildcard
scope. The full host suite passed 47 tests, and `scripts/check-repo.py`
passed. Only temporary test files were written; no module was loaded, VM
stopped, backup bundle changed or host kernel replaced.
The gate must be rerun with the **complete installed Gentoo kernel's**
`modules.alias` after `modules_install` and `depmod`. The exported PAMD5D
module check covers AMDGPU alone. An alias claim does not establish
firmware availability, module signing, successful probing or physical boot.
