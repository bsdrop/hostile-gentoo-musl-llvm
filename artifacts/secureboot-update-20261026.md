# Own-key UKI update in an encrypted VM clone · 2026-10-26 UTC

The original verified encrypted qcow2 and its OVMF variable store were left
unchanged. A btrfs reflink clone of each was used for this update experiment.
The source VM, update live ISO, and encrypted clone ran **one at a time** with
two guest vCPUs, affinity to host CPUs 4–5, and nice level 10. All disks,
test keys, LUKS header backups, serial logs, and signed EFI binaries remain
outside Git.

The already tested `7.3.0-gentoo-strict` source kernel, config, 11 signed
in-tree modules, build certificate, `Module.symvers`, and external public
certificate were exported through fingerprint-pinned SSH. All 11 PKCS#7
signatures verified against the kernel build certificate. The external module
certificate fingerprint was
`32:61:0D:9B:E6:51:E6:88:99:83:35:8D:06:FF:B9:25:C9:4D:1E:07:8D:92:AA:6C:9A:9C:29:0D:C3:9E:36:1E`.
The private external signing key stayed on the host.

The clone first booted with its original UKI and passed the existing secure
guest verifier. Its old UKI SHA-256 was
`6a7566f31e03c2d2db40a242455470c7c4180aa7bc928e4f79e34a531755384e`.
The source kernel and modules were staged in that clone; installed modules
again verified against the exported build certificate.

An **online** dracut update exposed a strict SELinux boundary. `kmod_t`
could not read a dracut temporary symlink labeled `user_tmp_t`, so `depmod`
failed. Moving dracut's temp work under `modules_object_t` made the command
return success but denied `mknod` and omitted `dev/console`, `dev/null`,
`dev/kmsg`, `dev/random`, and `dev/urandom`. That image was quarantined and
never signed. `build-secure-initrd.sh` now requires all five device nodes.
The check accepted the subsequent valid image and rejected the bad image.
No broad SELinux allow rule or runtime permissive switch was added.

The clone was shut down. The migration live ISO attached the plaintext source
read-only and the encrypted clone as its sole writable disk. Its fresh SSH
host key was pinned from serial; the LUKS test key was transferred only into
live tmpfs. The live ISO opened LUKS2, mounted root and ESP, then ran the
existing chroot initramfs builder. It verified `crypt`, `selinux`, the
pre-pivot policy hook, `cryptsetup`, and all five device nodes. Dracut output
SHA-256 was
`d8064c70d5788c6ba62d6206b7cafa337c37d56448e34bae7530155e19bc`.
The six exported UKI inputs passed their SHA-256 manifest, and exported
kernel/config bytes matched the earlier verified source. The host signed the
new UKI with the same locally enrolled `db` key; `sbverify` passed. Its
SHA-256 was
`0092f01e47eded3e802bf7ce6d0159f7397b6c4adf40652411f19390c8750693`.
The new ESP file matched that hash, with no extra EFI loader left behind.
The live ISO unmounted root and ESP, closed cryptroot, and powered off.

The hardened UKI signer was run again later on the **same six exported input
files**. Both outputs passed `sbverify`, and `ukify inspect --all` reported
identical section contents and hashes. The repeated EFI SHA-256 was
`f41709a92b3fd7e7279216ab3b85b6b1dc89c2248506c70c5a6ccf7d6b61ef49`,
different from the installed EFI. The extracted Authenticode PKCS#7 signatures
contained different `signingTime` attributes (04:24:08 and 04:35:57 UTC);
the PE checksums also differed. Thus the payload inputs were reproduced, but
the **signed EFI bytes were not deterministic**. The installed EFI is the
`0092f01e...` build, whose exact hash was checked before and after boot.

| Running clone observation | Result |
| --- | --- |
| Own-key Secure Boot | SecureBoot `1`, SetupMode `0`; OVMF varstore still had exactly the local PK, KEK, and db after shutdown |
| Encrypted boot | LUKS2 cryptroot mounted as `/`; `/var/swap` active inside it |
| Early SELinux | `dracut: Loading SELinux policy` at kernel time 7.335 s; `dracut: Switching root` at 7.403 s; strict Enforcing after boot |
| New UKI | Running ESP hash matched `0092f01e...` on two boots, including a full reboot after cleanup |
| Modules | 11 installed signatures verified; unsigned and one-byte-modified probe rejected with `Key was rejected by service`; host-signed probe loaded and removed |
| Build reproducibility | `Module.symvers`, public cert, and `/usr/src/linux/.config` synchronized with the running kernel; `modules_prepare` and an in-guest external module build succeeded; that unsigned module was signed on the host and loaded |
| Final guest checks | `verify-secure-guest.sh`: 0 failures after reboot; kernel taint back to `0`; test module and staging files removed |
| Desktop | `user_t` login, 1280×720 headless Sway output, `foot`, HDA analog stereo sink, and clean session exit after final reboot |
| Disk integrity | Closed clone qcow2 passed `qemu-img check`; verified-state internal snapshot and matching private OVMF varstore copy saved |

One serial passphrase attempt on the later boot was rejected; the same private
test key succeeded when resubmitted with the paced helper. Its submission
message alone is not counted as boot evidence. No key bytes were printed or
logged by the helper.

This is a **VM clone update**, not a physical-host update system. It does not
provide an atomic ESP replacement or recovery slot, anti-rollback, tested
proprietary NVIDIA/KCFI compatibility, or boot evidence for real Intel, AMD,
or NVIDIA hardware. The original encrypted fixture remains at its previous
UKI hash; the clone contains the updated UKI.
