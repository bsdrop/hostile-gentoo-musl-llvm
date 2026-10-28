# Physical service A/B own-key handoff trial · 2026-10-28 UTC

This is a disposable VM release transaction built from the
[A bootstrap](physical-service-a-initrd-bootstrap-20261028.md). The A root
is a read-only Btrfs snapshot with **exactly the reviewed physical B ext4
and hash-tree bytes**. Its manifest changes only slot and subvolume. This
exercises a recovery boot path, not application-state rollback or a new
userspace release.

## Pre-publish boundary

The A image and tree were exported from a strict-Enforcing, own-key B VM
through a separate NVMe disk. The host opened that transport read-only at
both VFS and ext4 superblock layers, confirmed complete data SHA-256
`e28118aabd66bbc5a45e8e2d398bb35f3dba867e9a3cf0d158c3daf668621104`
and tree SHA-256
`30c584daacf45e15fe17055cf35a78782e43032f63b5162de5c5f444860f623f`,
then copied only those files to encrypted host Btrfs. They became two
operator-owned mode-`0400` files in a `0700`, `ro=true` subvolume;
fs-verity measurement of the tree was
`49665d587b5829f7c0200e9853e1def8ff91cc5c41932d7d285288e250f3c98a`.
The transport loop was unmounted and detached. The fixed A host gate
verified the complete 32 GiB A data range **twice** with SHA-256 and
dm-verity, then rechecked the tree and subvolume. Its JSON report SHA-256
was `3ca585bd71bd8fd3e4b249b77ad1e8af2aa0b65f8180b0ecdab1889419ae88a3`;
its error log was empty.

The A signer reran that full gate before creating a signed UKI under a new,
disposable, own-key db. Its UKI SHA-256 is
`537997766e41ca899f44c4d5e281b4ff7cd1d6a52555083a2701d13650bb81c6`.
The independent postcopy verifier accepted the PE signature, all payload
sections, manifest and root hash, report SHA-256
`130f0836e4996f671c65a57ae0ace66d17c9d62ca574c8f340a67fea30fa1b05`.
A one-byte changed copy, even with its altered whole-file hash supplied as
the expected pin, failed the PE signature check. Private signing keys have
stayed in owner-only host tmpfs; public cert DER pins are PK
`96e493832d556593436a56f0b9c2a1aeed2b563f98026b1c9a35dee42a0f3dfa`,
KEK `b8a65d8eab92ff5fe241b482efc7734bba7156580a1726ac58d772e22b664dde`,
and db `68bfb03f00145353438dce03ae4be5c6285d6494c388d7f0cd2d23975c5ed983`.

The own-key A/B VM disk is a separate reflinked copy of the stopped A
staging clone. Its `root.raw`, `esp.raw` and fresh OVMF varstore are private
on encrypted host Btrfs. The varstore passed the exact public-cert gate
with Microsoft trust absent; preboot SHA-256 was
`a1488e12f35a33f55cd0d0682c6a1138690112a1cf6033a735f5738a1a95a30d`.
A **read-only pre-publish snapshot** preserves all three files before any
ESP write. Its ESP SHA-256 was
`89cf1b40b497a062eb887ec5b6590a53debe5ab62d357b203bf9e5f21c8132f7`,
identical to the writable trial copy. At this point the ESP still has only
the old-key B UKI at both `EFI/Gentoo/B.efi` and the removable fallback,
SHA-256
`905a34543982a5731eb13e7ed7f0d3b0e8b19b35c08a5c498fd55ad0ea2bb72f`.
It has **no A UKI** and is **not bootable under the new varstore** until
the new-key B UKI is signed and both slots and fallback are installed.

Before publication, UDisks attached and mounted **only the disposable
trial ESP** read-write. The FAT inventory contained exactly the old-key B
and fallback UKIs plus the two loader seed files. Both old UKIs retained
their pinned SHA-256, and the GPT partition remained the inventoried
partition 1 with PARTUUID `e1fe58c9-4732-4853-a083-894a9a2bf462`.
The writable mount changed FAT metadata even without a file copy, so the
trial `esp.raw` was restored from the sealed pre-publish snapshot and
rechecked against SHA-256
`89cf1b40b497a062eb887ec5b6590a53debe5ab62d357b203bf9e5f21c8132f7`.
The mount and loop were detached. The A independent postcopy verifier
accepted the original A UKI again; a publication preflight with no B UKI
failed before attaching the ESP. These are preparation checks, not an A/B
boot or a successful publication.

A separate 16-file read-only Rock Ridge ISO is prepared for the future
postboot live gate. It includes the current A/B checker code, both pinned
manifests, the exact physical module-path list, command-line reference and
the **new** public PK/KEK/db certificates. The ISO has no Python bytecode or
unlisted directories; `xorriso -r` reports its files as root-owned, and its
internal `SHA256SUMS` digest is
`9e4fc852f9bcad9cadce23804eff75bdccf6d0da4fc137df26ee29dfbb6e9a9a`.
The complete ISO SHA-256 is
`ceb9d8b9b61fc987014dcd25c3fae8c658a6adf9a04d85bbfccd25ae92e48835`.
This replaces the unbooted first ISO (SHA-256
`ff5365ede7ab2f9c4249681e79da588108f82ef8d5e39d8e58ae651d1db9ce2e`)
after the ESP verifier began rejecting duplicate malformed UEFI headers.
The replacement was extracted and all 16 files were compared byte-for-byte
with the staged bundle; its internal checksums passed.
The launch script pins that hash and attaches the ISO as a CD-ROM. The guest
must still hash the entire read-only CD-ROM **before** mounting or executing
it, using that host-retained digest; its runner takes the independently
inventoried Boot ID, UKI SHA-256 and by-id devices. No live A/B gate result
is claimed yet.

The unrelated server VM remains running. This run's project QEMU trials
and host audits are confined to host CPUs 10–11; the A staging VM used
2 vCPUs and 4 GiB RAM. The temporary printable LUKS slot 3
exists only on disposable root clones and must be removed after the trial;
the original binary key and source disk slots 0–2 remain intact.

## B signer completion

The new-key B signer repeated the complete sealed host pre-sign audit and
exited successfully. Its JSON report was saved separately and is
**byte-identical** to the final-code B host audit v3, SHA-256
`b0e5b4156540da7bd13156dfc339f4d7dc7d03029ffd53b685ee5ec1cb471996`.
The signer log SHA-256 was
`b2bca77445674e69c65519a78ae77eb3ebf8a1d4e4ce6fce94118bb5f138db30`.
The two read-only FUSE audit mounts were removed before signing completed.

The resulting B UKI SHA-256 is
`e2de7e649f493462bddc3b155b259e191f2294aa514ca15151667961c44896d3`.
An independent postcopy gate accepted its PE signature, kernel/config,
initrd, B manifest, image UUID and dm-verity root under the same new db DER
pin `68bfb03f00145353438dce03ae4be5c6285d6494c388d7f0cd2d23975c5ed983`.
The A UKI passed its independent gate again after B signing. These checks
preceded the A/B boot under the new varstore recorded below.

## Own-key VM boot and A promotion

An old standalone QCOW2 was moved to encrypted external Btrfs only after its
source and copy passed pinned SHA-256 and `qemu-img check`; the local source
was then removed. The disposable PK/KEK/db private key directory was retired
from host tmpfs after both UKIs and the new OVMF varstore passed their gates.
The public certificates remain. This occurred **before** the first new-key
VM boot.

The first trial ESP publication failed before copying a UKI because this
host's UDisks mount output omitted a punctuation mark expected by the
private helper. The exact trial loop was unmounted and detached; the ESP
then matched its pre-publish SHA-256 again. The helper was changed to read
the loop and mount identities from `losetup` and `findmnt` and to clean up a
mount even when output parsing fails. The second publication succeeded.
The stopped ESP SHA-256 became
`cbb1dd9fc5e60a6c6f0f225ad6c52d6b39551c18208913e56978e34edef3f905`.
An independent read-only loop/mount inspection found exactly A.efi, B.efi,
the B removable fallback and the two loader seed files. A and B passed their
PE/payload postcopy gates from the ESP itself, and the loop was detached.

The new-key OVMF first booted the B removable fallback as `BootCurrent=0003`.
Serial login reached `sysadm_u:sysadm_r:sysadm_t`, SELinux Enforcing and the
read-only dm-verity root. The guest hashed the complete CD-ROM ISO against
`ceb9d8b9b61fc987014dcd25c3fae8c658a6adf9a04d85bbfccd25ae92e48835`
before mounting and checking its 16-file bundle. The active firmware gate
accepted the exact own PK/KEK/db with SecureBoot=1 and SetupMode=0.

`efibootmgr -C` created B `Boot0005` and A `Boot0006` without changing the
existing BootOrder. Both entries selected ESP PARTUUID
`e1fe58c9-4732-4853-a083-894a9a2bf462`, partition 1, LBA start `0x800`,
length `0x7f000`, and their own UKI paths. B was put first in BootOrder and
rebooted as `BootCurrent=0005`. Its full ISO live gate passed with the
expected new B UKI, own keys, strict/Enforcing SELinux, root hash
`e35b193c9e0ec37b100f2634da56b717a591057f159eff032628b116a4656e3c`,
13 signed in-tree modules, audit enabled/lost=0, and the reviewed encrypted
state mounts. The read-only ESP pair gate accepted B current/default,
A candidate and B fallback.

With B still first and the fallback unchanged, `BootNext=0006` produced an
A boot. BootNext disappeared, BootOrder remained B first and the A full live
gate passed as `BootCurrent=0006` under its separate manifest. A was then
moved to the front of BootOrder and rebooted as the default; its full live
gate passed again. The serial LUKS automation needed two retries on this
default reboot before a successful third entry, so console timing deserves
follow-up; the authenticated A boot and live gate passed. After this default
boot, the removable fallback was copied through a synchronized temporary
file and renamed to the already verified A UKI while B.efi remained unchanged.
The A-current/default read-only ESP
pair gate then passed with A fallback and B candidate.

## Rejected B candidate and A recovery

In the disposable VM only, one bit at file offset `0x30000` in B.efi's PE
`.linux` section was changed. The independent PE verifier rejected the copy
even when supplied its new whole-file SHA-256
`88badac3af45239d949216dbe80823c18f2981f872ae475650d505f2da1aac13`.
The intact B UKI, SHA-256
`e2de7e649f493462bddc3b155b259e191f2294aa514ca15151667961c44896d3`,
was held temporarily in encrypted guest state. Only the trial ESP's B.efi
was replaced; A.efi and the removable fallback still matched A SHA-256
`537997766e41ca899f44c4d5e281b4ff7cd1d6a52555083a2701d13650bb81c6`.
The read-only A/B ESP pair gate rejected the altered B candidate.

With A first in BootOrder, `BootNext=0005` requested the altered B. OVMF
reported `Access Denied -- rejected probably by Secure Boot` for Boot0005,
then loaded Boot0006. BootNext was consumed. A reached
`BootCurrent=0006`, unlocked LUKS, mounted the verified root, and accepted a
`sysadm_u:sysadm_r:sysadm_t` login with SELinux Enforcing. The complete A
ISO live gate passed after recovery: exact own PK/KEK/db, A UKI and manifest,
dm-verity root, audit enabled/lost=0, 13 signed in-tree modules, and reviewed
encrypted state mounts. This proves the tested *signature-rejected B* path
under this OVMF configuration. It does not prove rollback after a validly
signed kernel hangs or a userspace update fails.

The intact B backup was hash checked and copied through a synchronized
temporary ESP file, hash checked again, and renamed into B.efi. The ESP was
remounted read-only. A.efi and fallback still matched A; B.efi matched the
original B digest. The strict read-only ESP pair gate passed with A current
and default, B candidate, and A fallback. The temporary guest backup was
removed. BootOrder remained `0006,0005,0003,0000,0001,0002,0004`, with no
BootNext left. The guest shut down through OpenRC and QEMU exited normally.

On the stopped trial varstore, the host exact-own-key verifier passed again.
The temporary printable key was proven to unlock **slot 3** on each of the
stopped, writable A staging and A/B trial root clones. It then removed that
key from each clone; both now show only LUKS slots 0–2, and a slot-3 test
unlock fails. The printable secret was unlinked from host tmpfs. The sealed,
read-only *pre-publish evidence snapshot* still contains its historical
slot-3 header. It was not mutated; its corresponding temporary secret has
been retired. Do not use that snapshot as a deployable root image.

## Pending acceptance evidence

The restored ESP pair passed the guest's read-only gate before orderly
shutdown. On the stopped ESP, a read-only loop mount confirmed GPT PARTUUID,
the exact five-file FAT inventory, A/B/fallback hashes, and independent PE
signature/payload gates for both UKIs. The mount and loop were detached.
Automatic watchdog reset, application-state rollback, and real physical-host
results remain unverified.
