# Force-off physical-profile A/B own-key VM · 2026-10-28 UTC

This is a **disposable, networkless QEMU trial** of the new Gentoo 7.3
physical-profile kernel with a file-backed dm-verity A/B root inside a
separate LUKS2/Btrfs store. It follows the [candidate and signing
record](physical-forceoff-b-candidate-store-20261028.md). It does not
certify a motherboard, GPU, NIC or application-state rollback.

## Stopped inputs and custody

The fresh OVMF varstore had only the trial's PK/KEK/db, with Microsoft
trust absent. Both 24,001,920-byte UKIs had passed independent host
postcopy PE/payload checks: A SHA-256
`17c4e2662dea205f3651b8c03139e2833562f7bebf3dd06c86706a122b07f678`,
B SHA-256
`ac211785aedd3e4a69bb6072f05dc7cdc479d335838f9404731bf83ed1674039`.
The stopped ESP had exactly those two UKIs and B at the removable
fallback. Its preboot digest was
`05b3fb75b696da92c2903bd1e93ebebb7ee3811490d0e2d55c21185621285fdc`;
a read-only GPT/FAT/UKI inspection passed and a reflink baseline was
preserved. Disposable signing private keys were retired **before** QEMU
started.

The root disk was a private 64 GiB raw LUKS2 image on encrypted external
Btrfs, UUID `2ac1c163-1179-4d20-ab6c-59f697217193`. QEMU used its
own NVMe ESP and root devices, Secure Boot OVMF, 2 vCPUs, 4 GiB, host
CPUs 10–11, no NIC, private serial/QMP sockets and a 200% CPU quota.
The unrelated server VM remained running. The initial LUKS test key was
submitted only through an unlogged serial connection. The existing
private root-console password was also submitted with the serial logger
disconnected; neither secret was copied into the UKI, ESP, guest command
line or serial log.

The guest hashed the **entire** read-only CD-ROM before mounting it on
each measured boot. Its SHA-256 matched the host pin
`ed9a0fd590baa0236ba8f542d6d99d8fc58945acd87b106660d4c92d31166cb0`.
The internal 16-file SHA256SUMS also passed. The ISO was mounted
`ro,nosuid,nodev,noexec`; the ESP was mounted read-only at `/boot`
with private FAT masks.

## Boot selection and live results

| Boot | Firmware selection | Result |
| --- | --- | --- |
| First fallback | `BootCurrent=0003`, B removable UKI | OpenRC login, `sysadm_t`, Enforcing, verified dm-verity B root. |
| B default | `BootCurrent=0005`, BootOrder B first | Full B live gate and A/B read-only ESP pair gate passed. |
| A one-shot | `BootNext=0006`, BootOrder still B first | BootNext consumed; full A live gate passed. |
| A promoted | `BootCurrent=0006`, BootOrder A first | Full A live gate passed again. A was copied to the removable fallback through a synchronized temporary ESP file; A-current/B-candidate pair gate passed. |

Both explicit Boot#### entries selected partition 1 of ESP PARTUUID
`0b07d76c-2d8a-43be-975e-0c10a77f8efa`, LBA start `0x800`,
length `0x40000`, and their respective `\\EFI\\Gentoo\\A.efi` or
`B.efi` paths. B and A live gate reports were copied byte-exactly
from the private serial log after matching the guest's own report digest:
`vm-ownkey/B-live.json` SHA-256
`17de925b2c0e055e1711b19deccd130c9e0fc9cd444d2383bd892f8edc925199`;
all three A boots have the same report bytes, SHA-256
`4aef686c832c2e4c7e3cb1d4eb1aba1a53570f4fe6f2d7bf240df63642aa1a86`.
The reports require the exact active PK/KEK/db, SecureBoot=1,
SetupMode=0, LUKS2/store UUIDs, B or A manifest, pinned kernel/config,
32 GiB read-only dm-verity root hash
`c34c00895e3bd0e0ed3434e3ecef14d726ace4c7b7a975b0bda853cdca62318a`,
strict SELinux Enforcing with `sysadm_t`, 13 signed in-tree modules,
audit enabled/lost/backlog `1/0/0`, and reviewed encrypted state mounts.

## Damaged B and A recovery

With A already accepted as default and removable fallback, an intact B
UKI was saved temporarily in encrypted guest state. A one-bit change to
only the trial ESP's `B.efi` at PE offset `0x30000` produced SHA-256
`51afc8170782567c0ce6a1627e9060d0cbdde120573e3bc71664ff32e24fa5e1`.
A.efi and fallback still matched A. The read-only ESP pair gate rejected
the B candidate; its private error digest is
`673389cd9a8275bd3d5dd075ee4e9860c942c5e38656712808c46105e603db81`.

`BootNext=0005` requested damaged B. OVMF printed `Access Denied --
rejected probably by Secure Boot` for Boot0005, then loaded and started
Boot0006 A. The four selected firmware lines are saved privately, SHA-256
`7ec57aae8f4d22c5603fe4e031584abe9a144efadc05827578ac01bbddedb61d`.
BootNext disappeared; A reached confined login and its full live gate
passed with own keys, verity, SELinux and audit still intact. B.efi was
restored from the encrypted backup through a synchronized temporary
file, and its original SHA-256 returned. The ESP was remounted read-only;
the A-current/B-candidate pair gate passed again. The temporary guest
backup was removed.

## Stopped result and LUKS key custody

OpenRC powered down and QEMU exited 0. The final ESP, with **A fallback**
and original A/B UKIs, has SHA-256
`45fae9bada5ad651fc4cbac8caf5a7c2d05b7119582f9255e5a4b77b3efc2c6a`.
Independent read-only stopped inspection passed exact GPT/FAT, file
inventory, fallback and both PE/payload gates; the whole ESP digest
remained unchanged. The stopped OVMF varstore passed its own-key gate,
SHA-256
`342969699f285b8ad12bef9da06732ae1a235028e88b6033dd0721d7159c6a66`.
QEMU/serial/QMP processes and sockets exited; the unrelated server VM
remained alive.

The new test store had **only** a temporary printable key in LUKS slot 0;
the older trial's slot-3 cleanup procedure did not apply. A dedicated
random 64-byte recovery key was stored outside the repository on the
internal encrypted `/home` volume, owner-only mode 0600. Using the
installed cryptsetup 2.8.8 and its [keyslot
semantics](https://man7.org/linux/man-pages/man8/cryptsetup-luksAddKey.8.html),
the host added that key to slot 1 with the same Argon2id parameters as
slot 0 (512 MiB memory, one thread, time cost 15). The new key passed
`--test-passphrase` before slot 0 was removed. Afterward the header had
only slot 1, the new key still unlocked it, and the old key was rejected.
The temporary key file was unlinked from tmpfs; this is key retirement,
not proof that earlier header snapshots or RAM/swap remnants were erased.

A 16 MiB post-rotation LUKS header backup on encrypted internal home is
byte-identical to the current header and contains only slot 1; SHA-256
`a64441c69dd173b980e1c46cd41b62641fc423e77cb4bb50f581598987f1e17d`.
A new external encrypted-Btrfs `ro=true` recovery subvolume holds exactly
the rekeyed `root.raw`, final `esp.raw` and `OVMF_VARS.fd`, all mode
0400. The root image is a same-filesystem reflink with zero exclusive
extents; the new recovery key passed a slot-1 unlock test on that copy.
Separate complete 64 GiB reads of the stopped source and sealed copy
matched at SHA-256
`8d7d69d2a19a6cdb74691bf83e77971bb88700101dea8311640fa8be3d4bae9b`.
The low-priority hash service exited 0. A private 755-byte recovery pin
record beside the subvolume has SHA-256
`bb06eb4cc1a32d9454a66f925eb7aed45c9e7997029a6cff4d40f9a513f81e9b`;
it binds the root, final ESP and varstore digests and records that the key
is held separately. This reflink snapshot protects against later edits of
the trial file; it is **not** an independent copy of the root data on
another physical device.
The **old preboot root snapshot contains only the retired slot 0** and
must not be treated as a deployable recovery image.
The retained slot-1 key is binary and cannot be entered through the VM's
printable serial passphrase helper. To repeat a serial-only boot, create a
fresh printable test key in owner-only tmpfs, add it to a *writable clone*
as a temporary LUKS slot using the verified slot-1 key, test both slots,
then remove that temporary slot after stopping the VM. The final sealed
recovery snapshot itself must stay read-only.

The orderly shutdown briefly reported that the verified-root store was
busy, then the final shutdown stage unmounted it and QEMU exited 0.
OpenRC also reported an inability to save its dependency cache on this
read-only root. The VM trial does not prove recovery from a *validly
signed* kernel hang, application-consistent state rollback, antirollback
freshness, a hardware watchdog or actual Intel/AMD/NVIDIA device boot.
