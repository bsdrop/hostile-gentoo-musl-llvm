# Physical verified-root live boot gate · 2026-10-27 UTC

The [service boot trial](physical-verity-service-own-key-nvme-20261027.md)
reached OpenRC login but did not inspect its running mounts or active firmware
variables. This follow-up exercised the read-only
[`verify-physical-verity-running-boot.py`](../scripts/verify-physical-verity-running-boot.py)
gate after an own-key OVMF/NVMe boot. It is still an emulated hardware trial,
not a physical installation or promotion decision.

## Isolated inputs

The stopped service staging root and previously signed ESP were reflinked to
new private files on encrypted host Btrfs. Only that root clone received a
new, temporary printable LUKS keyslot for serial input. The separately held
original binary key passed a header-level test before and after the trial.
The existing private validation root password was compared in memory with
the verified B image's yescrypt root hash using libxcrypt; only the Boolean
match was printed. No password, hash or LUKS key byte was logged, copied into
the repository or placed in a QEMU command line. The verified ext4 image
and its signed UKI were not changed.

The cloned ESP retained the physical service UKI SHA-256
`905a34543982a5731eb13e7ed7f0d3b0e8b19b35c08a5c498fd55ad0ea2bb72f`.
It also held a **test-only**, read-only-mounted `/gate` directory with the
verifier, its open source dependencies, pinned manifest, command line,
module path allowlist and public PK/KEK/db certificates. Its 14-file
`SHA256SUMS` was checked after copying and again inside the guest; the
independently retained list SHA-256 was
`4af5fdf950b74f7063d56db6f64a79a8d96efb74840cfbda7cf03994a173f8d1`.
The verifier file SHA-256 was
`819e5f62e56cb06c39acdce6205b8e0397145a763718ea0479f6bad4f3334311`.
The extra ESP directory intentionally makes this clone ineligible for the
normal physical ESP inventory gate. It is a transport for this test, not an
approved release artifact.

QEMU used exactly the cloned ESP and LUKS raw disk as emulated NVMe devices,
no Virtio disk or NIC, 2 guest vCPUs and 4 GiB RAM. Its process had host
affinity CPUs 10–11 and nice 10; QMP reported the exact clone paths. The
pre-existing VM remained running. The OVMF code SHA-256 remained
`cc150d941d4f1d39e596dedc545384a66ccfb3c9ba5cf9bc3a54d8d427d4d88f`.

## Live results

The first implementation exposed two real parser mistakes: it tried to
decompress `/proc/config.gz` as zlib instead of gzip, and expected
`veritysetup status` to print a data-block-count field that this version
does not print. The checker was corrected to accept the actual status field
names and to require the live dm-verity mapping size to equal the complete
signed data range. Focused gzip and status tests were added. A temporary
copy in guest `/run` showed the corrected path could proceed; it was not
counted as final evidence. The guest then shut down normally, the updated
14-file bundle was recopied and pinned, and the same clone booted again.

The final boot reached the physical mapping and state-prepared markers,
`switch_root`, OpenRC and a console login. A private password was entered
through the serial socket, and `id -Z` reported a confined `sysadm_t`
administrator. The exact checked ESP bundle was mounted read-only and its
list digest was confirmed in the guest before execution.

The final gate returned JSON success. Its private sanitized report SHA-256
is `05f0995e3182a3b26899a36e302e483b375632c011bf0630859424dcc3dfbd71`.
It checked:

| Live boundary | Observation |
| --- | --- |
| UEFI trust | `SecureBoot=1`, `SetupMode=0`, exact independently pinned PK/KEK/db DER certificates |
| Kernel | `7.3.0-gentoo-u20261027PAMD4HVZ-strict`, exact embedded config and command line, confidentiality lockdown |
| SELinux and audit | strict Enforcing; confined `sysadm_t`; enabled `1`, lost `0`, backlog `0` |
| Root | read-only ext4 on `/dev/mapper/gentooshit-physical-verified-root`; UUID `dab50f26-7014-4a96-8ae2-310b0552af8e` |
| dm-verity | status `verified`, read-only, SHA-256 root hash `e35b193c9e0ec37b100f2634da56b717a591057f159eff032628b116a4656e3c`; mapping covers all 34,359,738,368 data bytes |
| Backing files | two distinct read-only loops backed by the signed B image and tree; tree SHA-256 `30c584daacf45e15fe17055cf35a78782e43032f63b5162de5c5f444860f623f` |
| Encryption | LUKS2 UUID `391b7412-33d0-4387-a894-960de0ccd888` on the independently named NVMe by-id device; Btrfs UUID `8a1f76df-b194-4dc9-a884-f2bec8789d1c` |
| Writable state | `/var`, `/home`, `/mnt/gentooshit-state`, swap subvolume and resolver bind from the reviewed encrypted Btrfs state; `/tmp` tmpfs; required `rw,nosuid,nodev,noexec` flags |
| Modules | exact reviewed physical release tree; all 13 installed in-tree PKCS#7 signatures and path allowlist verified |

The gate reread root mount, dm-verity status and the encrypted device chain
before success. It does not scan every data block at runtime; the previous
offline candidate gate performed complete data verification, while the
kernel verifies individual dm-verity blocks as they are read.

A second runner in the **same pinned bundle** supplied the old VM ext4 UUID
`497928fe-b2c8-4dbf-92de-a698ecdc6e66` as the independent root identity.
It failed with exit code `1` and `independent root_uuid differs from the
signed manifest`. The private negative report SHA-256 is
`31b6f55fc52556e7332fe93d841e439cb12b5809513165a8730f62058a553b82`.

The guest unmounted the test ESP and executed `shutdown -h now` from its
confined root console. QEMU exited without a host-forced reset. The stopped
OVMF varstore again passed the exact public-certificate gate. A read-only
`fsck.fat -n` on a separately extracted ESP partition passed; postboot
varstore and complete ESP SHA-256 values were
`e4a114d866b35812f049cc2882d7a4edc1adb100ca46533230fe7d687dd80061`
and `f82f6dd7e5280c57b0bf166cc863f16009d4ce2868410477425889ebd4acaca1`.
After QEMU released the clone, the temporary LUKS keyslot was removed; the
header returned to the original three slot IDs and the original binary key
still worked. The disposable console key was unlinked from tmpfs.

## Boundary still open

The test gate was transported on a separately hash-pinned **mutable ESP**, not
inside the verified root or independent recovery media. The live check did
not prove which exact EFI BootCurrent path or UKI file firmware selected; the
offline postcopy UKI and cloned ESP checks remain separate evidence. It did
not prove GPU or NIC function, Intel/NVIDIA variants, production key custody,
a full file-level update audit, an actual physical host, or A/B automatic
recovery. These must be completed before a production promotion gate can use
the result.

A [subsequent clone trial](physical-verity-efi-boot-binding-20261027.md)
added the read-only current EFI entry, GPT ESP geometry and B UKI digest
binding to this live checker. Its test-only ESP transport remains an open
production boundary.
