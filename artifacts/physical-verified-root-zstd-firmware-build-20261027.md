# Physical verified-root zstd firmware build · 2026-10-27 UTC

The first [physical-only verified-root build](physical-verified-root-kernel-build-20261027.md)
used `CONFIG_FW_LOADER_COMPRESS=n`. Its actually built `amdgpu.ko` declared
the 14 RX 9060 XT firmware names, but the current host has those files only
as `.bin.zst`. With the pinned
[14-file hash manifest](rx9060xt-host-firmware-20261026.sha256), the
[firmware gate](../scripts/verify-firmware-set.py) rejected all 14 solely
because that kernel could not decode `.zst`; it reported no file, hash,
ownership or payload-integrity failure.

## Isolated candidate and build

The stopped prior build qcow2 and own-key OVMF varstore were reflinked into
a separate private runtime on encrypted host Btrfs. The new qcow2 initially
shared all 18.21 GiB of allocated extents and had none exclusive. QEMU used
2 guest vCPUs, 4 GiB RAM, host CPUs 10-11 and nice 10. The OVMF code SHA-256
was `cc150d941d4f1d39e596dedc545384a66ccfb3c9ba5cf9bc3a54d8d427d4d88f`;
the cloned varstore passed the exact own-key PK/KEK/db check before boot.
The private trial LUKS key was submitted over the clone's serial socket.

Gentoo 7.3 `olddefconfig` merged the previous reviewed config with
[`firmware-zstd-only.fragment`](../config/hardware/firmware-zstd-only.fragment)
and assigned a distinct release,
`7.3.0-gentoo-u20261027PAMD4HVZ-strict`. The new
[`resolved config`](kernel-configs/physical-amd-pamd4-hostonly-verity-zstd.config)
SHA-256 is `39551a324c2bf677068230d0ff497045d3bb2e173f492bb8a3de83830c3e1ae1`.
Only four symbols differ from the first build: `FW_LOADER_COMPRESS: n→y`,
`FW_LOADER_COMPRESS_ZSTD: absent→y`, `FW_LOADER_COMPRESS_XZ: absent→n`, and
the unique `LOCALVERSION`. The full physical-only, file-backed verified-root
and zstd-only static gate passed. A separate 2.8 GiB source copy on the
guest's ext4 root was cleaned with `mrproper`; its `olddefconfig` result
remained byte-identical to that reviewed config.

`make LLVM=1 HOSTCC=clang CC=clang -j2 bzImage modules` completed with
exit status 0. The private 4,492-line build log has SHA-256
`2f86beecee496dfba50d2362c87b4f2d1ffb355d1864792bad97af441cf457c0`
and no `warning:` or `error:` patterns. The bzImage stayed in the isolated
build tree; signed modules were installed only in the disposable clone's new
release tree. No UKI or physical ESP was written.

## Output and firmware checks

| Output | SHA-256 / result |
| --- | --- |
| `bzImage` | `a42ab05869863bca3ba34eae0a0c5079ec59cb53dc36299acdab622097c10608` |
| Public module build certificate | `d3ff18aa3a7b7a8af7b1d0d5b27a96cb6ba4291f831a4f7a3797cd786d903eee` |
| Installed modules | 13 exact allowlisted in-tree `.ko`, 0 external |

The guest's `extract-ikconfig` and the independent host
[bzImage verifier](../scripts/verify-bzimage-config.py) both bound the exact
release and config to the image. The embedded config has the zstd firmware
loader enabled and the xz firmware loader disabled. Both the Enforcing guest
and host [module verifier](../scripts/verify-module-signatures.py) accepted
all 13 paths, dependency indexes and PKCS#7 signatures. The exported
public-only module archive SHA-256 is
`a60db2de34ffd44218d37f667716cf270146f611d2659c3b6430c2f4e6a72708`;
it was checked for bounded size, safe paths and regular files before host
extraction. The private module key remained inside the encrypted clone for
signing, was not exported, and was logically unlinked afterward. That does
not claim physical erasure from the underlying copy-on-write host storage.

With the new **built** `amdgpu.ko`, resolved config, and current host
`/usr/lib/firmware`, the firmware gate accepted all 14 required `.bin.zst`
files: module declarations, compressed payload integrity, exact pinned
SHA-256 bytes and root-owned paths unwritable by non-root passed. No blobs
were copied into Git. The [PCI alias gate](../scripts/verify-pci-module-aliases.py)
again matched the built AMDGPU and r8169 modules plus built-in NVMe and two
xHCI controllers to the present host. AMDGPU and xHCI used generic device
wildcard aliases; this is not an initialization test.

The build guest reported `SecureBoot=1`, `SetupMode=0`, SELinux `Enforcing`,
audit `lost=0` and `backlog=0`. An `ausearch` AVC/USER_AVC query returned no
matching records and no error text. The VM shut down normally with service
exit status 0. The stopped source and new clone passed `qemu-img check`; the
clone's varstore still passed own-key verification. The new clone held
3.78 GiB exclusive and 17.76 GiB shared extents after the build. The
pre-existing libvirt VM was not stopped.

This proves compatibility with **this host's currently installed compressed
firmware bytes**, which came from its Arch package. A physical Gentoo root
must install and independently pin its own reviewed firmware package. The
physical GPU, display outputs, kernel boot, signed physical verified-root
UKI, state migration and rollback remain untested.
