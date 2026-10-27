# Physical-only verified-root kernel build · 2026-10-27 UTC

The [resolved host-only config](physical-verified-root-kernel-gate-20261027.md)
was compiled as a distinct release in a disposable Gentoo VM. This checks
whether the AMD/NVMe/USB/r8169 and file-backed dm-verity selections actually
build together. The candidate deliberately has guest-only Virtio drivers
disabled, so this run does not boot the new kernel in QEMU.

## Isolated build inputs

The stopped own-key A/B qcow2 was reflinked on the encrypted host Btrfs
filesystem. QEMU used only the clone and a copied own-key OVMF varstore; the
pre-existing libvirt VM was untouched. The resource gate admitted **2 guest
vCPUs, 4 GiB RAM, host CPUs 10-11 and nice 10**. A private test LUKS key was
submitted through the clone's serial socket. The running build guest reported
`SecureBoot=1`, `SetupMode=0`, SELinux `Enforcing`, LUKS2 `cryptroot` and
`BootCurrent=0007`. It was running the older VM kernel, not this candidate.

The guest root is ext4, so its 2.8 GiB Gentoo 7.3 source tree could not be
reflinked **inside** the guest. It was copied to a distinct path on the
disposable encrypted root. `mrproper` ran only on that copy, which had no
private module signing key. The candidate config changed the old host-only
local version to the unique release
`7.3.0-gentoo-u20261027PAMD4HV-strict`. Clang's `olddefconfig` left the
candidate `.config` byte-identical to the reviewed
[`physical-amd-pamd4-hostonly-verity.config`](kernel-configs/physical-amd-pamd4-hostonly-verity.config),
SHA-256 `56dce1f48fd7007dd217c2cb2babbd49e779c1caa55f758fc025652e5a3be991`.

The guest then completed `make LLVM=1 HOSTCC=clang CC=clang -j2 bzImage
modules` with exit status 0. The private build log SHA-256 is
`9cf25984bfb5ea33a9d77b4bfa2015e015b73ea9968c66fc00c2b8bf30fddc7d`;
it contained no `warning:` or `error:` lines. The signed modules were
installed only into the clone's unique `/lib/modules/` release and `depmod`
ran there. No candidate UKI or target physical ESP was written.

## Independent output checks

| Output | SHA-256 / result |
| --- | --- |
| `bzImage` | `888ed3d6ecc42c0dc65ea6f7efa36fcd7504af4c1b6fd4d0edde77cbd86b02ca` |
| Public module build certificate | `3f74437501c56e5672fb837c84327665a4bba70c579a27d481115e6279a8a980` |
| Installed in-tree modules | 13 exact allowlisted `.ko`, 0 external |

Inside the guest, `extract-ikconfig` recovered exactly the candidate config
from the bzImage. The [host verifier](../scripts/verify-bzimage-config.py)
independently checked the exported bzImage's embedded config and exact
release against the repository config and an independently written release
string. The new module certificate differs from the source VM's earlier
certificate. Its private key stayed inside the encrypted clone during
signing, was never exported, and was logically unlinked after verification;
this is not a claim of physical erasure from copy-on-write storage.

Both the enforcing guest and the host
[module verifier](../scripts/verify-module-signatures.py) accepted the same
13 installed paths, dependency indexes and PKCS#7 signatures against the
new public certificate. The host received only the public certificate,
signed modules, indexes, bzImage, config and log. Its private module archive
SHA-256 is `b86515ad893c23b0bfb081fab390bad66d992ce6db65a61c565c7321e6905143`;
the archive was checked for bounded size, safe paths and regular files before
extraction. The actual module path allowlist remained unchanged.

The [PCI alias gate](../scripts/verify-pci-module-aliases.py) matched the
candidate's installed metadata to the present host's AMD GPU `1002:7590`
(`amdgpu`, generic device wildcard), Realtek NIC `10ec:8168` (`r8169`, exact
device ID), NVMe `1e4b:1602` (`nvme`, exact ID), and both AMD xHCI
controllers (`xhci_pci`, generic device wildcard). These aliases do not
prove that GPU firmware, display output, network or the LUKS keyboard works
on physical hardware.

The build guest's audit state reported `lost=0` and `backlog=0`; an
`ausearch` AVC/USER_AVC query returned no matching records and no error
text. The VM shut down normally with service exit status 0. The stopped
clone and source each passed `qemu-img check`, the source modification time
was unchanged, and the clone's OVMF varstore still passed the exact own-key
PK/KEK/db check. The clone had 3.67 GiB exclusive and 14.54 GiB shared
extents after the build.

This establishes a compilable physical-only kernel and signed module set,
not a physical operating-system boot. The guest-generated module signing
key is a trial identity. A production release still needs independently
controlled signing keys, a physical verified-root initrd and manifest, UKI
signing, firmware/driver bring-up, state migration and rollback testing.
The [later zstd firmware build](physical-verified-root-zstd-firmware-build-20261027.md)
addresses this first candidate's incompatibility with the present host's
14 compressed RX 9060 XT firmware files. It remains a separate release.
