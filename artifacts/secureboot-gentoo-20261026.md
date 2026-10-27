# Real Gentoo Secure Boot and LUKS VM run · 2026-10-26 UTC

This is an observation record for the disposable QEMU fixture, not physical
hardware validation. Private qcow2 files, signing keys, unlock key, LUKS
header backup, host keys, and serial logs remain outside the repository.

| Stage | Observation |
| --- | --- |
| Resource cap | One project QEMU at a time; 2 guest vCPUs, host CPU affinity 4–5, nice level 10 |
| Source | Clean shutdown and `strict-final-20261026` qcow2 snapshot; installed `7.3.0-gentoo-strict` booted enforcing |
| Modules | 11 installed `.ko` PKCS#7 signatures verified against the build certificate; a signed module loaded in the source guest; generated private build key removed |
| Migration | Source attached read-only, 60 GiB destination writable; read-only source `e2fsck` clean; root copied with ACLs and SELinux xattrs |
| LUKS | LUKS2 AES-256-XTS, Argon2id with 1 GiB memory and two lanes; saved 16 MiB header backup matched the live copy by SHA-256 |
| UKI | Host-signed with the locally enrolled `db` key; `sbverify --cert` passed; ESP and host SHA-256 `6a7566f31e03c2d2db40a242455470c7c4180aa7bc928e4f79e34a531755384e` |
| Initramfs | Dracut `crypt` and `selinux` modules present; `pre-pivot` policy-load hook present; `dmesg` showed policy load before switch-root |
| Boot | Two successful unlock/boot cycles, one after a guest reboot; `/dev/mapper/cryptroot` is `/`; UEFI SecureBoot=1, SetupMode=0 |
| Firmware trust after shutdown | `verify-secureboot-vars.sh` again found exactly the local PK, KEK, and db certificates, with no Microsoft anchor or extra db entry |
| Swap | First boot exposed a `default_t` label at `/swapfile`; moved to `/var/swap`, labeled `swapfile_t`; 8 GiB encrypted swap active automatically on reboot |
| Confinement | Strict SELinux enforcing; root SSH `sysadm_t`, desktop SSH `user_t`; final `verify-secure-guest.sh` returned 0 failed checks |
| Desktop | After reboot, headless Sway output, `foot`, HDA analog stereo sink, and logout cleanup passed |
| SSH | New destination Ed25519 host key pinned against live ISO serial fingerprint; password-only login rejected with `Permission denied (publickey)` |
| ESP after boot | Signed UKI plus `loader/random-seed` and `loader/boot-secret-mixin`; verifier rejects other ESP files/directories |

The first direct serial unlock attempts failed although the host test key
passed `cryptsetup --test-passphrase` against the saved header. Pacing each
character of the 64-character key and keeping the socket open while dracut
ran its KDF produced the two successful unlocks. The helper's submission
message alone is not a boot result. The runtime serial logs and signed EFI
file were checked for the literal test key bytes; none contained them.
The VM was cleanly powered off and a verified-state qcow2 snapshot plus a
private OVMF variable-store copy were saved.

The raw audit log contained enforced denials, including `sshd_t` reading
OpenRC state and the desktop test daemons writing the test harness's `/tmp`
log. The audit backlog reported `lost=0`. The tests did not establish zero
AVCs, physical display or audible playback, or Intel/NVIDIA/AMD host boot.
The plaintext source qcow2 remains a separate private test image until
retired; the VM host remains inside the trust boundary.
