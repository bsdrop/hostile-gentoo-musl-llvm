# Physical dm-verity A/B release contract

This is the acceptance contract for moving the
[own-key physical service VM](../artifacts/physical-verity-service-own-key-nvme-20261027.md)
from a disposable A/B trial to an actual physical release. The
[own-key VM handoff](../artifacts/physical-service-ab-ownkey-handoff-20261028.md)
proved separate B and A live boots, A promotion, and recovery to A after
firmware rejected a signature-corrupted B. The original B trial uses an
older kernel and root generation. The
[later force-off A/B VM trial](../artifacts/physical-forceoff-ab-ownkey-vm-20261028.md)
separately proved own-key B and A live boots with the Gentoo 7.3 force-off
kernel, A promotion, and recovery to A after firmware rejected a corrupted
B signature. Its A was independently signed and booted as the known-good
default before the damaged B attempt. Neither trial is **a physical-host A/B
installation** or a test of a validly signed kernel hang.
The original B service UKI, initrd/state hooks, and
[B host signer gate](19-physical-service-presign-audit.md) are fixed to
`@physical-service-B`. The ordinary mode of
[`uki-abctl.sh`](../scripts/uki-abctl.sh) requires `/` to be the unlocked
`cryptroot` filesystem. Its explicit `--physical-verity-root ROOT_HASH`
mode checks the live read-only dm-verity root, independently supplied root
hash and encrypted read-only image store before changing UEFI selection.
[`publish-uki-slot.sh`](../scripts/publish-uki-slot.sh) has the same explicit
mode for an already verified, host-signed inactive UKI staged on private
tmpfs. Both helpers require the exact standard-GUID `SecureBoot` and
`SetupMode` efivarfs values, require `AuditMode=0` when that variable exists,
and reject a same-named variable under another GUID or malformed attributes.
Both modes have synthetic negative tests. The separate full live acceptance
gates passed in the disposable VM before A promotion. The
[A bootstrap](../artifacts/physical-service-a-initrd-bootstrap-20261028.md)
and independently signed A and B UKIs have their own pinned manifests and
postcopy checks. The trial's temporary unlock keyslot was retired after
the VM run. A future root-content change, validly signed failure recovery,
application-state rollback and physical hardware still need evidence.

## Release identities and custody

Each slot needs its own independently reviewed `physical-file-v1` manifest
with the exact LUKS and store UUIDs, slot name, subvolume, ext4 UUID,
32 GiB data and tree geometry, salt and root hash. The matching UKI must
embed that manifest and its fixed fail-closed command line. The A and B
UKI SHA-256 values, their own-key db certificate, and both manifest digests
must be kept outside the candidate root and ESP. Reflinked images can share
extents, but the final root hashes and signed manifest identities must be
checked separately. A mutable Btrfs subvolume flag is not a signature or
an anti-rollback counter.

The first transition should establish a **known-good A** from the currently
booted physical service content, with a distinct signed A manifest and UKI,
then boot that A before staging a changed B. Only after A has passed its
own live boot gate may B become an inactive candidate. This prevents a
newly built but unbooted A from being treated as the recovery path. Keep a
separate, independently authenticated rescue boot and LUKS header backup.
The original B UKI and image must remain available until A is proven.

## Required release sequence

| Stage | Required evidence before the next stage |
| --- | --- |
| Build | Offline complete-root diff against the reviewed source, signed module inventory, strict SELinux policy and labels, deterministic list of changed files and state migrations. |
| Seal | Private read-only image/tree subvolume; complete `veritysetup verify` of every data block with independently pinned salt/root hash and tree digest. |
| Sign | Host-side pre-sign audit of the **candidate generation** and exact reviewed kernel/initrd/manifest; private db key stays off the guest. The fixed B gate cannot approve a new root hash by changing its caller-supplied digest. |
| Publish | Verify both UKIs and their embedded storage selectors; copy the inactive UKI to the ESP through a synchronized temporary file and rename. Require exact A/B/fallback inventory and unique Boot#### entries bound to the ESP partition number, PARTUUID and LBA range. |
| Trial | Leave known-good A first in BootOrder and as the removable fallback. Set only one-shot BootNext to B. Do not write a promotion variable before B has actually booted. |
| Accept | From B, independently pin and verify the live firmware keys, BootCurrent entry, UKI, kernel config, LUKS chain, dm-verity mapping and root hash, strict SELinux, module signatures, encrypted mounts, audit, and service health. Recheck UEFI and mount identities at the end. |
| Promote | Move B to first in BootOrder only after acceptance. Keep A and its image bootable, then reboot B as the default and exercise an explicit rollback to A. |

To reproduce the initial recovery-bootstrap trial, keep B as the known
default and fallback while testing A. After both signed UKIs, UEFI entries and the
full B live gate agree, mount the ESP read-only at `/boot` with private
permissions. Invoke `uki-abctl.sh --physical-verity-root` with the pinned
`e35b193c9e0ec37b100f2634da56b717a591057f159eff032628b116a4656e3c`
root hash, `trial B`, the independently inventoried B/A Boot IDs and both
UKI SHA-256 pins. The controller checks one active entry for each slot,
exact ESP GPT geometry, B fallback and the encrypted dm-verity mount before
setting only BootNext. Its `promote` action is for the subsequently booted
and fully accepted A; `rollback` restores B as the default. A later changed
B release reverses the known/candidate roles only after A has itself become
a known-good boot.

The existing [physical live gate](../scripts/verify-physical-verity-running-boot.py)
proved the fixed B profile with `slot=B`, its B subvolume, B UKI path and B
content marker. Its A mode requires the independent A manifest/root pin and
A EFI path; the new-key VM passed both one-shot and promoted-default live
gates. The
[`derive-physical-verity-initrd.py`](../scripts/derive-physical-verity-initrd.py)
and [`verify-physical-initrd.py`](../scripts/verify-physical-initrd.py)
now have an isolated A bootstrap mode with separate A state hooks; their
reviewed B service mode remains pinned to B. The VM has now booted and
checked both A and B manifest identities. A future physical release must
repeat those live checks with its actual storage and firmware. It must
preserve the signed opener's refusal to mount the mutable Btrfs store as
an unchecked root.
For the later force-off A/B candidate, pass `--forceoff-service-trial` to
the same live gate. It then requires the new slot-specific manifest SHA-256,
root hash and reviewed content markers; the earlier A bootstrap pins
remain available without that flag. Both force-off slots passed their own
live gates in the disposable own-key VM. The
[run record](../artifacts/physical-forceoff-ab-ownkey-vm-20261028.md)
also documents A promotion, damaged B rejection, final stopped-media
inspection and recovery-key rotation.
The [separate reset trial](../artifacts/physical-forceoff-ab-hang-reset-vm-20261028.md)
paused a validly signed and previously healthy one-shot B in QEMU, issued
one external reset, and rechecked the recovered A with its full live gate.
It did not exercise a guest health detector or physical watchdog.

## Failure and state boundary

After a reset, the one-shot B attempt must fall back to A following a missing
image, modified data block, modified tree, wrong signed root hash, missing
resolver state, or strict SELinux policy failure. For a hang after firmware handoff, a
physical watchdog or independent operator must reset the machine; BootNext
alone cannot reset a hung OS. A watchdog must be tested with a bounded
number of resets and an authenticated A boot, so it cannot create a boot
loop. Corruption handling must not use dm-verity ignore modes or silently
switch to the writable backing filesystem.

The current signed force-off kernel has `CONFIG_WATCHDOG=y` but
`CONFIG_WATCHDOG_CORE=n`, all three considered AMD/Intel/QEMU watchdog
drivers disabled, and `CONFIG_PANIC_TIMEOUT=0`. The
[paused-B reset trial](../artifacts/physical-forceoff-ab-hang-reset-vm-20261028.md)
therefore proves only the external reset and fallback path. For a new
release, select the actual chipset driver in the resolved kernel config
and pass `--watchdog-driver` to the
[physical config gate](../scripts/verify-physical-kernel-config.py) and
host UKI builder. That static gate requires the chosen driver built in,
the watchdog core, `NOWAYOUT`, a bounded panic reboot and no other
considered watchdog driver. It is a prerequisite, **not** proof of an
armed device: Linux watchdogs normally start when userspace opens
`/dev/watchdog`, and `NOWAYOUT` keeps one from being disabled on close
([kernel watchdog API](https://docs.kernel.org/watchdog/watchdog-api.html)).
The [direct-boot trial](../artifacts/physical-watchdog-i6300esb-direct-vm-20261028.md)
and a [fresh own-key UKI trial](../artifacts/physical-watchdog-i6300esb-ownkey-vm-20261028.md)
proved post-userspace QEMU watchdog expiry and recovery of the same LUKS
root. Neither selected an A/B fallback. The UKI trial also showed that
`wdctl` opens the device while querying it and can arm a `NOWAYOUT`
watchdog. Treat opening the device as the start of a timed recovery test;
inspect PCI identity and plan the reset window first.
Measure the target's real watchdog identity and timeout, test one expiry
with A first in BootOrder, and prove A's full live gate after the reset.
For a disposable QEMU trial, the read-only
[`observe-watchdog-reset-vm.py`](../scripts/observe-watchdog-reset-vm.py)
binds QMP to an exact PID, VM name and disk paths, then requires QEMU's
`WATCHDOG(reset)` followed by `RESET` ([QEMU event definition](https://www.qemu.org/docs/master/interop/qemu-qmp-ref.html)).
It records up to one identical duplicate `RESET` notification within
250 ms of the first, and rejects later or third resets during the
observation window; the guest log must separately establish the actual
boot count.
It issues no reset command itself. Start it before
arming the guest watchdog; authenticate the B and recovered A boots with
separate live gates. The event sequence is not by itself a guest health
or physical hardware test.
An early kernel or LUKS-prompt hang occurs before a userspace daemon can
arm a watchdog. That case needs an independently proven firmware/BMC or
operator reset path. If firmware leaves a watchdog running, choose its
boot-time takeover timeout against the measured unlock path; the kernel
documents that `open_timeout=0` lets its core keep pinging indefinitely
([watchdog parameters](https://docs.kernel.org/watchdog/watchdog-parameters.html)).

The disposable VM repeatedly printed an initial failure to unmount
`/run/gentooshit-physical-verity-store`, then unmounted that store and
the verified root during the final shutdown stage. It also printed
`Unable to save dependency cache` after `/var` was unmounted. The latter
matches an [open OpenRC shutdown-order report](https://github.com/OpenRC/openrc/issues/890).
Both messages need a corrected shutdown sequence or a measured acceptance
decision in a **new** signed root; they do not change the already measured
UKIs or establish physical shutdown behavior.

The currently shared writable `@verity-state-v1` holds `/var` and `/home`.
A root rollback does not undo writes made there by B. Before any update that
changes a database, account, package state or service schema, define and
test a compatible forward/backward state format or an explicit recovery
transaction. A Btrfs snapshot alone can lose writes made by users after
the snapshot; it is not an automatic state rollback. The initial VM A/B
exercise can use a root-only marker change with no state migration, but
that result must not be presented as application-consistent rollback.

An older but valid own-key UKI can still be selected after rollback or by
an attacker who can write firmware variables or the ESP. If freshness is
required, design and test a separate monotonic policy tied to the signed
release; Secure Boot and dm-verity authenticate a generation but do not
date it. Finish the VM failure matrix before a real host trial, then repeat
firmware, storage, unlock, GPU, NIC, suspend and recovery tests on each
Intel, AMD and NVIDIA machine actually targeted.
