# Static kernel in own-key UKI/LUKS A/B clone, 2026-10-26 UTC

The source VM was shut down cleanly. Its qcow2 passed `qemu-img check`.
A separate Gentoo live ISO received only a tmpfs copy of the LUKS test key
over fingerprint-pinned SSH. It mounted the source disk read-only and the
encrypted A/B clone writable. `stage-versioned-kernel.sh` copied the
`7.3.0-gentoo-u20261026O-strict` kernel, config, build tree, and module
metadata beside the existing releases. The new module tree contains no `.ko`
files. `build-secure-initrd.sh` exported public kernel, initramfs, cmdline,
release and manifest files. The host matched the bzImage embedded config and
release against the export before signing with its own db key. Neither the
signing key nor the LUKS key entered the encrypted root or UKI.

## A real Secure Boot rejection found in the signing helper

The first candidate had SHA-256
`5c0934bb83fba9554b9719f4b27427f5dbdfd71cc782de25f4dd416d2ace5277`.
The helper reported a valid signature **before** extracting PE sections.
OVMF then refused B with `Access Denied -- rejected probably by Secure Boot`
and booted the preserved A slot. On the final file, `sbverify --list` reported
no signature table. This was a toolchain bug in `build-uki.sh`: GNU `objcopy
--dump-section` with no separate output path rewrote the signed input in
place, removing its Authenticode certificate table. A disposable copy of the
previously valid signed B reproduced the mutation. Supplying a distinct
inspection output preserved the signed input's SHA-256 and signature.

`build-uki.sh` now extracts from a separate inspection copy, compares the
signed input's hash before and after extraction, and runs `sbverify` again
**after** inspection. The corrected B has SHA-256
`dbd8a9ba7e019ab465eea94689c68293bc8d029a5c23761f25be2f56cd5d4232`.
Independent `sbverify --cert` and `sbverify --list` on the published host file
passed. The failure was caught by the real firmware trial; a successful
pre-inspection signature check was insufficient.

## Corrected B trial and rollback

The A slot stayed at SHA-256
`0092f01e47eded3e802bf7ce6d0159f7397b6c4adf40652411f19390c8750693`.
The encrypted clone booted A with own-key Secure Boot, LUKS2 root, strict
SELinux Enforcing and taint 0. The full A/B secure verifier reported zero
failures. After replacing only B with the corrected image, `uki-abctl.sh trial`
set BootNext to `0008` while BootOrder still began with A (`0007`). B booted as
`7.3.0-gentoo-u20261026O-strict`: `BootCurrent=0008`, Enforcing, taint 0,
full secure verifier zero failures. The module verifier confirmed
`CONFIG_MODULES=n`, no installed `.ko`, and no loaded modules. The running
kernel config matched the staged config and resolved PCMCIA, CardBus, Yenta,
AGP, and `X86_IOPL_IOPERM` to `n` while retaining Clang ThinLTO.

A normal reboot consumed BootNext and returned to A as `BootCurrent=0007`;
strict SELinux and the full secure verifier still passed. The clone shut down
cleanly and its qcow2 passed `qemu-img check`. Only one project VM ran at a
time with two vCPUs, host affinity 4–5, and nice level 10. The unrelated
host libvirt VM remained running.

This proves the boot and rollback path for a disposable VM clone. It does not
test physical firmware or device drivers, mutable-root rollback, automatic
recovery from a kernel hang, or anti-rollback of an older signed UKI.
