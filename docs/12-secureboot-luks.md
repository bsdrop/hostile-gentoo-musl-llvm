# 12 · Own-key Secure Boot, UKI, and LUKS2

This is a separate encrypted VM derived from the refreshed musl/LLVM/OpenRC image. The plain
installer in `scripts/install.sh` still uses GRUB, an unencrypted ext4 root, and a plaintext swap
partition. The encrypted path is a migration, so its source qcow2 remains a plaintext copy until
the operator securely disposes of it. The migration VM attaches both disks, with the source
read-only. The migration regenerates the destination's SSH host keys and D-Bus machine ID. The
user accounts and credentials are still copied, so do not boot the source OS and encrypted OS
at the same time; retire the plaintext source after verifying the encrypted image and backups.

**Use this as the procedure.** Read the security boundary, prepare host signing
tools and keys, then follow migration and postboot checks. The dated probe,
boot, update and A/B outcomes live in the separate
[VM validation record](22-secureboot-luks-validation.md). Start with the
[plain musl VM](09-reproduce.md) if there is no source image yet.

## Security boundary

- The VM enrolls a locally generated PK, KEK, and image-signing `db` certificate in its own OVMF
  variable store. `virt-fw-vars` is invoked with `--no-microsoft --microsoft-kek none`. OVMF runs
  with SMM and pflash secure mode. There is no shim or GRUB in the encrypted image's ESP.
- `ukify` packages the kernel, dracut initramfs, kernel command line, and OS identity in one EFI
  executable. `sbsign` signs that whole PE file with `db.key`, and `sbverify` checks it before
  installation. A change to the kernel, initramfs, or embedded command line breaks the signature.
  With Secure Boot active and `.cmdline` present, systemd-stub ignores EFI invocation arguments
  that try to override that embedded command line.
- The migration formats the root partition as LUKS2 with AES-256-XTS, SHA-256, and Argon2id
  calibrated for 1 GiB memory and roughly 3 seconds of work in the 16 GiB test VM. A passphrase
  unlocks it in dracut at boot. The ext4 fixture puts an 8 GiB swapfile at `/var/swap`; the
  optional Btrfs fixture puts a NOCOW swapfile in a separate `@swap` subvolume and user data in
  `@home`. All three subvolumes live inside the unlocked LUKS container, so
  swap and home blocks are encrypted on disk. The only plaintext partition is the EFI System Partition, which contains
  the signed UKI. Discards and hibernation are not enabled; the initramfs omits dracut's resume
  module and the kernel omits `CONFIG_HIBERNATION`.
- PK, KEK, and db private keys stay in the host user's private state directory, never in the repo,
  guest, ESP, initramfs, or UKI. For a non-test deployment, move PK and KEK private keys offline
  after enrollment, keep `db.key` in a separate controlled signing environment, back up the LUKS
  header and recovery secret separately, and rotate the image signing key under a controlled
  process. This repository's generated keys are **test keys**.
- The host controls the qcow2, OVMF code, and writable firmware variable store. A malicious host
  can replace or reset these, observe guest memory, or capture the LUKS passphrase. Secure Boot here
  authenticates the guest boot chain against *guest disk modification*; it does not make a QEMU
  guest confidential from its host. There is no automatic TPM unlock and no PCR sealing claim.
  qcow2 metadata also exposes disk size and allocation patterns even when root data is encrypted.
  The launchers provide a virtio RNG backed by the host's `/dev/urandom`; its entropy is also inside
  this trusted-host boundary.
- Secure Boot accepts an older UKI still signed by the current db key. This setup has no enforced
  boot-version counter and its dummy dbx does not revoke old images. Keep vulnerable signed UKIs
  out of circulation and plan explicit dbx revocation or a measured-boot policy if rollback is in
  the threat model. The plain source qcow2 is another unencrypted copy until destroyed.
- After boot the ESP held the signed `EFI/BOOT/BOOTX64.EFI` plus
  `loader/random-seed` and `loader/boot-secret-mixin`. The EFI stub's
  [documented behavior](https://www.freedesktop.org/software/systemd/man/latest/sd-stub.html)
  uses the latter as boot entropy/secret inputs even though OpenRC is PID 1.
  They are mutable plaintext ESP data, outside the UKI's PE signature, and
  are not a LUKS unlock key or a TPM trust claim. The running-guest verifier
  permits only these three files and the corresponding directories, so
  added EFI loaders, UKI addons, credentials, or extension images fail its
  reviewed ESP inventory check. This is a post-boot check, not an immutable
  filesystem guarantee.
- The mutable Gentoo root has no dm-verity or IMA appraisal. An attacker who already owns the
  unlocked root can change userspace, SELinux policy files, and future boot inputs. The final
  kernel fragment removes two easy SELinux disable switches, but it is not immutable-root
  enforcement and does not turn a compromised administrator into a harmless one.

Strict SELinux is a separate post-boot policy boundary. See [04-selinux.md](04-selinux.md). Encrypted
root plus a signed UKI does not prove confinement; boot and SELinux must both be checked in the
running guest. The kernel's `CONFIG_MODULE_SIG_FORCE` setting is part of the encrypted image's
kernel fragment, so unsigned loadable modules cannot extend the signed kernel after boot.
The original virtio kernel has **11 signed loadable modules installed and zero loaded
at the observed idle boot**. `config/modprobe.d/hostile-vm.conf` blacklists
their names for modalias autoload, and
`scripts/verify-vm-module-policy.sh` checks the exact installed inventory,
effective blacklist, two legacy LOG aliases, and loaded-module count. This
policy is installed by the VM installer; existing images need the file added
explicitly. A blacklist does **not** prevent explicit `modprobe`, `insmod`, or
a signed module copied from another path. An attempted `install ... /bin/false`
rule failed to block `xt_LOG` because kmod processed its soft dependency and
still inserted the module; that experiment was removed rather than being
reported as a working deny rule. The tested VM-only `-u20261026M-strict`
kernel compiles those modules out (`=n`): its running config has zero `=m`
options and its installed tree has zero `.ko` files. Physical GPU and network
builds need a separate inventory and policy.
The kernel embeds its build configuration and exposes `/proc/config.gz`, letting the guest
verifier read the *running kernel's* options rather than trusting a separate config file on disk.
The kernel build's module-signing private key is removed from the copied root. A later kernel
update generates a new build key and requires signing a new UKI; retain private build keys only
for as long as needed to package that update.
Out-of-tree kernel modules will not load unless they are signed by the trusted kernel build key;
ordinary Portage upgrades cannot silently add them after that private key is removed.
This describes the original encrypted image booted on 2026-10-26. A later
[source-VM module trust experiment](../artifacts/external-module-trust-20261026.md)
embedded a host-held external certificate in a rebuilt kernel. A **clone** of
the encrypted image was subsequently updated to a newly signed UKI with that
kernel and booted successfully; the original encrypted fixture remains at its
previous UKI. See [the clone update record](../artifacts/secureboot-update-20261026.md).

## Host preparation

The host needs QEMU/KVM, the matching OVMF secure-boot code and empty vars template, OpenSSL,
`virt-fw-vars`, `ukify`, `sbsign`, and `sbverify`. These are **host build tools**; the Gentoo guest
still boots OpenRC. The scripts find system tools or a private extract under `qemu-run/tool-root`.
For the 2026-10-25 run, exact Arch package archives for `virt-firmware 26.10-2`, `systemd-ukify
262.1-1`, `sbsigntools 0.9.5-4`, `python-pefile 2024.8.26-2`, and `python-crypt_r 3.13.1-1` were
downloaded into ignored `qemu-run/tool-cache`. Their package signatures were verified with the host
pacman keyring before extraction. No host package was installed. The `linuxx64.efi.stub` used by
`ukify` came from the host's installed systemd package; it is an EFI application, not the guest's
init process. Record the stub hash when building a final image.

Generate the keys once and enroll an **empty** OVMF variable template:

```sh
scripts/create-secureboot-keys.sh
scripts/enroll-secureboot-vars.sh
```

For a fresh disposable hierarchy, set
`GENTOO_SECURE_CN_PREFIX='Example Organization'` when creating the keys.
Use the same `GENTOO_KEY_DIR` for creation and enrollment. This changes the
certificate subjects; it does not make online trial keys suitable for a
production PK/KEK custody plan. The prefix accepts only ASCII letters,
digits, spaces, dots, underscores and hyphens.

The default key directory is `~/.local/state/gentooshit-secureboot` (mode `0700`); key files and
the output varstore are mode `0600`. The scripts refuse to overwrite existing keys or varstores.
Record the printed SHA-256 certificate fingerprints and inspect the varstore:

```sh
source scripts/secure-tool-env.sh
virt-fw-vars --input qemu-run/secureboot/OVMF_VARS.fd --print --verbose
```

The enrollment helper runs the varstore verifier on its temporary output
before publishing it. That verifier extracts each certificate and checks its
SHA-256 fingerprint against the corresponding local certificate. Certificate
subject names may use your own organization name. Expect exactly
one local X.509 certificate each for PK, KEK, and db under their standard UEFI
GUIDs, `SecureBootEnable: ON`, `CustomMode: off`, and no Microsoft certificate.
The verifier rejects duplicate or wrong-GUID trust variables. `virt-fw-vars`
also creates a dummy dbx entry; it is not a maintained
revocation list.
`launch-secure-disk.sh` reruns this exact-certificate check on the mutable varstore before each
boot and refuses a missing or changed trust anchor, or an extra hash entry in `db`. A disposable
copy with an added `db` hash was rejected by this check. This test policy also pins the initial
dummy dbx hash; a deliberate future revocation update needs review and a corresponding verifier
change. Both disposable varstores still passed after OVMF had booted the signed/rejected probe
images and written its normal Boot variables.

## Migration and UKI build

This is the procedure used for the booted encrypted VM. The source
installation must be finished and booted under strict/enforcing SELinux before
building the final `-strict` kernel. Build a kernel using
`kernel-base.fragment`, `kernel-hardened.fragment`, and `kernel-crypt.fragment`; verify
`CONFIG_DM_CRYPT=y`, `CONFIG_CRYPTO_XTS=y`, `CONFIG_MODULE_SIG_ALL=y`, and
`CONFIG_MODULE_SIG_FORCE=y`, then install it and its signed modules. Install
`sys-fs/cryptsetup` and `sys-kernel/dracut` in that source guest. Dracut must produce a
non-systemd initramfs for the exact installed kernel release.
`scripts/prepare-luks-source.sh` performs the package merge, fragment merge, config assertions,
kernel build, module install, PKCS#7 signature verification for every installed `.ko`, GRUB
refresh, and a final installed-path SELinux relabel and policy-context check in
the completed source guest. Copy it with `scripts/verify-module-signatures.py`
and `scripts/reconcile-installed-selinux-labels.sh` together to `/root/`, then copy the base, hardened, crypto,
and enforcing fragments to `/root/`. The verifier extracts each module's detached signature and
checks it against the kernel build certificate with OpenSSL. It does not rely on `modinfo -F signer`,
which was empty for valid Gentoo-built modules in the refreshed VM. If the kernel and modules were
installed but a later verification step failed, run `prepare-luks-source.sh --finalize-installed`
after correcting that step; it checks the current and installed configs, verifies all modules,
refreshes GRUB, removes the generated private signing key, and runs the same
label reconciliation without rebuilding the kernel.
The helper requires a
booted strict/enforcing guest, then starts from `defconfig` and merges all four
fragments. It builds the first `-strict` kernel; that kernel cannot be a
precondition for this step.
For an older already-booted source, the [separate label helper](../scripts/reconcile-installed-selinux-labels.sh)
can be run as root with `--check` and then `--apply` after reviewing the
reported paths. A [2-vCPU clone test](../artifacts/selinux-postmerge-hook-20261026.md#2026-10-29-source-reconciliation-helper)
repaired the known 902 temporary labels and 150 other policy mismatches;
reboot and rerun the current verifier before migration. That old clone's
`--finalize-installed` run stopped on a missing `CONFIG_NF_TABLES=y` before
reaching the newly added final relabel call, so this record does not claim a
complete kernel-preparation rerun.
Its individual commands can also be run by hand. After this rebuild, the
source guest was rebooted and the final kernel was checked **before** it was
powered off for migration. For an existing source image, run the **current
repository** verifier over the already fingerprint-pinned SSH connection;
an older verifier installed inside the image may miss later checks:

```sh
GENTOO_RUNTIME_DIR=qemu-run/validation-20261025 GENTOO_SSH_PORT=2225 \
  scripts/verify-current-plain-guest.sh --final-kernel
```

Use the runtime, port and SSH key for your own source VM. The result must be
`0 checks failed`. A [2026-10-28 recheck](../artifacts/selinux-postmerge-hook-20261026.md#2026-10-28-recheck-of-the-older-musl-source-image)
found that the historical image's installed old verifier passed despite
hundreds of `portage_tmp_t` labels; the current verifier rejected them. The
migration `--preflight` mounts the stopped source read-only and rejects
`portage_tmp_t` or absent labels under `/etc`, `/usr` and `/opt` before writing to the
destination. It also requires the source's root-owned `/etc/portage/bashrc`
to match the reviewed post-merge hook exactly. For both ext4 and Btrfs targets,
it checks the saved strict policy files, source `dracut` and `cryptsetup`, and
an ESP kernel whose embedded release and Kconfig match its separate config.
The current verifier supports gzip-compressed x86 bzImages; another kernel
compression format needs a reviewed parser before this preflight can accept it.
The offline label audit streams directory entries, reports the first eight
paths for each error type, and refuses trees above two million entries or
256 directory levels; those limits bound live-ISO work on a larger host.
An older source may also fail the current verifier's narrower WirePlumber
policy check even after its file labels are repaired. The
[tested policy update](04-selinux.md#reviewing-a-denial-without-broadening-home)
installs a dedicated `.conf` type before the source is powered off for
migration; reboot and rerun the current verifier after applying it.
The [live ISO preflight
record](../artifacts/selinux-postmerge-hook-20261026.md#live-iso-migration-preflight)
includes a stale-source rejection and a clean-source pass. This narrow
offline check does not replace the booted source verifier: `rsync -aHAXS`
preserves other wrong SELinux xattrs too. Relabel and reboot the source if
the current verifier fails; a [full-context recheck](../artifacts/selinux-postmerge-hook-20261026.md#2026-10-29-full-installed-context-sweep)
found 150 non-temporary mismatches in the older plain source after its
temporary labels were fixed. Signed-module and dm-crypt changes also need
verification on the running kernel. The tested minimal ISO had no trusted
`matchpathcon` or `setfiles`; the installer never executes source-owned
programs merely to inspect its labels. See the
[common preflight trial](../artifacts/selinux-postmerge-hook-20261026.md#2026-10-29-common-source-boot-preflight).

Create a new 60 GiB qcow2 in `qemu-run/secureboot/`, with private permissions; the migration
script refuses destinations below 40 GiB to leave room for encrypted swap and later full-LTO
builds. Boot the live ISO
with the completed source disk exposed read-only as `/dev/vda` and the new disk as `/dev/vdb`:

```sh
mkdir -p -m 700 qemu-run/secureboot
umask 077
qemu-img create -f qcow2 qemu-run/secureboot/gentoo-encrypted.qcow2 60G
scripts/launch-migration.sh
```

For a different verified live ISO, set `GENTOO_ISO` and its independently
verified `GENTOO_ISO_SHA256`; the migration launcher checks the digest before
starting QEMU.

In another terminal, run `GENTOO_RUNTIME_DIR=qemu-run/migration python3 scripts/vmctl.py` to
connect the live ISO's serial console; its input FIFO and log stay in the private migration
runtime.

In the live guest's serial root shell, mount the scoped `hostshare` 9p directory at
`/mnt/hostshare` and run `scripts/enable-live-ssh.sh` from it. That helper installs only the
baseline public key into the live environment, starts key-only SSH, and prints its Ed25519
host-key fingerprint on serial. Before transferring a key over SSH, pin that fingerprint on
the host with `GENTOO_RUNTIME_DIR=qemu-run/migration GENTOO_SSH_PORT=2226
scripts/pin-guest-hostkey.sh --fingerprint SHA256:...`, substituting the actual serial value.
Use the resulting `qemu-run/migration/guest_known_hosts` with SSH or SCP and require strict
host-key checking. Put a high-entropy unlock
key in `/run/secure-migrate/luks-key` (tmpfs, mode `0600`).

For a disposable test, generate that key as 64 printable random hex characters on the host with
`umask 077; printf '%s' "$(openssl rand -hex 32)" > ~/.local/state/gentooshit-secureboot/luks-test-key`.
Transfer it over the verified live-guest SSH connection into `/run/secure-migrate/luks-key`;
do not type it into a command line or put it in the 9p share. The file has no trailing newline so
the same characters can be entered at dracut's passphrase prompt. Then run:

```sh
GENTOO_RUNTIME_DIR=qemu-run/migration GENTOO_SSH_PORT=2226 scripts/gssh \
  'install -d -m 700 /run/secure-migrate'
scp -F /dev/null -P 2226 -i ~/.ssh/id_ed25519 \
  -o StrictHostKeyChecking=yes -o GlobalKnownHostsFile=/dev/null \
  -o "UserKnownHostsFile=$PWD/qemu-run/migration/guest_known_hosts" \
  ~/.local/state/gentooshit-secureboot/luks-test-key \
  root@127.0.0.1:/run/secure-migrate/luks-key
GENTOO_RUNTIME_DIR=qemu-run/migration GENTOO_SSH_PORT=2226 scripts/gssh \
  'chmod 600 /run/secure-migrate/luks-key'
```

Set `GENTOO_SSH_KEY` for `gssh` and replace the `scp -i` path if the private key
matching the VM's public key is elsewhere. These commands keep the live ISO's
fingerprint-pinned host key as the only SSH trust anchor.

Inside the live guest, run:

```sh
/mnt/hostshare/scripts/migrate-to-luks.sh --source /dev/vda --dest /dev/vdb --preflight
/mnt/hostshare/scripts/migrate-to-luks.sh --source /dev/vda --dest /dev/vdb --wipe
```

`--wipe` destroys `/dev/vdb`. The migration launcher holds the baseline VM's runtime lock and
checks both qcow2 files for existing users, preventing a normal baseline launch from racing the
read-only copy. The migration script rejects a writable source disk, an identical source and
destination, mounted partitions, and a key file outside tmpfs. It copies the root preserving
owners, ACLs, and SELinux xattrs, creates LUKS2 root and an encrypted swapfile, writes UUID-based
`fstab`, regenerates SSH host keys and the machine ID, and generates
`/root/secure-boot/boot.cmdline` with the real LUKS and root UUIDs. Record and verify the new SSH
host-key fingerprint printed on the migration serial console. After the encrypted guest boots,
pin that value separately with `GENTOO_RUNTIME_DIR=qemu-run/secureboot GENTOO_SSH_PORT=2227
scripts/pin-guest-hostkey.sh --fingerprint SHA256:...`; the source VM's known-host entry must not
be reused. The
source ESP is mounted read-only and its installed kernel/config are copied into the encrypted
root's `/root/secure-boot/` work area; the new ESP is cleared. The key file is a boot-test secret; keep a separate recovery method before
relying on this image.
The script also writes a LUKS header backup beside the tmpfs key file. Copy that backup to
private off-guest custody before shutting down the live ISO; the guest tmpfs copy vanishes then.
Refresh the backup after any keyslot change and protect old backups: restoring an old LUKS header
can also restore a revoked keyslot.
On success the encrypted root and ESP remain mounted at `/mnt/secure-gentoo`, with `cryptroot`
open for the next build step. Power the live VM off cleanly only after installing the UKI.

### Optional Btrfs target

Use `--root-fs btrfs` on **both** migration invocations to select the Btrfs
target; the default remains the ext4 fixture above. The Btrfs path creates
`@` for the compressed root, `@home` for private user data, `@swap` for an
isolated 8 GiB NOCOW swapfile, and `@snapshots` as a root-only snapshot holder.
It mounts `@home` at `/home` with `nosuid,nodev`; the source home ownership,
mode and SELinux labels are preserved by `rsync -aHAXS`. It writes Btrfs mount entries
and a `rootfstype=btrfs rootflags=subvol=@` boot command line, and installs an
OpenRC swap service that waits for `localmount`. The copied target must have
`btrfs-progs`, and its resolved kernel config must have `CONFIG_BTRFS_FS=y`.
Build the initramfs with the same command shown below; the builder detects
the Btrfs mount and includes dracut's Btrfs module. Sign the exported inputs
with `scripts/build-exported-uki.sh --root-fs btrfs` so the host checks the
Btrfs command-line template and built-in filesystem driver. The separate
[own-key Btrfs VM trial](../artifacts/btrfs-luks-uki-20261026.md) booted twice,
verified the encrypted swap service, and exercised a read-only root snapshot
and an in-guest reflink. A [later A/B trial](../artifacts/btrfs-uki-ab-20261026.md)
booted A, tried B through BootNext, promoted B, and returned to A under the
same signed kernel payload. These VM trials did not test physical hardware,
cross-version Btrfs updates, or atomic userspace rollback. A subsequent
[root-slot trial](../artifacts/btrfs-root-slot-20261026.md) signed B for a
separate `@trial` root, booted it once, and confirmed that a file written in
B remained absent in A after automatic return. The host signer uses
`--root-subvol @trial` for this explicit variant and accepts only direct
top-level `@NAME` roots. The snapshot was taken online, so application data
consistency and a full package-update rollback are still unproven. When
checking a Btrfs A/B guest with a different B root, pass the pinned
`GENTOO_UKI_B_ROOT_SUBVOL=@trial` along with the two UKI SHA-256 variables to
`verify-secure-guest.sh --ab`. The verifier checks the current UEFI slot on
the same ESP and compares its selected root with the command line, mounted
subvolume and fstab. A wrong B-root expectation failed in the VM test.
For a cleaner A snapshot, first use the guarded A/B control to one-shot boot
an already validated B while A remains first in BootOrder. From B, run the
[`snapshot-inactive-btrfs-a.sh`](../scripts/snapshot-inactive-btrfs-a.sh)
helper as root:

```sh
scripts/snapshot-inactive-btrfs-a.sh @snapshots/pre-update
```

It refuses an active or separately mounted A, requires the encrypted B root,
enabled Secure Boot, enforcing SELinux, reviewed A/B UEFI entries on the ESP,
and no pending BootNext. It stages and publishes a read-only A snapshot with
its parent UUID checked. Reboot normally to A before creating a new writable
slot from it. The [offline VM trial](../artifacts/btrfs-offline-a-snapshot-20261026.md)
booted a matching signed clone and restored the original B. This covers the
root that was cleanly shut down before B boot; separately mounted application
data still needs its own consistency and backup procedure. Enrollment of the
intended PK, KEK and db keys must be verified separately; this helper checks
the firmware Secure Boot state, not certificate identities.
For a reviewed read-only `@snapshots/NAME` source, the
[`create-btrfs-root-slot.sh`](../scripts/create-btrfs-root-slot.sh) helper can
prepare a new writable `@NAME` root from the default encrypted A boot:

```sh
scripts/create-btrfs-root-slot.sh @snapshots/pre-update @next
```

It stages the snapshot, changes its root fstab entry, preserves fstab
metadata and publishes the new subvolume only after those checks. It refuses
an existing target or a mutable source. It also requires `/etc`,
`/etc/portage`, `/usr`, `/var/db/pkg` and `/var/lib/portage` to belong to the
same encrypted A root; otherwise a package update could span two root
generations. It does not create the source
snapshot itself, coordinate running applications, publish a signed UKI or change
UEFI boot selection. The [VM probe](../artifacts/btrfs-root-slot-helper-20261026.md)
exercised a successful throwaway slot and failure cleanup, then removed both
test slots.
A [signed recovery-root follow-up](../artifacts/btrfs-root-slot-boot-20261026.md)
used the same helper, signed a UKI for the new root with the host-held db key,
temporarily published it in B, booted it once, returned to A, restored the
original B UKI, booted B again and returned to A. The A/B hashes and default
order were restored; the disposable root was deleted after checked identity.
This proves a VM root-slot boot and restoration path, not application-level
snapshot consistency or physical recovery.
The [Portage rollback probe](../artifacts/btrfs-portage-rollback-20261026.md)
then installed one real package into a helper-created, signed trial root.
The binary, installed-package database and world entry appeared there and
were absent after returning to A; the original B was restored and booted
again. A Btrfs root snapshot already shares unchanged blocks through
copy-on-write, so individual reflinks are useful for large files such as the
UKI export or a distfile, but are unnecessary to clone the whole root.
Neither method is an independent backup. Application data consistency and
a full `@world` rollback still need separate tests.
A [follow-up Btrfs cross-release run](../artifacts/btrfs-versioned-root-20261026.md)
used a reflinked source tree in `@trial` to build PAMD5C and its 13 signed
modules. Its newly signed B UKI booted that release, and an ordinary reboot
returned to A's older PAMD5B; neither application consistency nor a full
userspace-upgrade rollback was tested. Building the replacement initramfs
under strict/enforcing SELinux required a dedicated, labeled dracut workspace.
The later [A/B AMD firmware trial](../artifacts/rx9060xt-a-fallback-firmware-20261026.md)
kept plain firmware in A and zstd firmware in B. It used a read-only A root
snapshot before installation and a reflinked Portage distfile from B, then
booted A→B→A with the pinned UKIs unchanged. Neither the snapshot nor the
reflink is an independent backup or proof of application consistency.
The [separate-disk Btrfs restore](../artifacts/btrfs-offdevice-backup-20261026.md)
subsequently sent that read-only A snapshot across the filesystem boundary
to a distinct encrypted physical disk. A fresh encrypted Btrfs target received
the same UUID provenance, Portage files, firmware bytes and SELinux xattrs.
The [procedure](15-btrfs-offdevice-backup.md) explains why a same-filesystem
reflink cannot replace this transfer and why the strict installed kernel
requires a separately trusted rescue environment for the receive.
The [bootable working-copy follow-up](../artifacts/btrfs-offdevice-boot-20261026.md)
then staged a new ESP, signed a destination-specific UKI, and verified both a
one-shot and promoted ordinary boot of the restored root under the project's
own keys, LUKS2 and strict SELinux. The original received image stayed
untouched; physical-host recovery still needs direct validation.
Those earlier A/B and backup images put `/home` inside `@`. New Btrfs installs
use the separate layout above. The [home layout trial](../artifacts/btrfs-home-subvolume-20261026.md)
booted a disposable restored-image clone with this split under strict/Enforcing
SELinux and confirmed that a root snapshot omitted home data. It also exposed
the required label-before-copy order on an enforcing source system. A live
Portage process can still reach mounted `@home` under the installed reference
policy; the split protects the *root snapshot and inactive-slot contents* and
requires a separate home backup.

The [full migration trial](../artifacts/btrfs-home-full-migration-20261026.md)
ran the modified ext4-to-LUKS2/Btrfs installer on a reflinked, stopped source
and a new encrypted disk. It booted the host-signed UKI under an own-key OVMF
varstore and passed the strict/Enforcing guest verifier with zero failures.
The source lacked Btrfs boot support, so the trial staged a previously tested
strict kernel and signed modules and installed btrfs-progs before building the
UKI. The installer now checks for those source prerequisites before wiping a
Btrfs destination. A separate live ISO `--wipe` test refused the old source
before touching its blank destination, whose qcow2 hash stayed unchanged.
The separate `@home` snapshot was also signed, sent to a different physical
disk, and restored in a second VM.
New Btrfs migrations install the root-only
`/usr/local/sbin/gentooshit-emerge` wrapper. Use it for routine package
operations on the booted encrypted system; it hides `@home` from Portage's
normal mount and `/proc/1/root` paths in private namespaces. See the
[SELinux boundary](04-selinux.md#current-home-boundary-audit) for its exact
scope: a privileged package script can still reopen the shared LUKS/Btrfs
device, so this is a path-exposure reduction rather than a trust boundary
against malicious root code.

Run `/mnt/hostshare/scripts/build-secure-initrd.sh` in the live guest. It binds `/proc`, `/sys`,
`/dev`, and `/run`, builds a generic OpenRC dracut initramfs for the installed kernel, checks for
the `crypt` and `selinux` modules, the pre-pivot SELinux policy-load hook, and `cryptsetup`, and
refuses a root that is not strict/enforcing or a kernel with
SELinux disable switches, checks the initramfs inventory for LUKS, SSH, module-signing,
and Secure Boot private-key paths, relabels the copied root for its selected SELinux policy,
and exports only the kernel, its config, initramfs, OS release, command line, and hashes to
`/run/secure-migrate/export` on live tmpfs. Check its module inventory and export hashes. Copy
those files, including `SHA256SUMS`, to a private host staging directory over the verified SSH
connection. The host staging directory must be owned by the signer and mode `0700`;
`SHA256SUMS` and all six inputs must be owned by the signer and mode `0600`.
The signer refuses public or linked inputs. Sign on the host using the export checker:

```sh
scripts/build-exported-uki.sh --export-dir PRIVATE_EXPORT_DIR --output BOOTX64.EFI
```

It verifies the six exported hashes, the final strict kernel configuration (including an empty
built-in kernel command line), and the entire
kernel command line against the reviewed template after substituting the two actual UUIDs
before calling `build-uki.sh`. The host-side
`scripts/verify-bzimage-config.py` also extracts the embedded config from
the gzip-compressed x86 bzImage and checks it byte-for-byte against the
exported config. It compares the bzImage header release with the exported
`uname`. The current signer rejects other kernel compression formats until
an extractor for them is reviewed. This closes a stale or substituted
config/release mismatch, but does not establish that an untrusted guest built
the expected source code. A manifest copied from the
guest checks transport integrity; it does not make a compromised source guest trustworthy.
The normal signing path refuses to overwrite an output or sign a command line containing `selinux=0`,
`enforcing=0`, `rd.break`, or an alternate `init=`. A separate, explicit
`--rescue-pre-mount` mode accepts exactly one trailing `rd.break=pre-mount`
after checking the original six exported inputs and root command line against
the reviewed template. Keep that recovery UKI off the regular ESP: its shell
runs after LUKS unlock but before SELinux policy loading. It is a deliberate
maintenance mode, not an Enforcing desktop boot. The signer prints UKI section hashes and verifies the PE
signature with `db.crt`. It then extracts `.linux`, `.initrd`, `.cmdline`,
`.osrel`, and `.uname` from the signed PE file and checks their exact bytes
against the supplied inputs. Section extraction uses a separate inspection
copy; `build-uki.sh` verifies that the signed input did not change and checks
its signature again before publishing. A disposable
[module-free A/B trial](../artifacts/static-uki-ab-20261026.md) caught a real
bug here: `objcopy --dump-section` without a separate output rewrote the
signed EFI input in place. OVMF refused that candidate and booted the old A
slot; the corrected candidate booted and passed the full checks. The
[read-only postcopy verifier](../scripts/verify-signed-uki.py) can independently
recheck a normal signed UKI, its pinned db certificate, all five payload
sections, and the embedded kernel config/release after copying to an ESP.
Its [PAMD4 trial](../artifacts/signed-uki-postcopy-gate-20261027.md) used a
preserved signed image; it does not test a physical firmware boot. Copy the resulting EFI file to
`/run/secure-migrate/BOOTX64.EFI` over SSH, then run
`/mnt/hostshare/scripts/install-signed-uki.sh` in the live guest. It writes the only EFI file on
the new ESP as `/EFI/BOOT/BOOTX64.EFI`. Compare the printed SHA-256 with the host copy, copy the
LUKS header backup off-guest, then shut down the migration VM cleanly.

The secure launcher holds the plaintext baseline runtime lock and checks whether that qcow2 is
already open. It also refuses its encrypted qcow2 if another process already has it open, so the
normal launchers cannot boot both copies together. It rejects a configuration that points the
plaintext and encrypted image paths at the same file, and requires privately owned regular
disk and OVMF files. A negative test while
the baseline installer was running refused the secure launch before QEMU started.
It forwards SSH to host loopback port `2227` by default; set
`GENTOO_SSH_PORT` for a different port. Do not attach the logging `vmctl.py` bridge during
unlock: a guest that echoes input would save the key in its serial log. Start the direct
serial helper in one terminal before starting `scripts/launch-secure-disk.sh` in another.
It waits for QEMU's socket and submits the private test key at the passphrase prompt:

```sh
scripts/unlock-secure-vm.py --key-file ~/.local/state/gentooshit-secureboot/luks-test-key
```

This helper waits for a passphrase prompt, reads an owner-only regular key file, sends its
characters at 300 ms intervals after the prompt settles for the emulated UART, and keeps its socket open while the guest consumes
the line and runs the KDF. It neither prints nor records serial bytes, and reports an explicit
dracut rejection. A successful submission is not proof of unlocking.
Disposable Unix-socket fixtures confirmed that it sent the test key after a
passphrase prompt without printing it, and withheld the key when no prompt
appeared. The real dracut prompt was subsequently exercised during two successful Gentoo boots.
In a later [two-NVMe own-key trial](../artifacts/physical-forceoff-ownkey-uki-boot-20261028.md),
120 ms submissions were rejected while the same key succeeded at 300 ms;
the updated helper then reached OpenRC on its first key submission after
a normal reboot.
After it exits, attach `GENTOO_RUNTIME_DIR=qemu-run/secureboot python3 scripts/vmctl.py` if a
serial log is useful; verify the result over SSH and in the guest. After unlocking,
check
`/sys/firmware/efi/efivars/SecureBoot-*` is `1`, `/proc/cmdline` has the embedded LUKS/root UUIDs,
`cryptsetup status cryptroot` is active, `findmnt /` resolves to `/dev/mapper/cryptroot`, and
`swapon --show` lists only `/var/swap`. Strict refpolicy labels that path
`swapfile_t`; a file at `/swapfile` instead received `default_t` and OpenRC's
`swapon -a` could not read it in the tested guest. Check `getenforce`, `sestatus`, the login domain, and AVCs
separately. After strict/enforcing is active, run
`scripts/verify-current-secure-guest.sh` on the host over the pinned SSH
connection for the combined boot, LUKS, OpenRC, kernel-signature, and SELinux
checks. It sends the current verifier and home helper to guest `/run` and
removes them afterward; the installed `/root/verify-secure-guest.sh` is useful
locally but may be older. A tampered UKI must be rejected by
firmware in a disposable copy of the disk/varstore.

## Validation evidence

The dated host probe, encrypted Gentoo boots, signed UKI update, A/B trial and keyed-home experiment are in the [VM validation record](22-secureboot-luks-validation.md). This page above is the build and migration procedure; reproduce the gates against the selected media and current Gentoo tree.

## Primary references

- [UAPI Unified Kernel Image specification](https://uapi-group.org/specifications/specs/unified_kernel_image/)
- [systemd ukify manual](https://www.freedesktop.org/software/systemd/man/latest/ukify.html)
- [systemd-stub command line behavior](https://www.freedesktop.org/software/systemd/man/260/linuxx64.efi.stub.html)
- [dracut kernel command line manual](https://man7.org/linux/man-pages/man7/dracut.cmdline.7.html)
- [dracut crypt module implementation](https://github.com/dracutdevs/dracut/blob/master/modules.d/90crypt/module-setup.sh)
- [OVMF Secure Boot overview](https://github.com/tianocore/edk2/blob/master/OvmfPkg/README)
- [virt-fw-vars manual](https://man.archlinux.org/man/extra/virt-firmware/virt-fw-vars.1.en)
