# Verified-root one-shot automatic VM fallback · 2026-10-27 UTC

The [A/B trial](verified-root-ab-reflink-trial-20261027.md) required a manual
QMP reset after B failed in the initrd. This follow-up put a narrowly scoped
host supervisor around the same **disposable reflinked** encrypted disk and
ESP. It did not change either signed UKI, its root hash, the original disks,
or the four older QEMUs still running at the start of this follow-up.

## Supervisor boundary

The [VM trial supervisor](../scripts/watch-verified-root-vm-trial.py) refuses
to arm B until the QMP socket belongs to the explicitly named QEMU PID and
user, its process is `qemu-system-x86_64`, its name is
`gentoo-verified-ab-trial`, and its `guestdisk` and `esp` raw nodes are the
exact selected clone files. It then checks the guest over pinned Ed25519 SSH:
`BootCurrent=0008`, A first in BootOrder, no BootNext, A's signed dm-verity
root hash, verified mapping status, SELinux Enforcing, Secure Boot on, and
SetupMode off. It sets `BootNext=0009`, verifies the write, and reboots.

The [existing private serial helper](../scripts/unlock-secure-vm.py) submits
the test LUKS key after each boot. The key bytes never appear in the supervisor's
arguments, QMP commands, SSH output or report; the helper reads its owned
0600 file and does not print the bytes. The supervisor waits for a verified
B boot or an already completed fallback to A. If neither is reachable before
the chosen deadline, it sends **one** QMP `system_reset` to the identity-pinned
VM and then requires A to boot with its original dm-verity hash. It does not
retry resets or silently treat a failed recovery as success. A healthy B
return path emits zero QMP resets.

This is a host-side **VM test harness**. QMP is not available to a physical
machine without an external controller. The [QEMU QMP specification](https://www.qemu.org/docs/master/interop/qmp-spec.html)
defines the greeting, capability negotiation and asynchronous events used by
the supervisor; the [QMP reference](https://www.qemu.org/docs/master/interop/qemu-qmp-ref.html)
documents `system_reset`. Physical deployment needs a tested hardware/BMC
watchdog, suitable early-boot feeding policy, failure limits and real
firmware evidence.

## Missing-B failure trial

From verified A, a separate writable mount of the encrypted Btrfs store
renamed B's **read-only** subvolume to `@verity-service-v2-held`. Its UUID
`6835a669-b076-a04e-84e6-4e2dbb3a0758` and content stayed intact; the
signed B initrd could no longer find its pinned path. A remained first in
BootOrder. The supervisor set B as one-shot BootNext, rebooted, and submitted
the LUKS key. With a 180-second trial deadline, no healthy guest boot was
observed. The supervisor then sent one QMP reset and submitted the key for
A. Its report was:

```json
{"known_hash":"0008a8098c16a499d47bb977e15288bcf553405b41138ef267b8da22a233de64","qmp_resets":1,"result":"automatic-fallback","trial_hash":"4621f49468f62ac5c38dcdb7fcafaabd4e0f8842df4b8743cd6a5dc6bb58a441"}
```

The recovered guest reported `BootCurrent=0008`, A first in BootOrder, no
BootNext, the original A dm-verity root hash and read-only ext4 `/`, SELinux
Enforcing, and audit `lost=0`, `backlog=0`. The held B subvolume was renamed
back without changing its UUID or read-only property. Its hash-tree SHA-256
remained `1779e3808ad6cbf0a87dff204a29c2512e0c4dd885413ac284493c433a96de2c`.
This run did not capture B's initrd fatal line; the earlier
[manual-reset trial](verified-root-ab-reflink-trial-20261027.md#failure-boundary-and-remaining-work)
captured that line for the same missing-path fault. Here the direct evidence
is the selected one-shot entry, absence of a healthy boot by the deadline,
the successful QMP reset command, and the verified A boot afterward.

## Healthy-B control and limits

The restored B was then selected with BootNext for a control boot using a
240-second deadline. The supervisor reported `{"result":"trial", "qmp_resets":0}`.
The guest independently reported `BootCurrent=0009`, A still first in
BootOrder, no BootNext, the signed B root hash
`4621f49468f62ac5c38dcdb7fcafaabd4e0f8842df4b8743cd6a5dc6bb58a441`,
the reviewed `GENTOOSHIT_VERIFIED_RELEASE="B-trial-20261027"` marker,
read-only ext4 `/` on dm-verity, SELinux Enforcing, and audit `lost=0`,
`backlog=0`. Thus the supervisor did not reset a successful B boot.
An ordinary reboot after that one-shot trial returned to
`BootCurrent=0008`, the original A hash, and no B marker. The guest then
shut down normally. The stopped OVMF varstore again passed the exact own-key
PK/KEK/db check; the disposable raw disk had no remaining QEMU user.
All four older QEMU PIDs present at the start of this follow-up remained
running. A live wrong-PID QMP preflight was rejected before any command.
The tested supervisor file has SHA-256
`f65b9b43e3d3f56cc3ab14c18159e5776c98ce403c0ca175399b1d8b6324d4d9`.

The supervisor tests **timeout recovery**, not diagnosis of why the guest
was unavailable. A slow but healthy B, SSH/network failure, or a bad guest
host key could affect the outcome; the trial uses a conservative deadline
and refuses a changed SSH key. It does not roll back shared `/var` or `/home`,
prevent an older signed release from booting, authenticate a newly built B
before signing, or validate physical Intel/AMD/NVIDIA hardware.
