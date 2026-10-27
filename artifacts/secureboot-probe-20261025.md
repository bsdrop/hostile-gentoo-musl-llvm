# OVMF own-key UKI probe — 2026-10-25

This is a firmware acceptance probe, not a Gentoo root boot. The EFI image packaged the host's
CachyOS kernel with a deliberately invalid 13-byte initramfs and a test `root=UUID` command line.
The encrypted Gentoo image was not used.

## Inputs

- OVMF secure code: `cc150d941d4f1d39e596dedc545384a66ccfb3c9ba5cf9bc3a54d8d427d4d88f`
  SHA-256 (`/usr/share/edk2/x64/OVMF_CODE.secboot.4m.fd`, host `edk2-ovmf 202608-1`,
  pacman metadata: signature validated).
- UKI stub: `fafec0d2adf3dd9669cfae049ec11b801c9a94000e0cd86a2cbc02bc60d8e277`
  SHA-256 (`/usr/lib/systemd/boot/efi/linuxx64.efi.stub`, host `systemd 262.1-1`,
  pacman metadata: signature validated).
  `pacman -Qkk` found 0 altered files in `edk2-ovmf`. In `systemd` it found only a locally edited
  `/etc/systemd/resolved.conf`; the stub file was not reported altered.
- Host tools: `ukify 262 (262.1-1-arch)`, `sbsign 0.9.5`, `virt-firmware 26.10-2`.
  Their extracted Arch package signatures were verified with the host pacman keyring before use.
  Package archive SHA-256 values (the corresponding `.sig` files were also downloaded and checked):

  | Archive | SHA-256 |
  | --- | --- |
  | `python-crypt_r-3.13.1-1-x86_64.pkg.tar.zst` | `4d461cc0df61a3f32ca3c730aa30f7f2771d2ad200efee744a18c53787d8e4bf` |
  | `python-pefile-2024.8.26-2-any.pkg.tar.zst` | `9e306ebe8b576a3a3f1d1db658e727253f29948d4145548d4dc3419532905fe5` |
  | `sbsigntools-0.9.5-4-x86_64.pkg.tar.zst` | `6ebac0b099ce964fca8d42a0df6fe298a80e658e59104ddff0f7e7cf988a8a5e` |
  | `systemd-ukify-262.1-1-x86_64.pkg.tar.zst` | `1f05e946ca47e78f3df2cab757148e2c5cb5fc9014dc30339b77a9656dc4c25d` |
  | `virt-firmware-26.10-2-any.pkg.tar.zst` | `e4edf1733edbf8f7154619ec98aad16a2f812a96b4f683591edb0bbd0e521a89` |
- A new OVMF variable store contained exactly one locally generated PK, KEK, and db X.509 cert,
  `SecureBootEnable ON`, and no Microsoft certificate. The signed and modified runs each used a
  fresh copy of that store.
- Signed test UKI SHA-256: `894b994002d51c301ed74d5e3df84d73098974e65e838eadb3920fee0eb91b67`.
- Modified UKI SHA-256: `a797b72e0d0c6a10b107b6e435a21ec36f90bc3c5225d79dba3a7a7ecf397f1e`.
  One `root=UUID` byte was changed after signing.

## Observed results

`sbverify --cert db.crt` returned `Signature verification OK` for the original. `ukify inspect`
showed `.linux`, `.initrd`, `.cmdline`, `.osrel`, and `.uname` with hashes. OVMF logged
`BdsDxe: starting Boot0002 "UEFI Misc Device"`; the kernel then logged `Initramfs unpacking
failed: invalid magic at start of compressed archive` and panicked on root mount. That is the
expected outcome for this intentionally invalid initramfs and proves execution passed firmware.

After one `.cmdline` byte was changed, `sbverify` returned `Signature verification failed` and
`Hash doesn't match image`. OVMF logged `BdsDxe: failed to load Boot0002 "UEFI Misc Device":
Access Denied -- rejected probably by Secure Boot` and fell through to PXE. The modified kernel
did not start. Both probe QEMU processes were stopped via QMP `quit`.

The raw images, varstores, and full serial logs are under ignored, private `qemu-run/secureboot/probe/`.
This probe does not establish LUKS unlock, OpenRC startup, SELinux enforcement, or the Gentoo
kernel's module-signing behavior; those require the separate installed VM run.
