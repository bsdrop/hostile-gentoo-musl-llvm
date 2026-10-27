# Built-in PCI alias gate trial · 2026-10-27 UTC

The read-only [PCI alias gate](../scripts/verify-pci-module-aliases.py)
now reads `modules.builtin.modinfo` from an installed candidate kernel, as
well as `modules.alias` for loadable drivers. A request explicitly identifies
which kind of driver is expected. The two files must be from the same kernel
directory when both kinds of request are made in one invocation.

The parser accepted the preserved Gentoo 7.3 VM kernel metadata at
`qemu-run/secureboot-update-20261026/source-export/unpacked/7.3.0-gentoo-strict/modules.builtin.modinfo`
(246,518 bytes; SHA-256
`2d0b16774c5c78e4242515c1b4712ff7d10ce0c908d6af3fee82ceba651116c0`).
That file contains 1,795 built-in PCI alias records. The running host's USB
controller at `0000:02:00.0` reports modalias
`pci:v00001022d000043ECsv00001B21sd00001142bc0Csc03i30`.

| Requested built-in driver | Result against that Gentoo metadata |
| --- | --- |
| `xhci_pci` | Accepted; one matching class-wide PCI alias, reported as `claim=wildcard-device-id` |
| `nvme` | Rejected with exit 1; `xhci_pci` was the matching candidate |

The check only reads the host's sysfs modalias and the saved Gentoo metadata.
It did not boot this Gentoo kernel on the host, load a driver, inspect the
host's actual unlock keyboard path, or prove that the candidate initramfs
contains what that path needs. The saved kernel is a VM fixture, not a
physical-host build. Re-run the gate with the eventual physical candidate's
installed `modules.builtin.modinfo`, its exact target PCI inventory, the
resolved kernel config, and a hardware boot trial.

Synthetic tests also covered a matching and a wrong built-in claim, malformed
or missing metadata, mixed loadable/built-in requests, and a mismatched
candidate directory. The full repository suite passed 70 tests and
`scripts/check-repo.py` passed. No existing VM or block device was changed.
