# Physical boot trust and recovery

This continues the [hardware inventory and build choices](13-physical-host-port.md). It is a plan for a target machine, not evidence that one has booted this Gentoo image. The [A/B release contract](20-physical-verity-ab-transaction.md) tracks the still-unmet promotion and recovery requirements.

## Boot trust and recovery on real firmware

### Own-key firmware enrollment and live state

`scripts/enroll-secureboot-vars.sh` modifies an **OVMF file**, not motherboard UEFI variables.
A physical machine needs a reviewed enrollment flow for its specific firmware: back up existing
variables, understand Windows/option-ROM/firmware-update trust requirements, enroll its own PK,
KEK, and db through an authenticated method, and verify Secure Boot plus SetupMode **after a real
reboot**. Never copy the VM's test keys or its `OVMF_VARS.fd` to physical firmware. The signed
UKI and LUKS construction can be adapted only after the storage and input path works from an
independent rescue environment. Verify the full boot chain, unlock prompt, root mapping, swap,
SSH host key, strict SELinux domains, GPU, audio, network, suspend, and recovery on that machine.
After enrollment and the reboot, run the **read-only**
[`verify-physical-secureboot.py`](../scripts/verify-physical-secureboot.py) gate on the target
machine. Supply that machine's three **public** certificates and independently reviewed SHA-256
digests of their DER encoding. The digests must come from an independent record, not from the
firmware being checked. For each certificate, derive the digest with
`openssl x509 -in PK.crt -outform DER | sha256sum` (substitute KEK and db). For example:

```sh
python3 scripts/verify-physical-secureboot.py \
  --pk-cert "$PHYSICAL_PK_CERT" --pk-sha256 "$REVIEWED_PK_DER_SHA256" \
  --kek-cert "$PHYSICAL_KEK_CERT" --kek-sha256 "$REVIEWED_KEK_DER_SHA256" \
  --db-cert "$PHYSICAL_DB_CERT" --db-sha256 "$REVIEWED_DB_DER_SHA256"
```

The gate checks active Secure Boot, SetupMode, AuditMode when present, and one exact X.509
certificate each in PK, KEK and db. It rejects extra allowlisted certificates or hashes, and
checks that variables remain stable across two reads. It does not write efivarfs. The dbx is a
revocation list, so the gate does not require the VM's dummy dbx entry or reject ordinary
revocations. It does not prove firmware enforcement, option-ROM policy, actual UKI execution,
LUKS unlock or recovery; test these separately on the hardware. A root-compromised running OS
can spoof its own efivarfs view. The [synthetic fixture and present-host negative
run](../artifacts/physical-secureboot-readonly-gate-20261027.md) are not a physical own-key boot.
After booting the selected physical-profile UKI, run the separate
[`verify-physical-running-boot.py`](../scripts/verify-physical-running-boot.py)
gate as confined `sysadm_t` root. Supply the intended root partition's direct
`/dev/disk/by-id/` link and independent pins kept outside the candidate root:

```sh
python3 scripts/verify-physical-running-boot.py \
  --release "$REVIEWED_RELEASE" \
  --luks-device "$STABLE_LUKS_PARTITION_BY_ID" \
  --luks-uuid "$ROOT_LUKS_UUID" --root-uuid "$ROOT_FS_UUID" \
  --root-fs btrfs --root-subvol @B \
  --config-sha256 "$REVIEWED_KERNEL_CONFIG_SHA256" \
  --pk-cert "$PHYSICAL_PK_CERT" --pk-sha256 "$REVIEWED_PK_DER_SHA256" \
  --kek-cert "$PHYSICAL_KEK_CERT" --kek-sha256 "$REVIEWED_KEK_DER_SHA256" \
  --db-cert "$PHYSICAL_DB_CERT" --db-sha256 "$REVIEWED_DB_DER_SHA256"
```

For ext4, use `--root-fs ext4` and omit `--root-subvol`. The gate reads the
active firmware certs, exact `/proc/cmdline` template and running embedded
kernel config, `sysadm_t` and strict SELinux, audit counters, the root mount,
LUKS2 header and device-mapper topology, by-id and by-UUID aliases, and the
filesystem UUID. It rereads the device chain before returning JSON. It does
not write firmware variables, remount filesystems or modify BootNext. Run
the independent signed-UKI, ESP and offline release-pair checks as well:
the running system's own observations cannot attest its exact kernel bytes
or defeat a privileged attacker who already controls that root. The
[NVMe/own-key VM trial](../artifacts/physical-running-boot-gate-20261027.md)
passed the live gate and rejected a different root UUID; physical hardware
still needs its own run.
### Physical UKI signing and postcopy checks

The VM's `build-exported-uki.sh` used to require Virtio block and RNG drivers, so it could
not sign a deliberately host-only kernel through its reviewed export path. The helper now
has an explicit **physical profile**. First produce a private export containing `kernel`,
`kernel.config`, `initramfs.img`, `boot.cmdline`, `os-release`, `uname` and their exact
`SHA256SUMS`, then run it on the trusted signing host with a **separate physical** db key
directory. For an AMD/NVMe/USB/R8169 ext4 example:

```sh
GENTOO_KEY_DIR="$PHYSICAL_SIGNING_KEY_DIR" scripts/build-exported-uki.sh \
  --physical-profile --export-dir "$REVIEWED_EXPORT" --output "$NEW_UKI" \
  --root-fs ext4 --storage nvme --input usb --gpu amd \
  --network-driver CONFIG_R8169 --only-net-vendor CONFIG_NET_VENDOR_REALTEK \
  --module-allowlist config/hardware/physical-amd-r8169-modules.allow \
  --host-kvm amd --require-nft-nat \
  --luks-uuid "$ROOT_LUKS_UUID" --root-uuid "$ROOT_FS_UUID" \
  --db-cert-der-sha256 "$REVIEWED_DB_DER_SHA256" \
  --kernel-sha256 "$REVIEWED_KERNEL_SHA256" \
  --initrd-sha256 "$REVIEWED_INITRD_SHA256"
```

Select the actual hardware flags from `host-preflight.sh`; repeat `--input`, `--gpu`,
`--network-driver` and `--only-net-vendor` for additional reviewed paths. Add
`--root-fs btrfs --root-subvol @NAME` for a Btrfs slot. `--require-disabled CONFIG_NAME`
and `--firmware-zstd-only` apply the corresponding config gates. The physical profile
requires `--physical-only`, rejects the VM test key directory and its copied test certificate,
verifies the db certificate against the independently recorded **DER** digest also used by
the efivarfs gate, and requires a resolved config with only the selected modular Kconfig
symbols. The physical signer also requires the independently recorded exact bzImage
SHA-256 from its build/review record and checks it again inside the signed `.linux` section.
Supply LUKS2 and filesystem UUIDs inventoried from the **intended target device**
separately from the export. The signer requires distinct canonical values and refuses a
cmdline redirected to different UUIDs, even when its export manifest has been recomputed.
The
[`verify-physical-initrd.py`](../scripts/verify-physical-initrd.py) requires the independently
recorded compressed initrd SHA-256, opens the bounded zstd/newc archive, requires executable
LUKS and SELinux boot hooks plus exact console/random device nodes, and rejects VM Dracut
modules, embedded `.ko` files, key/login paths, boot-command overrides, and the
verified-root trial hooks.
The signer checks the same pin against the resulting signed `.initrd` section before publishing
the UKI. Derive the reviewed pin from the exact private export in a separate review record;
`SHA256SUMS` inside that export is an integrity manifest, not an independent approval. The
existing private VM initrds fail this physical gate. A newly built, hardware-specific physical
initrd passed this static gate in an [isolated Gentoo clone](../artifacts/physical-initrd-hvz-build-20261027.md),
but a real hardware boot still needs testing; the gate does not prove device support or approve a
physical verified-root design. For a candidate that passes the gate, run it with
`--inventory` and retain its deterministic per-member mode, owner, size, and SHA-256 JSON
outside the target disk. Inspect boot hooks and policy files against their reviewed sources;
the inventory makes differences visible but does not prove what compiled binaries will do.
The existing
`verify-signed-uki.py --cert-sha256` pins the **PEM file bytes**;
`--cert-der-sha256` additionally binds that one PEM certificate to the
independently reviewed DER digest used by the efivarfs gate. Supply both for
a physical candidate. Verify the installed module paths, signatures,
firmware files and the postcopy signed UKI with the separate gates before setting
BootNext. The [builder trial](../artifacts/physical-uki-export-signer-20261027.md) covers
profile rejection and VM compatibility; it is not a signed physical-host boot. This
signer does not make the root-slot and ESP update atomic.
The [initrd gate record](../artifacts/physical-initrd-signing-gate-20261027.md)
shows both existing private VM archives rejected even with their correct hashes.
An [end-to-end private signing trial](../artifacts/physical-uki-signing-trial-20261027.md)
then signed the actual physical-only kernel and Btrfs initrd with a disposable
tmpfs db key and random test UUIDs. A second run exercised the required
independent bzImage pin; a third exercised the separate storage-identity
arguments. Its copied UKI passed the postcopy gate;
wrong pins, tampered bytes and a tampered image with a matching new hash were
rejected. No real firmware trusted that test key and no target root was booted.
Before publishing a normal UKI, and again against the file copied to the ESP,
run the read-only [signed UKI verifier](../scripts/verify-signed-uki.py):

```sh
scripts/verify-signed-uki.py \
  --uki "$ESP/EFI/Gentoo/B.efi" --uki-sha256 "$REVIEWED_B_UKI_SHA256" \
  --cert "$DB_CERT" --cert-sha256 "$REVIEWED_DB_PEM_SHA256" \
  --cert-der-sha256 "$REVIEWED_DB_DER_SHA256" \
  --kernel-sha256 "$REVIEWED_KERNEL_SHA256" \
  --initrd-sha256 "$REVIEWED_INITRD_SHA256" \
  --luks-uuid "$ROOT_LUKS_UUID" --root-uuid "$ROOT_FS_UUID" \
  --root-fs btrfs --root-subvol @B \
  --kernel "$EXPORT/kernel" --config "$EXPORT/kernel.config" \
  --initrd "$EXPORT/initramfs.img" --cmdline "$EXPORT/boot.cmdline" \
  --os-release "$EXPORT/os-release" --uname-file "$EXPORT/uname"
```

Inventory both UUIDs from the intended target, and use the actual slot name;
for ext4 pass `--root-fs ext4` without `--root-subvol`. Keep the SHA-256 pins
outside the target ESP and candidate disk. The verifier
authenticates the PE signature, compares its five payload sections with the
reviewed export, checks the independent kernel and initrd pins and physical archive contents,
checks the kernel's embedded config and release, and rejects
a normal boot command line with a recovery shell or SELinux bypass. The
host running this check needs `sbverify` and GNU `objcopy` in `PATH`. The
reviewed export still needs the physical kernel-config and PCI alias gates;
this command does not establish bootability, firmware support, or Secure Boot
enrollment. Use it only for normal UKIs; the signed rescue image deliberately
has a different command-line policy. A
[PAMD4 trial](../artifacts/signed-uki-postcopy-gate-20261027.md) exercised
the verifier on an existing signed VM image.
For the newer `physical-file-v1` force-off A/B trial, use
`--physical-forceoff-a-bootstrap` or `--physical-forceoff-b-trial` with
`--verity-manifest`, its independent `--verity-manifest-sha256`,
`--verity-slot`, and `--verity-image-uuid`. Those flags require the reviewed
slot-specific manifest hash. Pass `--root-fs ext4` for the mounted verified
image; `--root-uuid` is the encrypted Btrfs image store's UUID from the UKI
command line, while `--verity-image-uuid` is the ext4 image's UUID. Run the
same gate on the signed host output and the exact bytes copied to the ESP.

Before setting BootNext for a physical root slot, run the read-only release
pair gate below.

### Offline release-pair binding

[`verify-release-pair.py`](../scripts/verify-release-pair.py) can run the signed UKI
gate and bind its release to the **target root tree's** fstab, strict SELinux
configuration, kernel and config copies, OS identity, and entire installed module
release. For modular builds it also invokes the signature and depmod-index gate
with an exact **`.ko` path** allowlist (distinct from the Kconfig symbol list used
while signing):

```sh
python3 scripts/verify-release-pair.py \
  --uki "$ESP/EFI/Gentoo/B.efi" --uki-sha256 "$REVIEWED_B_UKI_SHA256" \
  --db-cert "$DB_CERT" --db-cert-sha256 "$REVIEWED_DB_PEM_SHA256" \
  --db-cert-der-sha256 "$REVIEWED_DB_DER_SHA256" \
  --kernel-sha256 "$REVIEWED_KERNEL_SHA256" \
  --initrd-sha256 "$REVIEWED_INITRD_SHA256" \
  --export-dir "$EXPORT" --root-tree "$MOUNTED_B_ROOT" \
  --mapper-device "$TARGET_ROOT_MAPPER" \
  --luks-device "$STABLE_LUKS_PARTITION_BY_ID" \
  --release "$REVIEWED_B_RELEASE" \
  --luks-uuid "$ROOT_LUKS_UUID" --root-uuid "$ROOT_FS_UUID" \
  --root-fs btrfs --root-subvol @B \
  --module-path-allowlist config/hardware/physical-amd-r8169-modules.paths \
  --build-cert-sha256 "$REVIEWED_BUILD_CERT_FILE_SHA256"
```

All pins and the release must come from a record held outside the candidate
root and ESP. For a module-free kernel, omit the module allowlist and build
certificate pin. Use the **same** reviewed db DER digest for the firmware,
builder, postcopy UKI and release-pair checks. The [DER bridge trial](../artifacts/db-enrollment-bridge-20261027.md)
accepted the preserved own-key VM UKI and rejected a wrong DER pin; this is
not a physical enrollment result. The physical gate requires `--root-tree` to be an exact
**read-only mountpoint** of the selected ext4 root or Btrfs subvolume. It checks
the mount source against the supplied `/dev/mapper/NAME`, the mapper's LUKS2
UUID and sole underlying `/dev/disk/by-id/` device through device-mapper sysfs,
and both filesystem UUID aliases. It rereads this topology after scanning the
files, and rejects nested mounts below the selected root. The selected
filesystem must have exactly one mount in the verifier's namespace, with both
the mount and underlying superblock marked read-only in `/proc/self/mountinfo`.
A read-only bind over a writable filesystem fails. It accepts only
Gentoo's exact merged-`/usr` links for `/lib` and `/etc/os-release` within the
reviewed paths. Under enforcing SELinux, the module verifier can give its
private snapshot the standard `modules_object_t` label if `modinfo` initially
cannot read it; it still checks the module bytes and PKCS#7 signatures. For a
copied test tree, `--file-only` skips all mount/device proof and labels its
result accordingly. A writer in another mount namespace, raw block-device
access, a privileged local adversary, or later changes can still mutate the
candidate; the check does not make root userspace immutable or prove a
physical boot. Run the production gate from an offline rescue environment
with the target filesystem mounted once, genuinely read-only. For a dirty
ext4 target, account for journal replay before claiming the device was not
written during mounting; see [mount(8)](https://man7.org/linux/man-pages/man8/mount.8.html).
The [release-pair trial](../artifacts/release-pair-gate-20261027.md) used a
disposable signed UKI, 11 actual Gentoo modules and a read-only inspection of
the present host's mount topology. A later full pass used the running Gentoo
VM's real own-key UKI, LUKS2/Btrfs root and 13 signed modules from a private
read-only bind mount, with a synthetic by-id name for its Virtio disk. The
[mount-isolation follow-up](../artifacts/mount-isolation-gate-20261027.md)
correctly rejects that historical live-VM arrangement under the current
production policy. A [separate LUKS2/Btrfs offline fixture](../artifacts/offline-release-pair-20261027.md)
subsequently passed the full production gate with one read-only mount and a
read-only superblock. It contains the reviewed release files and modules,
not a bootable full OS; a physical target still needs the same check. With
enforcing SELinux, use a mountpoint whose ancestors and module tree are
searchable by `modprobe`'s domain; a private 0700 `/run` ancestor made the
loader-index check fail even when the release content was valid.
### ESP inventory and UEFI entries

After copying both reviewed UKIs to the **real target ESP**, remount that ESP
read-only with restrictive FAT file masks and check that its mounted partition,
GPT EFI System Partition type, UEFI A/B entries and file hashes all agree.
The direct-UKI physical profile also requires an exact ESP inventory:
`EFI/Gentoo/A.efi`, `EFI/Gentoo/B.efi` and
`EFI/BOOT/BOOTX64.EFI`, with only optional 32-byte
`loader/random-seed` and `loader/boot-secret-mixin` data files. Files and
directories must be root-owned and root-only. Any other loader, UKI companion
directory, addon, credential, extension, symlink or nested mount fails the
gate. [systemd-stub documents](https://www.freedesktop.org/software/systemd/man/latest/sd-stub.html#Companion-Files)
that it can collect companion resources from the ESP, so hashing only the
three expected UKIs is insufficient. These two entropy files remain mutable
and are not authenticated by the UKI signature.
Supply pins from a record outside the ESP and candidate root:

```sh
python3 scripts/verify-physical-esp-slot.py \
  --esp "$ESP" --esp-device "$STABLE_ESP_PARTITION_BY_ID" \
  --esp-partuuid "$REVIEWED_ESP_PARTUUID" \
  --known-slot A --known-boot-id "$KNOWN_BOOT_ID" \
  --candidate-boot-id "$CANDIDATE_BOOT_ID" \
  --known-sha256 "$REVIEWED_A_UKI_SHA256" \
  --candidate-sha256 "$REVIEWED_B_UKI_SHA256"
```

Run this after the physical Secure Boot variable gate, the postcopy signed UKI
gate and the release-pair gate, and before writing a one-shot `BootNext`. The
known boot entry must be current and first in `BootOrder`; both active entries
must point to their own UKI on the reviewed ESP; no `BootNext` may already be
pending. The fallback path `EFI/BOOT/BOOTX64.EFI` must equal the known UKI.
The verifier also compares each UEFI `HD(...)` entry's partition start and
length with the kernel's sysfs geometry, converting Linux's 512-byte sector
counts to the disk's logical block units. It rejects a duplicate ESP
PARTUUID among kernel-visible partitions. A reflinked disk image carries its
GPT partition GUIDs with it, so assign fresh GUIDs before attaching a clone
beside its source or treating either one as a physical A/B target. The
[geometry follow-up](../artifacts/physical-esp-geometry-20261027.md) records
the live OVMF result and negative tests.
The ESP must be vfat, mounted read-only at the exact supplied mountpoint,
with a read-only superblock and no other mount of that filesystem in the
verifier's namespace. A mount of another filesystem beneath the ESP also
fails. Its masks must make all ESP entries root-only. A `rw` ESP, a
read-only bind over a writable ESP, or a different device fails.
The [ESP/UEFI gate trial](../artifacts/physical-esp-boot-entry-gate-20261027.md)
covers synthetic state, the present host's expected refusal, and a positive
run against the running Gentoo VM's real ESP and OVMF A/B entries. That VM
needed a namespace-local synthetic by-id alias because its Virtio disk has no
one. The current isolation gate rejects that historical read-only bind trial;
a [stopped-image reflink clone](../artifacts/read-only-esp-full-gate-20261027.md)
then passed the gate as it existed then after its ESP was genuinely remounted
read-only at both the VFS and superblock layers. That run predates the strict
inventory and child-mount checks; it is not a positive run of the current
gate. The [inventory follow-up](../artifacts/physical-esp-inventory-gate-20261027.md)
records their separate tests. The clone was booted from
that ESP before inspection and used a namespace-local synthetic Virtio by-id
alias; a physical ESP still needs the same check with a real stable by-id
path. Because this gate requires `BootCurrent` to be the known A entry, its
current physical workflow runs from a trusted known A boot after remounting
the ESP genuinely read-only. A separately booted rescue medium has a
different `BootCurrent` and cannot pass this exact gate; independent rescue
validation needs a separately reviewed boot-identity policy. The gate does
not write NVRAM or prove that physical firmware actually followed the entry.
The [current-gate VM rerun](../artifacts/physical-esp-current-gate-vm-boot-20261027.md)
then booted a separate clean A/B clone and passed the updated full gate on a
genuinely read-only vfat ESP. It rejected a temporary `/loader/addons`
directory and a child tmpfs mount, then passed again after cleanup. Its
Virtio by-id path was still synthetic and it did not boot physical hardware.

### Two boot environments before a physical trial

For Btrfs A/B slots on one filesystem, the release-pair gate needs a trusted
rescue boot: a running A mount would be another mount of the same filesystem
and fail its isolation check. Keep B mounted once with a read-only superblock,
and verify its UKI and installed release against the independent pins. The
ESP gate instead requires `BootCurrent` to name known A, so reboot the
verified A slot, leave B unmounted, remount the ESP genuinely read-only, and
run the firmware, postcopy UKI and ESP checks with **the same UKI and db
pins**. Compare the recorded release-pair and ESP results before any
BootNext write.

These are two separate trust observations, not an atomic update. Between
them, a privileged writer can change the Btrfs root or raw block device;
the current gates do not seal B across the reboot. A physical rollout needs
an independently verifiable immutable B generation or equivalent block
integrity and a tested rollback protocol. The [read-only ESP clone trial](../artifacts/read-only-esp-full-gate-20261027.md)
proves the second phase on OVMF, while the [offline release fixture](../artifacts/offline-release-pair-20261027.md)
proves the first gate's code path. Neither is a physical update transaction.
Use `cp --reflink=always` for disposable, stopped VM disk images on the same
Btrfs filesystem; copy the matching stopped OVMF variable store too. Reflink
copy-on-write protects the original image from ordinary writes to the clone,
but the clone remains writable and carries the same partition identifiers.
It therefore cannot preserve a verified B root across this two-boot gap.
A read-only Btrfs subvolume flag can also be cleared by a privileged writer;
the [disposable slot experiment](../artifacts/btrfs-reflink-handoff-20261027.md)
checks this boundary. Do not treat a Btrfs `Generation` field or a reflink as
a signed root digest or a boot-time integrity check.
The new verified-root Kconfig option checks only that a physical candidate
contains the required kernel facilities. It does not seal this mutable
Btrfs A/B workflow or approve a physical signed initrd. A later
[physical-profile own-key NVMe pre-pivot probe](../artifacts/physical-verity-own-key-nvme-probe-20261027.md)
used a separately pinned `physical-file-v1` manifest, physical-only kernel,
signed initrd and UKI to reach dm-verity ext4 with strict SELinux Enforcing.
The deliberately stopping probe is a boot-path experiment; it does not make
the physical A/B service release or recovery transaction complete.
A separate [own-key NVMe service trial](../artifacts/physical-verity-service-own-key-nvme-20261027.md)
then reached OpenRC login on a newly sealed physical-module B image and
rejected a missing encrypted resolver state file before pivot. Its state
layout and keys remain VM-only, and the real-host update and rollback gates
are still open.
A later [read-only live service gate](../artifacts/physical-verity-live-boot-gate-20261027.md)
also passed in a confined postboot console session on the own-key NVMe clone,
checking firmware anchors, dm-verity/LUKS, encrypted state, audit and signed
modules. It does not close the physical host or A/B recovery boundary.
A [follow-up EFI binding trial](../artifacts/physical-verity-efi-boot-binding-20261027.md)
additionally checked the live `BootCurrent` entry's GPT ESP path, partition
geometry and the exact pinned B UKI digest against an exclusively read-only
ESP mount. The test-only gate bundle still lives on a mutable ESP, and the
postboot comparison is not a cryptographic measurement of the bytes loaded
earlier by firmware.
A [separate-media trial](../artifacts/physical-verity-independent-gate-media-20261027.md)
removed `/gate` from a new ESP clone and ran the same pinned checker from a
read-only ISO only after comparing its complete digest with a value held on
the host. A changed ISO byte was rejected before execution. This remains a
manual VM bootstrap with a single B slot; a production root must carry a
trusted preflight or use an independently authenticated recovery environment.
A [complete physical service content audit](../artifacts/physical-verity-service-full-content-audit-20261027.md)
then compared the sealed VM source B and physical B at every logical file and
SELinux xattr, checked the exact module tar inventory and reverified both
complete 32 GiB dm-verity data ranges. It passed after the UKI had already
been signed, so the signer still needs a pre-sign approval gate for future
releases.
The [fixed signer-host gate](19-physical-service-presign-audit.md) now
requires a sealed encrypted Btrfs export and independently pinned parser
tools for a subsequent `--physical-verity-service-trial` signature. The
original B UKI predates this gate; a changed release needs new reviewed
manifest, root and module pins.
The [host pre-sign run](../artifacts/physical-verity-host-presign-gate-20261028.md)
passed the complete 742,152-entry delta and both full 32 GiB dm-verity
rechecks; no new signature was issued.
The [physical A/B release contract](20-physical-verity-ab-transaction.md)
records the B-only code paths and the boot, state and failure checks still
required before this service can be promoted or rolled back.
The [verified-root direction](16-verified-root.md) advanced from a
[small rescue probe](../artifacts/verity-root-image-boot-probe-20261027.md)
and [LUKS-internal signed-initrd probe](../artifacts/verity-root-embedded-auto-20261027.md)
to a [full Gentoo image trial](../artifacts/full-gentoo-verity-root-trial-20261027.md).
The full image mounted through dm-verity and supplied an enforcing strict
SELinux policy. Separate data and tree corruption clones were rejected, and a
signed no-hook image could not mount the mutable Btrfs store. A later
[service boot](../artifacts/verified-root-service-boot-20261027.md) reached
OpenRC with separate encrypted writable state. A
[reflinked A/B trial](../artifacts/verified-root-ab-reflink-trial-20261027.md)
booted a changed verified root with a new signed hash, promoted B, returned
to A, and recovered A after a missing-B one-shot failure. These results are
VM-only. A physical update transaction, automatic hang recovery, state
migration and hardware validation remain open. The normal writable Btrfs
slots still retain the physical handoff gap.
An [own-key signed rescue VM trial](../artifacts/btrfs-signed-rescue-20261026.md)
unlocked a LUKS test root and received the authenticated Btrfs stream, but its
maintenance shell ran before SELinux policy loading and its target was plain
Btrfs inside the outer encrypted disk. It is not evidence for a physical
keyboard, nested-LUKS destination or standalone in-image backup verification.
The original `@home` split removes user data from root snapshots, and the
[Portage namespace trial](../artifacts/portage-home-namespace-20261026.md)
hides its normal path during a package merge. Both still share one unlocked
LUKS device. A [separate-key VM trial](../artifacts/btrfs-separate-keyed-home-20261026.md)
now boots root with its own key while a second LUKS2 home remains closed.
Its guarded Portage launcher runs with that mapper closed, and a distinct
home key unlocks the labeled `@home` only when requested. The test passed
open, close, incorrect-key and locked-home Portage checks under strict SELinux.
Trusted root can bypass the launcher or read home while deliberately open.
The [paired root and home backup trial](../artifacts/btrfs-keyed-full-restore-20261027.md)
authenticates a current root stream, root header, own-key UKI and public
certificates alongside the independently signed home stream and header. Its
fresh LUKS2 recovery target uses new, distinct root and home keys. The trial
records the restored VM boot result; it does not substitute for restoring a
physical machine from independent media with its own Secure Boot signer.
The trial's fixed virtio-device migration is not a physical installer;
firmware, input, storage and recovery must be verified on each host.
The VM keeps root SSH available with public keys to automate experiments. A physical host needs
its own administration policy: test a confined admin login and local recovery path, then decide
whether to disable direct root SSH or confine it to a dedicated management network. Do not copy
the VM's authorized key or random test passwords into a physical image.

QEMU user networking exposes only an explicitly forwarded loopback SSH port. The VM also loads
[`nftables-vm.conf`](../config/firewall/nftables-vm.conf) with default-deny input; its only SSH source
is QEMU's `10.0.2.2` gateway. This address cannot administer a real host. Before connecting a physical
server to an untrusted network, choose its actual
NICs, addresses, IPv4/IPv6 routing, and management network, then install and test a persistent
default-deny ingress policy (for example with nftables) that admits only reviewed services.
Keep the console and an independent recovery boot available while testing it. Include the
required DHCP, IPv6 neighbor discovery/router advertisements, and ICMPv6 path MTU traffic
where applicable, and verify both address
families from a separate machine; an IPv4-only ruleset can leave IPv6 exposed. The VM fixture's
`inet` table covers both families, but its QEMU gateway allow rule must be replaced with the
actual management subnet and only the server's reviewed services before physical deployment.
Render a candidate with every real uplink and an explicit management CIDR,
for example:

```sh
scripts/render-host-firewall.py --uplink "$UPLINK" \
  --ssh-source-v4 "$MGMT4_CIDR" > host.nft
nft -c -f host.nft
```

Review the result before applying it from a recoverable local console. Add `--dhcp4`,
`--dhcp6` or `--ipv6-ra` only if the host actually needs those inbound
messages. The rendered policy does not filter an omitted interface or
override another table's rejection. Never use documentation addresses as
real management CIDRs. A source CIDR is not an identity check: retain SSH
public-key authentication and test the management network's anti-spoofing
controls.

A host update needs a staged signed-UKI replacement with a tested fallback, encrypted-root
backup, and a LUKS header backup held separately from the unlock secret. A
[separate encrypted VM clone](../artifacts/uki-ab-trial-20261026.md) tested
two signed UKI slots, UEFI BootNext trial, promotion, and rollback with the
same kernel payload. A later [cross-version encrypted clone](../artifacts/uki-cross-version-20261026.md)
booted a distinct module-free VM kernel from B, returned to the old A kernel
after a one-shot trial, promoted B, then restored A as the default.
An [integrated modular clone](../artifacts/modular-uki-luks-20261026.md)
repeated trial, promotion and rollback with the 13 signed PAMD4 modules and
an independently signed UKI; both the new B and old A releases booted.
Physical firmware behavior, application-consistent userspace rollback, automatic hang recovery,
and anti-rollback remain untested. See [12-secureboot-luks.md](12-secureboot-luks.md)
for exact claims and limits.
