# Physical module force-off incremental build · 2026-10-28 UTC

This is an isolated **incremental build preflight**, not a clean rebuild or a
physical boot. The stopped Gentoo 7.3 zstd-firmware build qcow2 and own-key
OVMF varstore were verified, then reflinked into a private encrypted-host
Btrfs runtime. Its initial 21.54 GiB qcow2 had zero exclusive extents.
QEMU ran only the clone, with 2 vCPUs/4 GiB, host CPUs 10–11 and nice 10.
The 64-byte private test LUKS key was submitted over the serial socket
without logging it. The build guest reached `sysadm_u:sysadm_r:sysadm_t`,
SELinux Enforcing and the old `7.3.0-gentoo-strict` root.

The previous PAMD4HVZ source tree was copied inside the clone. Its original
resolved config SHA-256 was
`39551a324c2bf677068230d0ff497045d3bb2e173f492bb8a3de83830c3e1ae1`.
After `olddefconfig`, the next config differed in **exactly two symbols**:
`CONFIG_MODULE_FORCE_UNLOAD=y→n` and a unique `LOCALVERSION`.
`CONFIG_MODULE_FORCE_LOAD=n`, normal `CONFIG_MODULE_UNLOAD=y`, and
`CONFIG_MODULE_SIG_FORCE=y` remained. The new release is
`7.3.0-gentoo-u20261028PAMD4HVZF-strict`; resolved config SHA-256 is
`3a11601b1ee8fbaf37151ed3a5737149cd1a438ac9b186612c34dc814801e960`.
The tightened physical kernel config gate passed this actual guest-resolved
file, including AMD/NVMe/USB/R8169, file-backed verified root and zstd-only
firmware. It now rejects the archived PAMD4HVZ config specifically because
forced unloading remained enabled there.

`make LLVM=1 HOSTCC=clang CC=clang -j2 bzImage modules` exited 0. It reused
eligible objects from the earlier build; the log has 92 lines, SHA-256
`dbebd47b3259032e42c43d4218f333c112d20d66ad870dfa4a26c51fc8c30e3c`.
`modules_install` placed exactly 13 modules in the clone's **new** release
directory; its log SHA-256 is
`637dc5cafb7c8a1f30feb9c2a3b7c1c57966d01c3540c289df757f3f274b88f7`.
Neither log contained `warning:` or `error:`. The guest's `extract-ikconfig`
matched the resolved config byte-for-byte.

| Output | SHA-256 / result |
| --- | --- |
| `bzImage` | `147141746510f2d2b49055645c5ae4bcad90b5318174508dacbd5a504fb42115` |
| Public module certificate | `74e57ccf84a3ec5a1d386910a7014c15780c62bd03a78f5d594292610154a097` |
| Host independent bzImage gate | exact release and embedded config accepted |
| Host independent module gate | 13 allowlisted in-tree PKCS#7 signatures accepted; 0 external |

The candidate's module and built-in PCI aliases matched the *currently
present* AMD GPU, Realtek NIC, NVMe and both xHCI controllers. The new
AMDGPU module and config passed the 14-file compressed firmware hash/format
gate against current root-owned host firmware. Aliases and firmware bytes
do not prove that the GPU initializes on physical Gentoo.

The module signing **private** key was logically unlinked inside the
encrypted clone after the host had verified the signed modules; only its
public certificate and signed outputs were exported. The guest's audit
counter reported `enabled=1`, `lost=0`, `backlog=0`, and the AVC/USER_AVC
query had no matches. It shut down normally. Both stopped source and clone
passed `qemu-img check`, and the clone varstore passed the exact own-key
PK/KEK/db gate. At stop, the clone qcow2 had 3.52 GiB exclusive and
21.21 GiB shared extents; the source had about 680 KiB exclusive.

This incrementally built physical-only kernel was **not booted** and has no
new initrd, signed UKI, verified-root release image or physical host result.
A separate [clean-source build](physical-force-module-off-clean-build-20261028.md)
later passed the same static gates. Neither release has a live boot result.
