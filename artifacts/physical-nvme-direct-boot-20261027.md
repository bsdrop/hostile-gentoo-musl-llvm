# Physical-only kernel on emulated NVMe · 2026-10-27 UTC

## Trial inputs and resource boundary

The stopped, encrypted Gentoo build VM disk was reflinked into a separate
private qcow2. Its LUKS2 UUID was
`506514ef-8692-449b-9ee6-6d6114f2160e`; the unlocked ext4 root UUID was
`7562d444-b585-4afb-9228-09dfa5e1965f`. The source guest, booted with its
older VM UKI, built a new Dracut 112 initrd for the already built physical-only
`7.3.0-gentoo-u20261027PAMD4HVZ-strict` kernel. Dracut used a private
SELinux-labeled workspace, `--no-hostonly --no-hostonly-cmdline`, added
`crypt selinux`, omitted `btrfs systemd resume qemu qemu-net virtfs virtiofs
nvdimm`, and compressed with one zstd worker at level 3. It exited 0.

The resulting 11,960,923-byte compressed initrd has SHA-256
`53bd2c0c599e886095bb8ea402c179fea25d1a47e7673e9ffa54d2a80d2e6393`.
The [physical initrd gate](../scripts/verify-physical-initrd.py) passed it
with `--root-fs ext4`: 986 members, `crypt`, `selinux`, `rootfs-block`, no
VM, systemd, resume or Btrfs Dracut module, and the required exact device
nodes. The host copy's hash matched the guest output. The physical kernel
bzImage SHA-256 remained
`a42ab05869863bca3ba34eae0a0c5079ec59cb53dc36299acdab622097c10608`.

The trial QEMU exposed the **only** root disk as an emulated PCI NVMe device
and also offered an xHCI USB keyboard. No Virtio disk or network device was
present. The host launcher admitted 2 guest vCPUs and 4 GiB RAM, pinned the
QEMU process to host CPUs 10 and 11, and set nice 10. It used `-kernel`,
`-initrd` and the reviewed ext4 command-line template with the disk's exact
UUIDs. This is a direct Linux boot: it bypasses UEFI Secure Boot and does not
test a signed UKI or physical firmware.

## Observations and serial-input correction

The kernel reached the Dracut LUKS passphrase prompt on the serial console,
showing that the physical-only kernel and initrd found the NVMe LUKS volume.
The existing serial helper sent the 64-byte test passphrase at 20 ms per
character. Two attempts received `No key available with this passphrase`.
After rebooting the same disposable VM and pacing the **same private key**
at 120 ms per character, no rejection occurred, SELinux-related output
appeared, and the normal `login:` prompt appeared. No raw serial bytes or
passphrase were written to a log or printed in this trial.

[`unlock-secure-vm.py`](../scripts/unlock-secure-vm.py) now defaults to 120 ms
character pacing. A second reboot with that unmodified helper returned
`LUKS key submitted`; an independent serial connection then observed
`login:` with no passphrase prompt, rejection or kernel panic. QMP reported
the guest running. The source and trial qcow2 containers passed `qemu-img
check`; the pre-existing libvirt VM remained running.

The login prompt on this one-disk VM is evidence that NVMe detection, LUKS
unlock, ext4 root selection and ordinary init progressed. The captured
SELinux-related line is consistent with policy activity; its exact bytes
were not retained because the serial stream could echo the private key. This trial did
**not** log in to inspect `getenforce`, loaded policy name, AVC counters,
installed modules, GPU or services after pivot. An ACPI powerdown request
did not stop this minimal direct-boot VM, so the disposable QEMU process was
exited through QMP after observation. `qemu-img check` verifies the qcow2
container; it does not certify the guest ext4 filesystem after that abrupt
exit. The source disk was stopped before cloning and was not attached to
this NVMe trial.
