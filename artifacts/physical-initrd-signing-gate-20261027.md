# Physical normal-boot initrd signing gate — 2026-10-27

## Boundary closed

The physical `build-exported-uki.sh` profile previously checked the export's
`SHA256SUMS`, kernel/config binding, command line, and separate db identity, but
accepted whatever `initramfs.img` the same export manifest described. It now
requires an **independently reviewed SHA-256** for the compressed initrd. The
new `verify-physical-initrd.py` opens a bounded zstd/newc archive, checks
root-owned executable LUKS/SELinux boot components and the Dracut module
inventory and standard console/random device numbers. It rejects VM, resume,
systemd, and verified-root trial inputs, embedded kernel modules, boot-command
overrides, and common private-key or SSH login paths.
An optional `--inventory` emits every CPIO member's path, mode, owner, size,
and SHA-256 for a separate human review record.
The physical builder refuses a missing or malformed pin before signing.

`build-uki.sh` hashes the extracted signed `.initrd` section against the same
pin before publishing the UKI. This closes the interval in which the export
file could change after the initial gate while `ukify` reads it. The read-only
`verify-signed-uki.py` repeats the pin and physical archive checks on its
private input snapshot and the extracted signed section. The physical
`verify-release-pair.py` path requires and forwards that pin. The VM verified
root path keeps its distinct complete-archive and member approval.

The zstd/newc reader is now shared by the physical and VM trial gates. Its
compressed and expanded caps remain 64 and 128 MiB, respectively; it rejects
unsafe paths, duplicates, malformed fields, nonzero padding, and data after
the CPIO trailer. A newly generated physical initrd must be reviewed and
recorded separately. An export's own `SHA256SUMS` is integrity evidence, not
independent approval.

## Actual archive probes

| Private fixture | Compressed SHA-256 | Structural result |
| --- | --- | --- |
| `modular-luks-trial-20261026` normal ext4 initrd | `ec9ec4d27716bc0fccd7009b9a951fbd4d7612da74322de017c4bffbe44c7494` | Rejected `qemu`, `qemu-net`, `virtfs`, `virtiofs` Dracut modules. |
| `verified-ab-trial-20261027` service-v2 Btrfs initrd | `9d59a72448a49ce3534a5419054f625ed8268df96f25a941929cabac4a205d07` | Rejected the same VM modules; the archive also contains `service-v2.manifest` and verified-root trial hooks, which the physical gate forbids. |

Both fixture files are ignored private VM outputs. The probes supplied their
**correct** SHA-256 pins, so rejection came from the archive policy, not a
digest mismatch. The normal archive expanded to 27,946,496 bytes with 987
members; service-v2 expanded to 30,681,088 bytes with 1,005 members.

## Verification and remaining limit

- Synthetic valid ext4 and Btrfs archives passed. Missing LUKS components,
  non-root ownership, VM/resume/systemd modules, verified-root trial members,
  and wrong independent pins failed.
- Both real ignored VM initrds failed the physical policy with matching pins.
- `python3 -m unittest discover -s tests -p 'test_*.py'`: 136 tests passed
  under host CPU affinity 10,11 and `nice -n 10`.
- `python3 scripts/check-repo.py`: passed, including the unchanged README AI
  disclaimer digest. `bash -n`, `py_compile`, and `git diff --check` passed.

This is a signing-input gate, not a physical boot result. A later
[physical-kernel-target Btrfs initrd build](physical-initrd-hvz-build-20261027.md)
passed it in an isolated Gentoo VM. No physical verified-root manifest or
recovery protocol has been approved, and no Intel, AMD, or NVIDIA target has
booted this candidate. The existing libvirt VM and other workloads were left
running.
