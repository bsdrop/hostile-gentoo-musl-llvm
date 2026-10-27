# Versioned kernel and VM module surface, 2026-10-26 UTC

This experiment uses a reflink clone of the verified strict/enforcing plaintext
source VM. The original source image, encrypted original, and encrypted A/B
clone were not modified. One project VM ran at a time with two vCPUs, host
affinity CPUs 4–5, and nice level 10. The unrelated host libvirt guest was
left running.

## Collision-resistant release build

The previous encrypted UKI update had rebuilt the kernel under its existing
`7.3.0-gentoo-strict` release and replaced that release's module tree. The
A/B UKI trial therefore did not prove a true versioned rollback. The source
build helper now accepts `--update-id ID`, gives the kernel a distinct
`-uID-strict` suffix, checks for installed target kernel/module paths before
compiling, and preserves a public signing certificate for each release under
`/lib/modules/RELEASE/gentooshit-build.x509`. The private build signing key
is removed after installation. `--external-module-trust` carries the
host-held external public certificate and `CONFIG_MODVERSIONS` into the
new kernel. Build parallelism is capped at two jobs.

The first attempt stopped **before compilation** because
`make -s kernelrelease` read a stale `include/config/kernel.release` after
`.config` changed. Running `make LLVM=1 prepare` refreshed it to
`7.3.0-gentoo-u20261026-strict`; the helper now does that before the
release collision check.

The successful clone build installed `7.3.0-gentoo-u20261026-strict` beside
`7.3.0-gentoo-strict`. Both ESP kernel/config pairs and both module trees
remained present. The exact 11 installed `.ko` files of **each** release
passed PKCS#7 verification against their own archived public build
certificate. The old certificate SHA-256 fingerprint was
`33:34:40:A2:D7:4A:8B:E9:BA:FE:37:E6:28:04:1E:9E:18:4C:C9:E2:A9:5D:0D:E7:03:77:50:D6:25:71:B0:AB`;
the new certificate fingerprint was
`35:EE:1E:A8:F1:DA:82:1B:92:4E:44:F2:49:3B:04:57:84:0A:23:00:2D:3A:52:C7:F8:7A:1A:C6:27:62:02:51`.
No private `certs/signing_key.pem` remained in the guest source tree.

The first reboot selected the new release: strict SELinux was Enforcing,
kernel taint was 0, the running config matched `/usr/src/linux/.config`,
and the module inventory was unchanged. A repeat invocation with the same
update ID stopped with `Refusing to overwrite an installed release` before
compiler or installer work. A one-off GRUB menu selection then booted the
old release with Enforcing and taint 0; its 11 installed modules still
verified. Restoring the default menu and rebooting selected the new release
again. This tests coexistence and source-VM boot rollback. The later
[encrypted own-key UKI cross-version trial](uki-cross-version-20261026.md)
booted the module-free release from a separate encrypted clone and returned
to the old release after a one-shot boot.

## Autoload blacklist and compiled-module probe

At the observed idle boot, `lsmod` contained **zero** loaded modules but
there were 11 signed `.ko` files under each release. The VM-specific
`config/modprobe.d/hostile-vm.conf` blacklists those names for modalias
autoload; `modprobe -b -n -v ipt_LOG` and `ip6t_LOG` resolved to no load
operation. The verifier checks the exact installed names, effective
blacklist, both aliases, and loaded-module count. A stronger attempted
`install xt_LOG /bin/false` rule did **not** prevent `modprobe xt_LOG`:
kmod processed a soft dependency, reported its failed install command,
then inserted `xt_LOG` and returned success. That module was immediately
removed; `lsmod` returned to zero. The broken install rule was removed.
Blacklist is not a hard module authorization control.

The separate `virtio-minimal-modules.fragment` sets the unused VM modules
to `n`. Kconfig initially kept `NF_LOG_SYSLOG=m` because ARP/IPv4/IPv6
logging options selected it; the fragment now disables those selectors too.
A config-only merge on the cloned source resolved to **zero `=m` options**.
The source config and generated release files were restored afterward and
verified against the running new kernel before the actual minimal build.

`prepare-luks-source.sh --update-id 20261026M --external-module-trust
--vm-minimal-modules` then built a third release,
`7.3.0-gentoo-u20261026M-strict`, with two build jobs. Its Portage
`--noreplace` prerequisite step merged **zero** packages. Kconfig still
contained `CONFIG_MODULE_SIG_FORCE=y`, the external public trust path, and
`CONFIG_MODVERSIONS=y`, while the complete `.config` contained **zero `=m`
entries**. `make modules_install` installed metadata but no `.ko` files.
The installed vmlinuz's embedded config matched its `/boot/config-*` file;
all three release-specific kernel/config files and module directories
remained present.

GRUB's automatic ordering left the preceding `-u20261026-strict` release
first, so the minimal release was selected explicitly from the advanced
menu in this disposable clone. After reboot, `uname -r` reported
`7.3.0-gentoo-u20261026M-strict`, strict SELinux was Enforcing, and kernel
taint was 0. The full `verify-guest.sh --final-kernel` returned **zero
failed checks**. `verify-vm-module-policy.sh --builtout` found zero `.ko`
files and zero loaded modules; the running `/proc/config.gz` had zero `=m`
entries and matched `/usr/src/linux/.config`. The VM shut down cleanly;
`qemu-img check` found no errors in the clone.

## Remaining boundary

The VM blacklist is not a physical hardware profile. A physical kernel
needs its GPU, storage, NIC, input, firmware, and firewall modules chosen
from a hardware inventory. The module-free VM profile was built and booted
in this source clone. It still has `CONFIG_MODULES=y` and a trusted external
public certificate. An externally signed module has not been loaded in
this minimal build, so no claim is made that all module loading is disabled
or that its external-module path has passed a load test. Its kernel retains
built-in drivers beyond the observed virtio hardware. A physical hardware
profile must reduce that surface separately.
