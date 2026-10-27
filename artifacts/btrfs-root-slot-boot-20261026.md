# Signed boot of a disposable Btrfs recovery root · 2026-10-26 UTC

## Preparation and trust boundary

This follows the [root-slot helper probe](btrfs-root-slot-helper-20261026.md).
The encrypted Btrfs VM began on default A (Boot0007), PAMD5B and `@`; B
(Boot0008) held the validated PAMD5D UKI and `@trial`. The A, B and removable
fallback UKI SHA-256 values were, respectively,
`f6a7a709753e0b904920b04864b5eb4d7cb01aed5b65ab60eeff99e13f335646`,
`43b83fd947ae326914841d251fdedfb87f1d7e02efcccc70a573e8edb081fc3e`
and the A value. BootOrder began with A and no BootNext was pending. All
three QEMU processes stayed running with two vCPUs, nice 10 and host
affinity CPUs 4–5. No physical disk or motherboard UEFI variables changed.

The already pinned A export's six SHA-256 values passed its manifest. The
host independently extracted `.linux`, `.initrd`, `.cmdline`, `.osrel` and
`.uname` from the signed A UKI and matched them to that export; the signed
A file retained its hash and passed `sbverify` against the project's own db
certificate. The exported kernel config matched the live PAMD5B build tree.
The host made a private reflink copy of the export, changed only the
reviewed Btrfs command line to `rootflags=subvol=@recovery-probe`, rebuilt
the six-file manifest, and used
[`build-exported-uki.sh`](../scripts/build-exported-uki.sh) to sign a new UKI.
The new signed file SHA-256 was
`c0f4d2e9eee20eb8cbbb15c94dfbd485d350f18089da9df47719bba5d7afe913`.
Its `.linux` and `.initrd` bytes matched A's; the build helper checked every
PE section and the db signature. The original B EFI was preserved as a
separate private file with its original hash and later passed `sbverify`.

[`create-btrfs-root-slot.sh`](../scripts/create-btrfs-root-slot.sh) copied the
read-only pre-firmware A snapshot into writable `@recovery-probe`, with
subvolume ID 266 and UUID `585bbe83-6962-704b-b7ea-48e6736d35e6`.
Its fstab selected that root. The source snapshot stayed read-only. This
source predates A's plain AMD firmware install, so it is a VM boot/recovery
probe, **not a physically validated GPU fallback**.

## One-shot boot and return

The new UKI was copied over pinned SSH to root-owned mode 0600 tmpfs in A.
[`publish-uki-slot.sh`](../scripts/publish-uki-slot.sh) replaced only B after
checking A, the previous B hash, tmpfs staged hash, Secure Boot state and
ESP. The fallback stayed identical to A. The full secure A/B guest verifier
passed with B expected at `@recovery-probe`. Guarded BootNext selected B once
while BootOrder kept A first.

After LUKS unlock, BootCurrent was 0008, PAMD5B ran from encrypted
`/@recovery-probe`, the embedded signed command line selected that same
subvolume, and strict SELinux was enforcing. The full secure A/B verifier
and hardware-candidate verifier each reported zero failures. All 13
installed modules passed PKCS#7 verification; taint, audit loss and backlog
were 0. The recovery root lacked the later firmware package, confirming
the expected snapshot generation. A marker created in this root was absent
after the next normal reboot returned to Boot0007, PAMD5B and `@`; A still
had its plain firmware package and passed the full secure verifier.

The host's original B EFI passed db certificate verification and was copied
back to A's tmpfs. The guarded publisher restored B's original exact hash.
A's full secure verifier passed with B again expected at `@trial`. A guarded
one-shot then booted the restored B: BootCurrent 0008, PAMD5D and `@trial`
were confirmed, the exact 14-file zstd firmware directory gate passed, and
the full secure verifier reported zero failures with taint and audit
loss/backlog 0. A final ordinary reboot returned to Boot0007 and `@`; the
A/B UKI hashes and BootOrder were back to their initial values, and A's
full secure verifier again reported zero failures.

The recovery-root verifier logs were copied to an ignored private runtime
archive, `qemu-run/btrfs-luks-trial-20261026/recovery-probe/guest-verifier-logs.tar`
(SHA-256 `a7b99221b1c8de59757a67a0ced4c70b234ebd18d5626041fbd80d17dcfbc18c`).
After checking its subvolume ID, UUID and marker, the disposable
`@recovery-probe` root was deleted. A, B and the original read-only source
snapshot remained.

## What this establishes

The root-slot helper's output can be selected by an own-key signed UKI,
booted under LUKS2 and strict SELinux, isolated from A, and returned from
without losing the original B candidate. The exercise does not establish
application-consistent snapshots, full userspace-upgrade rollback, automatic
recovery after a hang, physical keyboard/GPU/NIC behavior or anti-rollback.
The VM uses test keys and a trusted host; it does not model a hostile
hypervisor.
