# Host-side bzImage/config binding, 2026-10-26 UTC

After the encrypted A/B trial, a review found that `build-exported-uki.sh`
validated the guest-exported `kernel.config` and its manifest but did not
independently bind that config or the `uname` file to the kernel binary.
The live guest had checked its installed binary, but a later mismatched
export could still pass the host's previous checks and be signed.

`verify-bzimage-config.py` now reads the x86 boot-protocol header, checks
the release string, decompresses the gzip ELF payload, extracts its unique
`IKCFG_ST`/`IKCFG_ED` config, and requires byte-for-byte equality with the
exported config. It bounds input, decompressed payload, config, and gzip
candidate counts. `build-exported-uki.sh` runs it before invoking the host
signer and currently requires `CONFIG_KERNEL_GZIP=y`. Other compression
formats fail closed until implemented and reviewed.

The previously exported `7.3.0-gentoo-u20261026M-strict` kernel passed:
its embedded config was 149,108 bytes and SHA-256
`b435fbd692ad199c7efc197a7e6adbdff18db40a914f9c339d13959ede089a80`.
Changing the exported config alone, changing its release file alone, and
substituting a non-kernel binary each caused rejection. A copied export with
the config modified **and its SHA256SUMS manifest recomputed** was rejected
by the full signing command before any EFI output was created. The unchanged
export passed the full host signing path; `sbverify` accepted the resulting
UKI signed with the project's own db certificate. The private host signing
key was not copied into the export.

`build-uki.sh` was also tightened to extract the five payload sections from
the **signed** PE with `objcopy` and compare each against its input before
publishing the output path. The unchanged export passed this revised path
and `sbverify` again. The extra signed image was kept only in the ignored
private QEMU runtime directory; the previously boot-tested B image was not
replaced.

This proves consistency of these three exported inputs for this gzip x86
kernel. A malicious build environment could still produce a binary with a
matching embedded config while changing its code. Reproducible build checks,
source provenance, firmware-specific boot tests, and physical-driver tests
remain separate work.

A later keyless regression suite generates small synthetic bzImages in memory.
It checks one accepted input and rejection of substituted config, substituted
release, missing or duplicate embedded config, and non-kernel input. The
non-kernel case exposed an uncaught `IndexError` in the release-header read;
the verifier now rejects that input with a controlled error. The five tests
run in the repository's read-only CI and do not use the private VM fixture.
