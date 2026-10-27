# Read-only physical running-boot gate · 2026-10-27 UTC

The [physical-profile UKI](physical-profile-own-key-nvme-boot-20261027.md)
already booted an OVMF/NVMe/LUKS/ext4 guest with strict SELinux Enforcing.
Its first OpenRC probe could not read the mapped filesystem UUID in its
service domain. The new
[`verify-physical-running-boot.py`](../scripts/verify-physical-running-boot.py)
is an operator-side, read-only acceptance gate for **confined `sysadm_t`
root** after boot. It takes independently retained PK/KEK/db DER pins,
kernel-config SHA-256, release, LUKS/root UUIDs and a stable
`/dev/disk/by-id/` LUKS partition path.

It invokes the exact active-efivar certificate gate, compares the entire
running command line to the reviewed ext4 or Btrfs template, decompresses
`/proc/config.gz` within a size bound and checks its independent hash and
security-critical symbols. It checks confidentiality lockdown, Enforcing
strict SELinux, OpenRC PID 1 and zero lost/pending audit records. The root
mount must select `cryptroot` with the reviewed filesystem/subvolume. The
active dm UUID, sole slave, LUKS header UUID, cryptsetup status, by-id and
both by-UUID aliases, and the mounted filesystem UUID must agree; the
root mount and device chain are reread before success. The gate writes only a JSON result
to stdout and does not alter firmware, mounts, storage or BootNext.

## Isolated live test

A stopped positive UKI VM disk was reflinked into a private clone. The clone
retained the signed physical-profile UKI and the three public trial
certificates. It was briefly booted through its old VM-key Virtio entry to
install the new checker under a private `/root` tree. A fresh 64-character
random **test-only** root console password was set in that clone; the value
was held in owner-only tmpfs and was unlinked after this test. The original
disk and its credentials were not changed. The clone then shut down cleanly.

The next boot used the physical-profile-signed UKI, the separate trial
PK/KEK/db OVMF varstore and the only root disk as emulated NVMe, with no
Virtio disk or network. QEMU used 2 guest vCPUs, 4 GiB RAM, host CPUs 10,11
and nice 10. The private LUKS test key was submitted over the unlogged
serial socket. A console login reached
`sysadm_u:sysadm_r:sysadm_t`, then the gate ran with the reviewed release,
config and certificate hashes. A final follow-up added a second read of the
root mount itself, alongside the existing device-chain recheck, and booted
a fresh disposable clone with that exact script SHA-256
`969e5d7a86072e2f0317ca61032935bd74e862945167fd142d10be9256f0eed7`.
Its private sanitized console/gate JSON report SHA-256 is
`90713a0c3bf1270da0511dbfe01acd252ea7f655582423f3cf3ef68cf163faff`:

| Running observation | Verified result |
| --- | --- |
| Release | `7.3.0-gentoo-u20261027PAMD4HVZ-strict` |
| `/proc/config.gz` decompressed SHA-256 | `39551a324c2bf677068230d0ff497045d3bb2e173f492bb8a3de83830c3e1ae1` |
| Active firmware | Exact trial PK/KEK/db, Secure Boot on and Setup/Audit mode off |
| SELinux | `strict`, `Enforcing`; gate invoked from `sysadm_t` |
| Root | ext4 on `/dev/mapper/cryptroot` |
| LUKS2 by-id partition | `/dev/disk/by-id/nvme-QEMU_NVMe_Ctrl_GOSH-RUNGATE2-part2` |
| LUKS UUID | `506514ef-8692-449b-9ee6-6d6114f2160e` |
| **Live filesystem UUID**, read by `blkid` under `sysadm_t` | `7562d444-b585-4afb-9228-09dfa5e1965f` |
| Audit | `enabled=1`, `lost=0`, `backlog=0` |

This closes the earlier probe's **missing post-pivot root UUID observation**
for this VM. A live negative replaced the independent root UUID with a
different valid UUID while leaving the signed UKI and disk unchanged. The
final gate returned 1 with `running kernel command line differs from the
reviewed template and UUIDs`; its sanitized private result SHA-256 is
`89262f3b9c00e90a5ff581bc90d607fae19a5edc3069a8d3a78269b4ea27c385`.
Six focused tests also cover malformed pins, command-line overrides, changed
config, wrong root source/subvolume, audit loss and cryptsetup backing mismatch.
The full suite passed 147 tests under host CPU affinity 10,11 and nice 10;
`scripts/check-repo.py`, Python compilation and `git diff --check` passed.

The guest was shut down cleanly from its confined serial console. Both the
preparation and NVMe qcow2 containers passed `qemu-img check`, and the
postboot OVMF varstore still passed the exact-certificate gate. No private
key or root console password was committed or printed. The disposable clone
retains the hash of its now-unavailable test console password; it is not a
production image. The pre-existing libvirt VM remained running.

This runtime check is an operational observation of a **mutable** root.
It cannot prove its own kernel bytes or resist an attacker who already
controls that root and its tools. A physical rollout still needs the
independent signed-UKI/postcopy, ESP, offline release-pair, firmware and
recovery gates, then actual hardware evidence. This VM did not initialize
the host's AMD GPU, R8169 NIC, firmware or physical input devices, and it
did not boot a dm-verity root.
