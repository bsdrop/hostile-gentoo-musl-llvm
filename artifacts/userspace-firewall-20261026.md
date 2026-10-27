# Userspace and VM firewall trial, 2026-10-26 UTC

Disposable plain source clone: `qemu-run/no-modules-source-20261026`, SSH port
2234, two QEMU vCPUs pinned to host CPUs 4–5 at nice level 10. The unrelated
libvirt VM remained running. The README AI disclaimer was not edited.

## Findings before the change

The O/P static kernel had `CONFIG_NF_TABLES=n`. Although `iptables v1.8.13`
was installed, `iptables -S` and `ip6tables -S` failed because the kernel had
no filter table and no module loader. SSH listened on IPv4 and IPv6 wildcard
addresses; QEMU forwarded only host-loopback TCP to guest port 22. The guest
also had a DHCPv4 client on UDP 68. Its `@world` set had 29 packages. A
`FEATURES=-test emerge --depclean --pretend` proposed 23 removals, mostly
older Clang/LLVM 21, Python 3.13, Rust 1.93, old Autotools, and orphaned
development utilities. No removal was made while building kernels; active
Clang was 23.1.4, Rust 1.99.0, and Python 3.14.9.

## Q firewall boot

`7.3.0-gentoo-u20261026Q-strict` built successfully from Gentoo 7.3 with
`CONFIG_NF_TABLES=y`, `CONFIG_NF_TABLES_INET=y`, `CONFIG_NFT_CT=y`,
`CONFIG_MODULES=n`, strict SELinux, KCFI, and ThinLTO. The installed bzImage
is 13,730,816 bytes versus P's 13,575,168. The guest installed
`net-firewall/nftables-1.1.7` and `net-libs/libnftnl-1.3.2`. This build has
no JSON CLI support, so the runtime verifier reads native `nft` output.

The updated `nft` package initially installed its executable and libraries
with `portage_tmp_t` labels under the already enforcing guest. `nft` could not
open its netlink socket. `restorecon -RF` on those package files assigned the
expected `iptables_exec_t`/`lib_t` labels and `nft --version` then worked.
The repo's update helper now relabels persistent paths against the active
SELinux policy after `--apply`.

The reviewed VM policy uses an `inet` table: input and forwarding default to
drop, output accepts, loopback and established traffic pass, DHCPv4, DHCPv6
and ICMPv6 pass, and only source `10.0.2.2` can start SSH. A repository
OpenRC `boot` service loads it in one nftables transaction and leaves loaded
rules intact on stop. The packaged nftables service clears rules before
loading/reloading, so it is not enabled. The policy is **VM-only**.

Early post-reboot SSH attempts timed out. A one-shot GRUB rescue boot with
`init=/bin/sh` confirmed the Q kernel could load the same policy, DHCPv4 got
`10.0.2.15`, and an SSH SYN from QEMU's forwarded connection incremented the
intended source-rule counter. A manually started sshd was reachable under
those rules. A normal Q boot was then allowed to finish: DHCP and sshd came
up, SELinux was Enforcing, taint was 0, and `gentooshit-firewall` was started
in the `boot` runlevel. The SSH rule counted three packets in the first
successful inspection. `/root/verify-vm-firewall.sh` passed its service,
policy, and counted-SSH checks. The current `scripts/verify-guest.sh
--final-kernel` reported **0 failures**, and
`scripts/verify-vm-module-policy.sh --disabled` passed. An older guest copy
of `verify-guest.sh` had a stale `MODULE_SIG_FORCE` check; copying the current
script resolved that verifier mismatch. OpenRC's `rc-service ... status`
prompted for a root password under strict SELinux, so the new firewall
verifier checks OpenRC's started state without invoking that transition.

## R VM-only network/filesystem reduction

The R config requests `=n` for unused Wi-Fi, NFS, 9p, old iptables/xtables,
nft reject actions, and FTP/IRC/SIP conntrack helpers. Its resolved config
has 1,580 `=y` options versus Q's 1,667: 87 built-ins removed and none added.
IA32 compatibility, ftrace/kprobes, strict SELinux, KCFI/ThinLTO,
virtio disk/network/graphics, dm-crypt, and nftables remain enabled.
`7.3.0-gentoo-u20261026R-strict` built successfully. Its bzImage is
11,805,696 bytes, 1,925,120 bytes smaller than Q. A one-shot GRUB boot
reached SELinux Enforcing with taint 0, QEMU DHCP and pinned SSH, and the
active default-deny nftables policy. The firewall runtime verifier passed;
the current full guest verifier reported **0 failures** and the static module
verifier passed. The installed config and running `/proc/config.gz` resolved
the requested legacy netfilter, Wi-Fi, NFS and 9p options to `n` or made
their dependent symbols absent.

## S physical-controller reduction in the VM

`7.3.0-gentoo-u20261026S-strict` additionally resolves physical Ethernet,
ATA/SCSI, and USB host support to `n` or removes their dependent symbols;
the fixture uses virtio for its NIC, root disk, and input. R had 1,580
`=y` options; S has 1,440, with 140 removed and none added. The bzImage is
10,646,528 bytes, another 1,159,168 bytes smaller than R. The plain VM
one-shot boot reached SELinux Enforcing with taint 0, QEMU DHCP and pinned
SSH, and the active default-deny nftables policy. The firewall verifier
passed, the current full guest verifier reported **0 failures**, and the
static-module verifier passed. These cuts do not describe a physical host
profile.

## Own-key UKI/LUKS A/B trial for S

The migration live ISO mounted the S plain source disk read-only and the
existing encrypted clone as its writable destination. The S build tree,
installed kernel and built-in metadata were copied under their distinct
`7.3.0-gentoo-u20261026S-strict` release; A and the previous B were left
intact during staging. Dracut built a release-specific initramfs with crypt
and SELinux policy loading, and exported six hashed public inputs. The host
verified the embedded bzImage config and release, the input manifest and
reviewed LUKS command line, then signed the UKI with the existing private
db key outside the guest. The signed PE sections matched their inputs;
`sbverify` accepted the own-key signature. The new UKI SHA-256 is
`b0fe067a3826d2a06fba040a4bfb6b31a3e242cf99cf9dc528993433c8d0c429`.

The encrypted guest first booted known-good A (`BootCurrent=0007`) with
strict SELinux Enforcing. Its A hash was
`0092f01e47eded3e802bf7ce6d0159f7397b6c4adf40652411f19390c8750693`;
the previous B hash was
`ca685edd0965cc2b42bbb6ab1bfe30620f4c928082a584dd0bacf6a2c0e5ddaf`.
The A/B secure guest verifier passed with zero failures before publication.
`publish-uki-slot.sh` verified the current A, previous B, fallback and
signed staged file before replacing B. The new A/B verifier again reported
zero failures. `uki-abctl.sh trial A 0007 0008 ...` set only BootNext;
BootOrder stayed `0007,0008,...`.

After a LUKS unlock, one-shot B booted release S with Secure Boot enabled,
strict SELinux Enforcing and taint 0. The A/B secure guest verifier reported
zero failures, including checks for a module-free kernel with no external
module trust anchor, installed or loaded `.ko` files. The fallback UKI still
matched A. On the next reboot, another LUKS unlock led automatically to A
(`BootCurrent=0007`, release `7.3.0-gentoo-strict`, Enforcing, taint 0), and
the same secure verifier again reported zero failures. BootOrder remained
A-first and no promotion was made. The encrypted image was shut down cleanly
and `qemu-img check` found no errors. This clone predates the new nftables
userspace and service, so its S boot tests signed boot, encryption, static
driver availability and SELinux; the plain VM run above is the firewall
runtime test.

## Package graph cleanup after the S boot

After the S kernel passed the full guest and firewall checks, the disposable
source clone ran `FEATURES=-test emerge --depclean --ask=n`. It removed the 23
reviewed orphaned packages, including old LLVM 21, Python 3.13 and Rust 1.93,
plus Mypy, Maturin and Patchelf, which were not roots of this image. Installed
packages fell from 504 to 481; `@world` stayed at 30. Active Clang 23.1.4,
Rust 1.99.0 and Python 3.14.9 still ran. A second depclean preview selected
zero packages. The S full guest verifier again reported **0 failures**;
firewall and static-module verifiers also passed. These tools can be installed
explicitly as `@world` roots for a host that actually uses them.
The update helper's `restorecon -RF` scope was exercised read-only with
`restorecon -nRFv` against the active strict policy after cleanup. It exited
successfully with zero paths needing relabel. The full advisory/world-update
transaction in `security-sweep.sh --apply` was not run in this trial.

## Fresh-install allowlist

The live ISO launcher exports only selected repo files through a read-only
9p share. A review found that it omitted firewall, modprobe, user tmpfiles,
Sway, and a few installed helper inputs used late by `install.sh`; a fresh
install would have failed despite the manually updated clone passing.
`launch-vm.sh` now exports those files. `check-repo.py` enumerates every
`$REPO/config` and `$REPO/scripts` input in the installer and rejects a
missing share entry, preventing this class of late install failure.
