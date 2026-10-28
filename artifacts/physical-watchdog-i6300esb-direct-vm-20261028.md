# QEMU i6300esb watchdog: direct kernel trial · 2026-10-28 UTC

This is a **disposable direct-kernel QEMU preflight** of an actual watchdog
expiry. `-kernel` bypassed UEFI Secure Boot and UKI signature verification.
The root was mutable ext4 inside LUKS2, not the dm-verity A/B release.
It follows the [externally reset A/B trial](physical-forceoff-ab-hang-reset-vm-20261028.md),
which used a host QMP reset rather than a guest watchdog.

## Independent build and inputs

The stopped Gentoo 7.3 build VM passed `qemu-img check` and was copied
byte-for-byte to encrypted external Btrfs. Both QCOW2 files passed
`qemu-img check`; the source was not booted. A 2-vCPU/4-GiB guest with
host affinity 10–11 and a 200% CPU quota booted its old signed UKI only
to build a separate kernel tree. The guest's 21 GiB free root space was
enough. The new release was
`7.3.0-gentoo-u20261028PAMD4HVZCWDT-strict`.

`olddefconfig` changed exactly six resolved symbols from the prior force-off
kernel: the unique `LOCALVERSION`, `I6300ESB_WDT=n→y`,
`WATCHDOG_CORE=n→y`, `WATCHDOG_NOWAYOUT=n→y`,
`PANIC_TIMEOUT=0→30`, and an absent pretimeout governor resolving to `n`.
The QEMU fragment SHA-256 was
`41906916b162e00bb68185fc41198494c6c2c66d44833b7c6a694adf23be8def`;
the new config SHA-256 was
`3fd2edfbf8611a39e6bd23f679f36a55e591ff73a9d91c32f878d159628dc547`.
The host's full physical config gate with `--watchdog-driver qemu-i6300esb`
passed. `make -j2 bzImage modules` exited 0; its 4,384-line log SHA-256
was `5ebdea63715b31657c33c3bf5e417a212d2c33110d28d17e524db4436bb44e5d`
with no warning/error text. The image embedded the exact reviewed config.

| Public output | Host-side result |
| --- | --- |
| `bzImage` | SHA-256 `84f6087f33bf11513c36f4a4bc4606f51dceee168d181b91c3f9f69239c24487`; release and embedded config gate passed. |
| In-tree module certificate | SHA-256 `f8549ac0fb2d62d2724c8e53536e9042ffa26fbdeb434ab4b2af4bfbbe0a8526`. |
| Installed modules | Exactly 13 reviewed `.ko` paths; independent host PKCS#7, dependency-index and public-mode gates passed, with no external modules. |
| Built-in PCI alias | `i6300esb` matched `8086:25ab`; `8086:25ac` was rejected. The actual VM later exposed `8086:25ab`. |
| Normal ext4/LUKS/SELinux initrd | SHA-256 `396c4949866c593218901aa7cb4917a131e3a4ec81a689373cc9e9f0ac49efc1`; host gate passed 983 archive members. |

The first Dracut attempt inherited `qemu`, `qemu-net`, `virtfs`,
`virtiofs` and `nvdimm` modules from the build guest; that image was
discarded before signing or boot. The second attempt explicitly omitted
those and matched the reviewed normal physical module list. Only public
kernel, initrd, certificate, module and index files were exported to the
host. The builder's disposable module-signing private key was logically
unlinked after independent host verification. The builder VM shut down
with QEMU exit 0; this does not prove physical erasure of old key bytes.

## Direct boot, policy boundary and expiry

A stopped reflink of the completed builder QCOW2 initially used zero
exclusive Btrfs extents. QEMU booted that clone from the pinned `bzImage`
and initrd through an emulated NVMe disk, with `-device i6300esb`,
`-watchdog-action reset`, no NIC, 2 vCPUs and host CPUs 10–11. LUKS input
and console password used an unlogged private serial connection.
The running kernel matched the new release and config digest, LUKS UUID
`506514ef-8692-449b-9ee6-6d6114f2160e`, ext4 UUID
`7562d444-b585-4afb-9228-09dfa5e1965f`, `sysadm_t`, strict SELinux
Enforcing, audit enabled/lost/backlog `1/0/0`, and taint 0. The guest
loaded and unloaded the signed `r8169` module normally. QEMU exposed the
Intel `8086:25ab` PCI watchdog; the guest registered `/dev/watchdog0`
with a 30-second heartbeat and `nowayout=1`.

The first attempt to open `/dev/watchdog0` failed: audit recorded an
Enforcing denial of `sysadm_t` writing `watchdog_device_t:chr_file`.
For this **disposable direct VM only**, a local test module added exactly
`allow sysadm_t watchdog_device_t:chr_file { open write };`, source SHA-256
`b4a67d6bff1dd2b8d35676ec0edb090deeefb9bf6bfee4e181341779a022c77a`.
`sesearch` showed that rule and audit lost remained 0. This broad
administrator-domain permission is not a production watchdog policy;
a dedicated service domain and health checks still need design.

After the guest opened and closed the watchdog device, `nowayout` kept it
armed. One QMP attempt rejected a `RESET` without a preceding observed
`WATCHDOG`. A separate read-only raw QMP capture, SHA-256
`b0dcde5b33f2c042bfcfc95d88012af5bd6a7950ae77d4d460cee4146791453a`,
recorded one `WATCHDOG(action=reset)` and two matching `RESET`
notifications 95 ms apart, then no further event for 150 seconds. The
serial log showed one new kernel boot. The observer was tightened to
accept at most one identical duplicate notification within 250 ms while
rejecting later or third resets. A final live run of that observer exited
0: one watchdog expiry, two RESET notifications in one bounded episode,
then no additional reset for 90 seconds. Its private report SHA-256 is
`adbcf642a0d10816e0a45e68900c9a6ff3b9f3ef9e9a6cad081d89ae91754c36`.
The [QEMU 11.1.2 watchdog action source](https://gitlab.com/qemu-project/qemu/-/blob/v11.1.2/hw/watchdog/watchdog.c)
sends a WATCHDOG event before requesting a reset; this trial preserves
the actual event stream rather than inferring it from guest uptime.

After each reset, the guest required a fresh serial LUKS unlock. The final
boot reverified the new release/config, encrypted ext4 UUIDs, `sysadm_t`,
Enforcing, audit lost 0, normal signed `r8169` load/unload and taint 0.
The test-only SELinux module was removed; `sesearch` no longer listed
its watchdog permission. OpenRC shut down normally, QEMU exited 0, and
the stopped QCOW2 passed `qemu-img check`. Its final exclusive use was
81.51 MiB on external encrypted Btrfs; `/home` stayed at 98 GiB free.
The owner-only serial log SHA-256 is
`aa25e1ef26c743a5e40b2173c5719558c4bd94a5e5237ec5537f7742eb52905b`;
neither the LUKS test key nor console password appeared in its bytes.
An idle-I/O, 25%-CPU service read the complete 32,834,125,824-byte stopped
QCOW2 and exited 0: SHA-256
`e42d2823d7d65febf25d52fac3a166dca4c1a8d5ae285a89d5fe8afec44429e8`.
The owner-only 215-byte sidecar SHA-256 is
`3b36e0036089fb5135627ff97e682726cfe965f627346e85c1ccdb056f9afe97`.
The stopped trial image was changed to owner-read-only mode 0400 after
hashing. It still shares most extents with the same-device build clone,
so this is not an independent physical backup.

This proves **post-userspace QEMU watchdog expiry and recovery of the same
direct-boot root**. It does not prove A/B fallback, own-key UKI boot of this
new kernel, detection before watchdog arming, a physical board's watchdog,
or application-state rollback. QEMU's two RESET notifications are recorded
as observed; this trial does not establish why QEMU emitted both.
