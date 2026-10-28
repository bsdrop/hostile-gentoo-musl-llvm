# Force-off A/B: externally reset a paused, signed B VM · 2026-10-28 UTC

This was a **disposable, networkless VM failure injection** following the
[force-off own-key A/B boot trial](physical-forceoff-ab-ownkey-vm-20261028.md).
It tested whether a one-shot B boot returns to known-good A after an external
reset. The guest was paused by QMP **after B passed its live gate**. No kernel
bug, guest health detector, autonomous watchdog or physical reset was tested.

## Clone and limits

The input was the final read-only recovery subvolume from the prior trial,
not the retired preboot image. `root.raw` (64 GiB), `esp.raw` (256 MiB) and
`OVMF_VARS.fd` were reflinked into a new private directory on the same
encrypted external Btrfs volume. The initial clone consumed 268 KiB
exclusive; after the guest run and LUKS keyslot cleanup it consumed 4.43 MiB
exclusive. The sealed source subvolume remained read-only. The clone started
with A first in BootOrder and the A removable fallback. Both signed UKIs
were rechecked before launch: A SHA-256
`17c4e2662dea205f3651b8c03139e2833562f7bebf3dd06c86706a122b07f678`,
B SHA-256
`ac211785aedd3e4a69bb6072f05dc7cdc479d335838f9404731bf83ed1674039`.
The OVMF varstore again passed the exact trial PK/KEK/db gate, without
Microsoft trust.

The binary recovery key in slot 1 was tested before a fresh printable key
was added to **only the clone's** slot 0 for serial-only unlock. Both slots
passed a host unlock test. The VM had 2 vCPUs pinned to host CPUs 10–11,
4 GiB RAM, a 200% CPU quota, low scheduling priority and no NIC. The
unrelated server VM continued running. LUKS and console passwords were
sent through an unlogged private serial connection; logging was started
only after login. The signed gate ISO was hashed in each measured guest
boot at SHA-256
`ed9a0fd590baa0236ba8f542d6d99d8fc58945acd87b106660d4c92d31166cb0`
before its read-only mount; all 16 internal checksums passed.

## Boot and reset sequence

| Stage | Observed result |
| --- | --- |
| Known A | `BootCurrent=0006`, BootOrder starts `0006,0005`, no BootNext. Full A live gate SHA-256 `4aef686c832c2e4c7e3cb1d4eb1aba1a53570f4fe6f2d7bf240df63642aa1a86`; read-only A/B ESP pair gate passed. |
| One-shot B | Set `BootNext=0005` while A stayed first. Reboot consumed BootNext; `BootCurrent=0005`, BootOrder still A first. Full B live gate SHA-256 `17de925b2c0e055e1711b19deccd130c9e0fc9cd444d2383bd892f8edc925199`. |
| Injected stall | Host QMP peer credentials, QEMU executable/PID, VM name and exact cloned root/ESP block paths matched before injection. QMP `stop` changed status to `paused` for 10 seconds. Exactly one QMP `system_reset` followed; QEMU returned to `running`. |
| Recovered A | Guest again reported `BootCurrent=0006`, A-first BootOrder and no BootNext. Its full A live report had the same SHA-256 as before; the A/B ESP pair gate passed again. OpenRC powered down and QEMU exited 0. |

The private QMP event record is 150 bytes, SHA-256
`8393e191e970b05a81fc1094bee513a3d3541e60b3bf20c95e356ff39a4d0463`.
The private serial log is 42,383 bytes, SHA-256
`c006a09bd12f81aba4dadd76914025e9b35f07455f1578aa57e00573092ef13d`.
Both are under ignored `qemu-run/physical-forceoff-ab-hang-20261028/`.

The stopped clone's OVMF varstore passed the own-key verifier, SHA-256
`01e37a9cb951abcfd4edb00f38f99968066bf7a0fcaa840302918d0895de21c9`.
Its ESP SHA-256 was
`f3c213ac8a7959fa923af20427140bcf0257c3dd43cb2bf4733d732d8f2ab3d3`;
a read-only stopped GPT/FAT/UKI inventory passed both A/B PE gates with
A still at the removable fallback. The ESP differed from the sealed input
only in FAT metadata and the 32-byte `loader/random-seed`, which changed
from SHA-256 `b704c28f7785a5fe4d8a39e06bb4cd149d0bb79d0bb9871d4bb0bcf215a791cc`
to `259d6e10ef9a35cb8df9c742b4dc176407436d5a588539ca1bcb26ee539f1bcd`.
`loader/boot-secret-mixin` and both UKIs were unchanged. The clone's
temporary LUKS slot 0 was then removed; slot 1 still unlocked, the old
serial key failed, and its tmpfs file was unlinked. This does not prove
erasure of earlier RAM or swap contents.
After slot retirement, a low-priority service with a 25% CPU quota read
the complete 64 GiB stopped clone and exited 0. Its SHA-256 was
`6381bd9170e1355de0b21c1a222b5c285a10d66d157e232d5fb5c31b2627424a`.
The private `root.sha256` sidecar is 208 bytes, SHA-256
`13a50449472e1eb5abdf15ed3d8ccb2222c5b42eca2e99b066a90349b6a615e8`.
All three stopped clone files were then changed to owner-read-only mode
0400; slot 1 still passed a read-only unlock test.
The clone shares most data extents with the sealed source and is not an
independent physical backup.

The external reset path is now exercised for a **validly signed and
previously healthy B**. The 10-second pause was injected by the host;
this is not evidence that a real kernel hang will be detected or reset on
physical hardware. A physical watchdog needs a separate bounded reset
test, and application-state rollback still needs its own transaction test.
The earlier OpenRC shutdown messages about an initially busy verified-root
store and read-only dependency cache also recurred; the final shutdown
stage unmounted the store and root before QEMU exited.
