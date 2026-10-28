# Physical module force-off clean build · 2026-10-28 UTC

This is a **clean Gentoo 7.3 build and static output gate**, not a boot of
the new kernel. It follows the separate
[incremental preflight](physical-force-module-off-incremental-build-20261028.md).
Both builds used the same stopped, reflinked private encrypted qcow2 clone;
the earlier source qcow2 remained stopped. QEMU had 2 vCPUs, 4 GiB RAM,
host CPU affinity 10–11 and nice 10. The build guest booted its old
`7.3.0-gentoo-strict` UKI under its existing own-key OVMF and LUKS2 root,
then reached `sysadm_u:sysadm_r:sysadm_t` and SELinux Enforcing. The new
physical-only kernel was never selected as a guest boot entry.

## Resolved input and clean build

A distinct copy of the previous Gentoo 7.3 source tree was cleaned with
`make LLVM=1 mrproper` before its config was restored from the pinned old
PAMD4HVZ config, SHA-256
`39551a324c2bf677068230d0ff497045d3bb2e173f492bb8a3de83830c3e1ae1`.
After `olddefconfig`, the only changed symbols were
`CONFIG_MODULE_FORCE_UNLOAD=y→n` and the unique `LOCALVERSION`.
`CONFIG_MODULE_FORCE_LOAD=n`, ordinary `CONFIG_MODULE_UNLOAD=y` and forced
module signatures remained. The release is
`7.3.0-gentoo-u20261028PAMD4HVZC-strict`; resolved config SHA-256 is
`a5fb3fcc6cb7b010d3040f7e1d775410d2dd450a0113127343083b415027b2a6`.
The tightened physical kernel config gate accepted the actual guest-resolved
file with AMD/NVMe/USB/R8169, file-backed verified root and zstd-only
firmware choices before the build.

`make LLVM=1 HOSTCC=clang CC=clang -j2 bzImage modules` completed with
exit 0 from this cleaned tree. The complete 4,381-line log SHA-256 is
`2cf2a3aefa2590cef4165dd2750b1516dbcfeb5e6f82babb394537c30d272fd8`.
`modules_install` installed exactly 13 modules under **only the new release**;
its log SHA-256 is
`bac5b21a7e9b37293b5c49c465c25ef9083dde763c6cfe88b6aec0a960c83f47`.
The finished logs contain no `warning:` or `error:`. The guest's
`extract-ikconfig` output matched the resolved `.config` byte-for-byte.

| Output | SHA-256 / independent host result |
| --- | --- |
| `bzImage` | `e9a5fb2a224bfb627e311804984f750f9c286287199ab37cce19306bfca8484e`; embedded config and release accepted |
| Public module build certificate | `ccdf67044a4c90e0b9e2f3aab35441dc5eb0c6e9fddc53c39f31ba7d3f96db25` |
| Installed modules | 13 exact allowlisted in-tree `.ko` files, 0 external; all PKCS#7 signatures and loader dependency indexes accepted |

The clean build's public module certificate differs from the incremental
build's certificate. No private module-signing key was exported. The new
certificate and signed modules were copied as individual regular files into
private host runtime storage; the host independently verified the image's
embedded config and every module signature.

The new installed metadata matched the *currently present* AMD GPU and
Realtek NIC loadable-module PCI aliases and built-in NVMe and two xHCI
controller aliases. The built AMDGPU module and resolved config passed the
current 14-file host firmware gate: names, `.zst` format, decompressed
payload integrity, pinned SHA-256 bytes and root-owned paths. The AMDGPU
and xHCI aliases use wildcard device IDs; these gates do not prove device
initialization or display output on physical Gentoo.

## Custody and remaining gates

After host verification, the guest's new-tree module-signing private key
was logically unlinked. Its older incremental-tree private key was also
absent. Logical unlink does not prove physical erasure from copy-on-write
storage. The guest reported audit `enabled=1`, `lost=0`, `backlog=0`; its
AVC/USER_AVC query had no matches. It shut down normally. Both stopped
source and clone qcow2 passed `qemu-img check`, and the clone OVMF varstore
passed the exact old-VM own-key PK/KEK/db gate. At stop the clone qcow2 had
6.42 GiB exclusive and 21.03 GiB shared extents; `/home` had 72 GiB free.
The unrelated server VM continued running.

At this build's completion, the new `bzImage` still needed a matching
physical verified-root initrd and root/module release, independent UKI
signing under a reviewed **new trial** db, A/B publication, a live boot and
a validly signed failure recovery exercise. Intel/NVIDIA and actual
motherboard/GPU boots remain unverified.

A later [direct NVMe/LUKS VM trial](physical-force-module-off-nvme-boot-20261028.md)
built a matching-release **normal ext4** initrd and booted this kernel with
live module-signature checks. It did not create a physical verified-root
A/B initrd or signed UKI.
