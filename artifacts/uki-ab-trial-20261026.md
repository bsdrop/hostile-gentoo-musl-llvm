# Own-key UKI A/B boot trial, 2026-10-26

This run used a private reflink **clone** of the updated encrypted VM. The
original encrypted image and the earlier updated clone were not modified.
QEMU ran with two vCPUs, host affinity CPUs 4–5 (different physical cores),
and nice level 10. The clone's OVMF store retained only the locally enrolled
PK, KEK, and db identities. The test key and OVMF state remain in ignored
private paths under `qemu-run/` and the host state directory.

| Item | Observed value |
| --- | --- |
| ESP | `/dev/vda1`, GPT PARTUUID `e9fe5cac-0667-415b-8e9e-98098756b71a` |
| A | `EFI/Gentoo/A.efi`, Boot0007, SHA-256 `0092f01e47eded3e802bf7ce6d0159f7397b6c4adf40652411f19390c8750693` |
| B | `EFI/Gentoo/B.efi`, Boot0008, SHA-256 `f41709a92b3fd7e7279216ab3b85b6b1dc89c2248506c70c5a6ccf7d6b61ef49` |
| Removable fallback | `EFI/BOOT/BOOTX64.EFI`, same signed bytes as A |
| Boot state at end | BootCurrent 0007; BootOrder `0007,0008,0000,0001,0002,0003,0004,0005,0006`; no BootNext |

Both A and B were independently signed with the same locally controlled db
key and contain the same six UKI inputs. Their whole-file hashes differ
because the PE signing time differs. `sbverify` accepted both before
installation. B was installed through a temporary ESP name followed by a
rename; the existing A and fallback were retained.

## Boot sequence and outcomes

1. With A first in BootOrder, B was initially replaced with an intentionally
   modified `.cmdline` EFI file. `sbverify` rejected it. Setting BootNext to
   Boot0008 and rebooting caused OVMF to reject B and continue to A:
   BootCurrent was 0007 and BootNext was consumed. LUKS unlocked and strict
   SELinux remained enforcing. The modified file's SHA-256 was
   `0e561741fa800f76e920a5e1ab120f729124c5b896d5c592b0a1fb989c06e469`.
2. The valid, freshly signed B replaced that deliberately modified file.
   BootNext 0008 led to BootCurrent 0008, with BootOrder still starting at
   0007 and BootNext consumed. Rebooting without promotion returned to A.
3. `scripts/uki-abctl.sh trial A 0007 0008 A_SHA B_SHA` set BootNext 0008.
   The next boot was B. Running the tool's `promote` action from B reordered
   BootOrder to `0008,0007,...`. A further reboot selected B by default;
   the A/B secure guest verifier reported **zero failed checks**, LUKS was
   active, and strict SELinux was enforcing.
4. `rollback A 0007 0008 A_SHA B_SHA` restored A to first place. A deliberately
   wrong expected hash made `trial` fail before touching UEFI variables.
   After reboot, BootCurrent was 0007, strict SELinux was enforcing,
   `cryptroot` was active, kernel taint was 0, and the A/B verifier again
   reported **zero failed checks**.

The helper checks both pinned file hashes, the root-only ESP file modes,
the active UEFI boot entries' exact ESP PARTUUID and slot paths, Secure Boot,
SetupMode, strict SELinux, and encrypted root before changing BootNext or
BootOrder. `verify-secure-guest.sh --ab` also inventories the ESP and requires
both pinned slot hashes plus a fallback that matches one of them. The normal
single-UKI verifier mode keeps its narrower ESP inventory.

The guest shut down cleanly. `qemu-img check` found no errors in the clone,
and `scripts/verify-secureboot-vars.sh` still matched the OVMF PK, KEK, and
db certificates against the host's exact enrolled identities.

## Limits

This proves UEFI's one-shot BootNext selection and return to BootOrder in
this OVMF fixture. If a candidate passes firmware authentication but hangs,
an operator or watchdog still has to reset the machine before the old slot
can boot. The helper changes UEFI variables only; it does not build, sign,
atomically publish, or validate a new kernel/module set. The two slots in
this experiment contain the **same** OS payload, so this is a boot-selection
and boot-selection rollback test, not a cross-version update test. The prior
source kernel update reused its kernel release and overwrote that release's
module tree, so these A/B observations must not be read as proof that an old
kernel and its modules can coexist. There is no anti-rollback
counter, physical firmware test, or proof of host recovery after power loss.

[UEFI 2.11 Boot Manager](https://uefi.org/specs/UEFI/2.11/03_Boot_Manager.html)
defines BootNext as a one-boot override, deleted before attempting the selected
option. [efibootmgr](https://github.com/rhboot/efibootmgr/blob/main/README)
documents its `-n` BootNext and `-o` BootOrder controls.
