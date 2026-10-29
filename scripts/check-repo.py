#!/usr/bin/env python3
"""Fast repository checks that do not require a Gentoo guest."""

import hashlib
import re
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
SHELL_FILES = [
    "config/firewall/gentooshit-firewall.init",
    "config/openrc/gentooshit-btrfs-swap",
    "scripts/install.sh",
    "scripts/check-install-resume-selinux.sh",
    "scripts/reconcile-pam.sh",
    "scripts/host-preflight.sh",
    "scripts/launch-vm.sh",
    "scripts/launch-disk.sh",
    "scripts/gssh",
    "scripts/pin-guest-hostkey.sh",
    "scripts/create-secureboot-keys.sh",
    "scripts/create-module-signing-key.sh",
    "scripts/sign-external-module.sh",
    "scripts/secure-tool-env.sh",
    "scripts/enroll-secureboot-vars.sh",
    "scripts/build-uki.sh",
    "scripts/build-exported-uki.sh",
    "scripts/export-running-btrfs-uki.sh",
    "scripts/launch-secure-disk.sh",
    "scripts/launch-verified-root-vm.sh",
    "scripts/verify-secureboot-vars.sh",
    "scripts/migrate-to-luks.sh",
    "scripts/launch-migration.sh",
    "scripts/verify-secure-guest.sh",
    "scripts/verify-home-boundary.sh",
    "scripts/emerge-without-home.sh",
    "scripts/emerge-with-locked-home.sh",
    "scripts/close-keyed-home-migration.sh",
    "scripts/restore-keyed-system-vm.sh",
    "scripts/seal-recovery-bundle-btrfs.sh",
    "scripts/copy-recovery-bundle-crossfs.sh",
    "scripts/open-keyed-recovery-verity.sh",
    "scripts/open-verified-root-probe.sh",
    "scripts/verified-root-probe-pre-mount.sh",
    "scripts/open-verified-gentoo-root-trial.sh",
    "scripts/prepare-verified-gentoo-resolver-trial.sh",
    "scripts/verified-gentoo-resolver-trial-pre-pivot.sh",
    "scripts/mount-verified-gentoo-state-trial.sh",
    "scripts/verified-gentoo-root-trial-pre-mount.sh",
    "scripts/verified-gentoo-root-trial-pre-pivot.sh",
    "scripts/verified-root-v2/open-verified-gentoo-root-trial.sh",
    "scripts/verified-root-v2/prepare-verified-gentoo-resolver-trial.sh",
    "scripts/verified-root-v2/mount-verified-gentoo-state-trial.sh",
    "scripts/verified-root-v2/verified-gentoo-resolver-trial-pre-pivot.sh",
    "scripts/verified-root-v2/verified-gentoo-root-trial-pre-pivot.sh",
    "scripts/physical-verity/open-root.sh",
    "scripts/physical-verity/pre-mount.sh",
    "scripts/physical-verity/pre-pivot-probe.sh",
    "scripts/physical-verity/prepare-resolver-service.sh",
    "scripts/physical-verity/prepare-resolver-service-a.sh",
    "scripts/physical-verity/resolver-pre-pivot-service.sh",
    "scripts/physical-verity/mount-state-service.sh",
    "scripts/physical-verity/mount-state-service-a.sh",
    "scripts/physical-verity/pre-pivot-service.sh",
    "scripts/finalize-keyed-home-migration.sh",
    "scripts/keyed-homectl.sh",
    "scripts/verify-keyed-home.sh",
    "scripts/uki-abctl.sh",
    "scripts/create-btrfs-root-slot.sh",
    "scripts/snapshot-inactive-btrfs-a.sh",
    "scripts/publish-uki-slot.sh",
    "scripts/stage-versioned-kernel.sh",
    "scripts/verify-vm-module-policy.sh",
    "scripts/prune-openrc-surface.sh",
    "scripts/prepare-luks-source.sh",
    "scripts/reconcile-installed-selinux-labels.sh",
    "scripts/enable-live-ssh.sh",
    "scripts/build-secure-initrd.sh",
    "scripts/verify-recovery-stream-initrd.sh",
    "scripts/open-recovery-verity-stream.sh",
    "scripts/install-signed-uki.sh",
    "scripts/start-desktop.sh",
    "scripts/verify-guest.sh",
    "scripts/verify-current-plain-guest.sh",
    "scripts/verify-current-secure-guest.sh",
    "scripts/verify-vm-firewall.sh",
    "config/security-sweep.sh",
    "config/etc-portage/bashrc",
    "config/selinux/setup-enforcing.sh",
    "config/selinux/install-dracut-build.sh",
    "config/selinux/install-desktop-runtime.sh",
    "config/selinux/stage-strict.sh",
    "tests/host-firewall-netns.sh",
]
FORBIDDEN_BASE_USE = {"X", "pulseaudio", "systemd"}
AI_DISCLAIMER_SHA256 = "70a7138139d95c96d4748134fc4ca100497e7ac97facaf142bf9194d2a573c12"
PRIVATE_KEY_MARKER = re.compile(rb"-----BEGIN (?:OPENSSH |RSA |EC |ENCRYPTED )?PRIVATE KEY-----")
PYTHON_FILES = ("scripts/vmctl.py", "scripts/unlock-secure-vm.py",
                "scripts/run-limited-vm.py",
                "scripts/verify-signed-uki.py",
                "scripts/verify-verified-root-initrd.py",
                "scripts/verify-physical-initrd.py",
                "scripts/derive-physical-verity-initrd.py",
                "scripts/derive-verified-root-b-initrd.py",
                "scripts/audit-verified-root-b-trial.py",
                "scripts/audit-verified-root-host-b-trial.py",
                "scripts/audit-physical-verity-service.py",
                "scripts/audit-physical-verity-host-presign.py",
                "scripts/audit-physical-a-bootstrap-presign.py",
                "scripts/audit-physical-forceoff-a-bootstrap-presign.py",
                "scripts/audit-physical-forceoff-b-host-presign.py",
                "scripts/audit-physical-watchdog-b-host-presign.py",
                "scripts/observe-watchdog-reset-vm.py",
                "scripts/watch-verified-root-vm-trial.py",
                "scripts/verify-module-signatures.py", "scripts/normalize-module-tree-modes.py",
                "scripts/verify-bzimage-config.py",
                "scripts/verify-physical-kernel-config.py", "scripts/render-host-firewall.py",
                "scripts/verify-physical-secureboot.py",
                "scripts/verify-physical-running-boot.py",
                "scripts/verify-physical-verity-running-boot.py",
                "scripts/verify-physical-verity-candidate.py",
                "scripts/verify-physical-esp-slot.py",
                "scripts/verify-release-pair.py",
                "scripts/verify-pci-module-aliases.py",
                "scripts/audit-source-selinux-labels.py",
                "scripts/verify-firmware-set.py", "scripts/verify-firmware-license.py",
                "scripts/verify-recovery-bundle.py", "scripts/verify-recovery-pair.py",
                "scripts/verify-recovery-verity.py",
                "scripts/verify-offdevice-keyed-set.py",
                "scripts/publish-recovery-bundle.py",
                "scripts/check-repo.py")
PYTHON_MODULES = ("scripts/mount_isolation.py", "scripts/initrd_archive.py")


def contains_private_key(path: Path) -> bool:
    """Scan staged files in bounded memory, including large build logs."""
    previous = b""
    with path.open("rb") as stream:
        while block := stream.read(65536):
            current = previous + block
            if PRIVATE_KEY_MARKER.search(current):
                return True
            previous = current[-128:]
    return False


def main() -> int:
    problems: list[str] = []

    for name in SHELL_FILES:
        interpreter = "sh" if name == "scripts/start-desktop.sh" else "bash"
        result = subprocess.run([interpreter, "-n", str(ROOT / name)], capture_output=True, text=True)
        if result.returncode:
            problems.append(f"{name}: {interpreter} -n: {result.stderr.strip()}")
        if name != "config/etc-portage/bashrc" and not (ROOT / name).stat().st_mode & 0o111:
            problems.append(f"{name}: executable bit is missing")

    for name in (*PYTHON_FILES, *PYTHON_MODULES):
        script = ROOT / name
        try:
            compile(script.read_text(), str(script), "exec")
        except SyntaxError as error:
            problems.append(f"{name}: {error}")
        if name in PYTHON_FILES and not script.stat().st_mode & 0o111:
            problems.append(f"{name}: executable bit is missing")

    pages = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md")),
             *sorted((ROOT / "artifacts").glob("*.md"))]
    disclaimer_parts = (ROOT / "README.md").read_bytes().split(b"---", 2)
    if len(disclaimer_parts) < 3 or hashlib.sha256(disclaimer_parts[1]).hexdigest() != AI_DISCLAIMER_SHA256:
        problems.append("README.md: AI disclaimer changed; review the explicit user constraint")
    if (ROOT / "config/selinux/qa_local.te").exists() or \
            "--load-reviewed-local-policy" in (ROOT / "config/selinux/setup-enforcing.sh").read_text():
        problems.append("historical qa_local policy must remain outside the strict install path")
    for name in ("stage-strict.sh", "setup-enforcing.sh"):
        if 'grep -qx qa_local <<<"$modules"' not in (ROOT / "config/selinux" / name).read_text():
            problems.append(f"config/selinux/{name}: loaded qa_local policy must block transition")
    verity_meta = ROOT / "config/backup/recovery-stream-verity-20261026.meta"
    verity_sig = ROOT / "config/backup/recovery-stream-verity-20261026.meta.ed25519"
    verity_key = ROOT / "config/backup/recovery-ed25519.pub.pem"
    if hashlib.sha256(verity_key.read_bytes()).hexdigest() != \
            "4ebb3e37dc5ec1a0e506116825faf1cd0e938532cde940df21b528227c3d876c":
        problems.append("recovery-ed25519.pub.pem: pinned bytes changed")
    expected_meta = "5b9187e17c205fee06b6e249a6400d9f4ac08bb24f98a142e89b641b0b953816"
    if hashlib.sha256(verity_meta.read_bytes()).hexdigest() != expected_meta:
        problems.append("recovery-stream-verity-20261026.meta: pinned bytes changed")
    if len(verity_sig.read_bytes()) != 64 or subprocess.run(
            ["openssl", "pkeyutl", "-verify", "-rawin", "-pubin",
             "-inkey", str(verity_key), "-in", str(verity_meta),
             "-sigfile", str(verity_sig)], capture_output=True).returncode:
        problems.append("recovery-stream-verity-20261026.meta: Ed25519 signature invalid")
    keyed_meta = ROOT / "config/backup/keyed-verity-20261027.meta.json"
    keyed_manifest = ROOT / "config/backup/keyed-verity-20261027.SHA256SUMS"
    keyed_sig = ROOT / "config/backup/keyed-verity-20261027.SHA256SUMS.ed25519"
    if hashlib.sha256(keyed_meta.read_bytes()).hexdigest() != \
            "04ae8bd228be8114d6701d539400d43142b5c206fd65d2f6ab3e9b9971fe996e":
        problems.append("keyed-verity-20261027.meta.json: pinned bytes changed")
    if hashlib.sha256(keyed_manifest.read_bytes()).hexdigest() != \
            "231a4e728a1d8b1888ab3976cd3dec492574a49ad3abf39a6eba735cad241eef":
        problems.append("keyed-verity-20261027.SHA256SUMS: pinned bytes changed")
    if b"04ae8bd228be8114d6701d539400d43142b5c206fd65d2f6ab3e9b9971fe996e  VERITY-METADATA.json" \
            not in keyed_manifest.read_bytes().splitlines():
        problems.append("keyed-verity-20261027.SHA256SUMS: metadata digest not bound")
    if len(keyed_sig.read_bytes()) != 64 or subprocess.run(
            ["openssl", "pkeyutl", "-verify", "-rawin", "-pubin",
             "-inkey", str(verity_key), "-in", str(keyed_manifest),
             "-sigfile", str(keyed_sig)], capture_output=True).returncode:
        problems.append("keyed-verity-20261027.SHA256SUMS: Ed25519 signature invalid")
    catalog_manifest = ROOT / "config/backup/offdevice-keyed-20261027.SHA256SUMS"
    catalog_sig = ROOT / "config/backup/offdevice-keyed-20261027.SHA256SUMS.ed25519"
    catalog_pin = ROOT / "config/backup/offdevice-keyed-20261027.catalog.pin"
    expected_catalog = "4d04074a73ba8f379deed46b50b2a84f0456d2a13a394d48bf7dde7649a1aacc"
    if catalog_pin.read_text() != expected_catalog + "\n" or \
            hashlib.sha256(catalog_manifest.read_bytes()).hexdigest() != expected_catalog:
        problems.append("offdevice-keyed-20261027: independent catalog pin changed")
    if len(catalog_sig.read_bytes()) != 64 or subprocess.run(
            ["openssl", "pkeyutl", "-verify", "-rawin", "-pubin",
             "-inkey", str(verity_key), "-in", str(catalog_manifest),
             "-sigfile", str(catalog_sig)], capture_output=True).returncode:
        problems.append("offdevice-keyed-20261027: catalog Ed25519 signature invalid")
    for source, catalog_name in (
            ("catalog.json", "CATALOG.json"),
            ("RECOVERY.md", "RECOVERY.md")):
        local = ROOT / f"config/backup/offdevice-keyed-20261027.{source}"
        entry = hashlib.sha256(local.read_bytes()).hexdigest().encode() + \
            b"  " + catalog_name.encode()
        if entry not in catalog_manifest.read_bytes().splitlines():
            problems.append(f"offdevice-keyed-20261027.{source}: signed catalog digest differs")
    for source, expected in (
            ("files", "0dfffeaf81babe20981451eb290ea074e34225ff73ca39dcfedf06f91a166555"),
            ("sources", "5fcd951c9972f5c818650626b314bd4a4603f4621e1367d470eadd1c57918058")):
        local = ROOT / f"config/backup/offdevice-keyed-20261027.{source}"
        if hashlib.sha256(local.read_bytes()).hexdigest() != expected:
            problems.append(f"offdevice-keyed-20261027.{source}: pinned bytes changed")
    for page in pages:
        for target in re.findall(r"(?<!!)\[[^]]+\]\(([^)]+)\)", page.read_text()):
            if target.startswith(("https:", "http:", "mailto:", "#")):
                continue
            path = target.split("#", 1)[0]
            if path and not (page.parent / path).exists():
                problems.append(f"{page.relative_to(ROOT)}: broken link {target}")

    base = ROOT / "config/etc-portage"
    if (base / "make.conf").exists():
        problems.append("config/etc-portage/make.conf duplicates the canonical config/make.conf")
    make_conf = (ROOT / "config/make.conf").read_text()
    # Portage parses make.conf with its own assignment/source grammar. Bash -n
    # accepts conditionals and default expansions that Portage rejects.
    for number, line in enumerate(make_conf.splitlines(), start=1):
        active = line.strip()
        if not active or active.startswith("#"):
            continue
        if not (re.match(r"[A-Za-z_][A-Za-z0-9_]*=", active)
                or active == "source /etc/portage/hardware.conf"):
            problems.append(f"config/make.conf:{number}: unsupported Portage statement")
        if re.search(r"\$\{[^}\n]*:-", active):
            problems.append(f"config/make.conf:{number}: unsupported default expansion")
    for flag in ("-X", "-pulseaudio", "-systemd"):
        if not re.search(rf"(?<!\S){re.escape(flag)}(?=\s|\")", make_conf):
            problems.append(f"config/make.conf: missing global {flag}")
    if not re.search(r'FEATURES="[^"\n]*\btest\b', make_conf):
        problems.append("config/make.conf: missing global FEATURES=test")
    # A kernel with VIRTIO_PCI_LEGACY=n cannot boot from QEMU's implicit
    # transitional `if=virtio` disk or reach an implicit legacy NIC.
    kernel_base = (ROOT / "config/kernel-base.fragment").read_text().splitlines()
    required_kernel = {
        "CONFIG_EXPERT=y",
        "CONFIG_MODIFY_LDT_SYSCALL=n",
        "CONFIG_X86_16BIT=n",
        "CONFIG_X86_VSYSCALL_EMULATION=n",
        "CONFIG_DEVPORT=n",
        "CONFIG_VIRTIO_PCI_LEGACY=n",
        "CONFIG_NF_TABLES=y",
        "CONFIG_NF_TABLES_INET=y",
        "CONFIG_NFT_CT=y",
        'CONFIG_LSM="landlock,lockdown,yama,selinux"',
    }
    for option in sorted(required_kernel - set(kernel_base)):
        problems.append(f"config/kernel-base.fragment: missing {option}")
    hardened = set((ROOT / "config/kernel-hardened.fragment").read_text().splitlines())
    for option in ("CONFIG_SECURITY_LANDLOCK=y", "CONFIG_SECURITY_YAMA=y",
                   "CONFIG_KEXEC=n", "CONFIG_BPF_SYSCALL=n", "CONFIG_BPF_JIT=n",
                   "CONFIG_USERFAULTFD=n",
                   "CONFIG_KPROBES=n", "CONFIG_FTRACE=n",
                   "CONFIG_MODULE_FORCE_LOAD=n", "CONFIG_MODULE_FORCE_UNLOAD=n",
                   "CONFIG_DEBUG_FS=n", "CONFIG_KALLSYMS_ALL=n",
                   "CONFIG_USB_MON=n", "CONFIG_DEBUG_DEVRES=n",
                   "CONFIG_DEBUG_MISC=n", "CONFIG_DEBUG_STACK_USAGE=n"):
        if option not in hardened:
            problems.append(f"config/kernel-hardened.fragment: missing {option}")
    sysctls = (ROOT / "config/sysctl-hardening.conf").read_text().splitlines()
    for key in ("kernel.kexec_load_disabled", "kernel.unprivileged_bpf_disabled",
                "net.core.bpf_jit_harden", "vm.unprivileged_userfaultfd"):
        if any(re.match(rf"^\s*{re.escape(key)}\s*=", line) for line in sysctls):
            problems.append(f"config/sysctl-hardening.conf: compiled-out knob {key}")
    vendor_fragment = ROOT / "config/hardware/physical-amd-r8169-vendors.fragment"
    vendor_lines = set(vendor_fragment.read_text().splitlines())
    snapshot_lines = (ROOT / "artifacts/kernel-configs/physical-amd-pamd2.config").read_text().splitlines()
    vendor_cuts = {line[:-1] + "n" for line in snapshot_lines
                   if line.startswith("CONFIG_NET_VENDOR_") and line.endswith("=y")
                   and line != "CONFIG_NET_VENDOR_REALTEK=y"}
    if "CONFIG_NET_VENDOR_REALTEK=y" not in vendor_lines or not vendor_cuts <= vendor_lines:
        problems.append("config/hardware/physical-amd-r8169-vendors.fragment: incomplete PAMD2 vendor reduction")
    if "CONFIG_8139TOO=n" not in vendor_lines:
        problems.append("config/hardware/physical-amd-r8169-vendors.fragment: unused 8139 driver remains")
    amd_only = set((ROOT / "config/hardware/physical-amd-only.fragment").read_text().splitlines())
    if not {"CONFIG_AMD_IOMMU=y", "CONFIG_INTEL_IOMMU=n"} <= amd_only:
        problems.append("config/hardware/physical-amd-only.fragment: incorrect IOMMU selection")
    for config_name, extra in (
        ("physical-amd-pamd4.config", []),
        ("physical-amd-pamd4-hostonly.config", ["--physical-only"]),
        ("physical-amd-pamd5b-btrfs.config", ["--root-fs", "btrfs"]),
    ):
        candidate = ROOT / "artifacts/kernel-configs" / config_name
        gate = subprocess.run(
            [sys.executable, str(ROOT / "scripts/verify-physical-kernel-config.py"),
             "--config", str(candidate), "--storage", "nvme", "--input", "usb",
             "--gpu", "amd", "--network-driver", "CONFIG_R8169",
             "--module-allowlist", str(ROOT / "config/hardware/physical-amd-r8169-modules.allow"),
             "--host-kvm", "amd", "--require-nft-nat",
             "--only-net-vendor", "CONFIG_NET_VENDOR_REALTEK",
             "--require-disabled", "CONFIG_8139TOO",
             "--require-disabled", "CONFIG_INTEL_IOMMU", *extra],
            capture_output=True, text=True,
        )
        # These archived builds resolved force-unload=y before the hardening
        # rule changed. Keep their bytes as evidence, and require the current
        # release gate to reject them for exactly that known reason.
        expected = ["FAIL CONFIG_MODULE_FORCE_UNLOAD: expected n, found y"]
        if gate.returncode != 1 or gate.stdout.splitlines() != expected:
            problems.append(f"artifacts/kernel-configs/{config_name}: unexpected gate result: "
                            f"{gate.stdout.strip() or gate.stderr.strip()}")
    module_paths = [line.split("#", 1)[0].strip() for line in
                    (ROOT / "config/hardware/physical-amd-r8169-modules.paths").read_text().splitlines()]
    module_paths = [line for line in module_paths if line]
    if (len(module_paths) != 13 or len(set(module_paths)) != 13 or
            "drivers/gpu/drm/amd/amdxcp/amdxcp.ko" not in module_paths):
        problems.append("config/hardware/physical-amd-r8169-modules.paths: expected 13 unique installed paths including amdxcp")
    installer = (ROOT / "scripts/install.sh").read_text()
    secure_cmdline = (ROOT / "config/secure-boot.cmdline.template").read_text()
    btrfs_cmdline = (ROOT / "config/secure-boot-btrfs.cmdline.template").read_text()
    for name, content in (("scripts/install.sh", installer),
                          ("config/secure-boot.cmdline.template", secure_cmdline),
                          ("config/secure-boot-btrfs.cmdline.template", btrfs_cmdline)):
        if "lsm=landlock,lockdown,yama,selinux " not in content:
            problems.append(f"{name}: boot LSM list diverges from kernel profile")
    if "rootfstype=btrfs rootflags=subvol=@ ro" not in btrfs_cmdline:
        problems.append("config/secure-boot-btrfs.cmdline.template: wrong Btrfs root flags")
    live_launcher = (ROOT / "scripts/launch-vm.sh").read_text()
    # The live ISO sees only launch-vm.sh's private 9p allowlist. Keep that
    # allowlist synchronized with every installer input, including files
    # reached late after a multi-hour @world rebuild.
    inputs = re.findall(r'\$REPO/((?:config|scripts)/[A-Za-z0-9_./-]+)', installer)
    for raw in sorted(set(inputs)):
        path = Path(raw)
        if path.name == ".":
            path = path.parent
        if not (ROOT / path).exists():
            problems.append(f"scripts/install.sh: missing input {path}")
        candidates = (path, *tuple(parent for parent in path.parents
                                    if str(parent) not in (".", "config", "scripts")))
        if not any(f'"$REPO/{candidate}"' in live_launcher for candidate in candidates):
            problems.append(f"scripts/launch-vm.sh: 9p share omits installer input {path}")
    for item in ("net-firewall/nftables", "config/firewall/nftables-vm.conf",
                 "config/firewall/gentooshit-firewall.init",
                 "rc-update add gentooshit-firewall boot"):
        if item not in installer:
            problems.append(f"scripts/install.sh: missing VM firewall integration: {item}")
    for name in ("launch-vm.sh", "launch-disk.sh", "launch-migration.sh",
                 "launch-secure-disk.sh", "launch-verified-root-vm.sh"):
        launcher = (ROOT / "scripts" / name).read_text()
        if '[[ "$CPUS" =~ ^[12]$ ]]' not in launcher:
            problems.append(f"scripts/{name}: two-vCPU ceiling is missing")
        if ('"$REPO/scripts/run-limited-vm.py" --memory-mb "$MEMORY_MB" '
                '--vcpus "$CPUS" -- qemu-system-x86_64') not in launcher:
            problems.append(f"scripts/{name}: host CPU and RAM gate is missing")
        disk_ids = (("sourcedisk", "targetdisk") if name == "launch-migration.sh" else
                    ("guestdisk", "esp") if name == "launch-verified-root-vm.sh" else
                    ("guestdisk",))
        required_devices = [
            *(f"-device virtio-blk-pci,drive={disk},disable-legacy=on" for disk in disk_ids),
            "virtio-net-pci,netdev=net0,disable-legacy=on",
            "virtio-rng-pci,rng=rng0,disable-legacy=on",
        ]
        if name in ("launch-disk.sh", "launch-secure-disk.sh",
                    "launch-verified-root-vm.sh"):
            required_devices.append("drive=guestdisk,disable-legacy=on,addr=0x7")
        if name == "launch-verified-root-vm.sh":
            required_devices.extend(("drive=esp,disable-legacy=on,addr=0x8",
                                     "GENTOO_VERIFIED_VM_ESP_SHA256",
                                     "GENTOO_VERIFIED_VM_OVMF_SHA256",
                                     "GENTOO_VERIFIED_VM_LUKS_UUID",
                                     "verify-secureboot-vars.sh"))
        if any(device not in launcher for device in required_devices) or 'if=virtio' in launcher:
            problems.append(f"scripts/{name}: modern-only virtio devices required")
    if '[[ "$KERNEL_JOBS" =~ ^[12]$ ]]' not in installer:
        problems.append("scripts/install.sh: two-job kernel ceiling is missing")
    resume_gate = '"$REPO/scripts/check-install-resume-selinux.sh" --root "$G"'
    if installer.count(resume_gate) != 3 or \
            '"$REPO/scripts/check-install-resume-selinux.sh"' not in (ROOT / "scripts/launch-vm.sh").read_text():
        problems.append("initial-install resume SELinux gate is not shipped and invoked")
    readonly_mount = installer.find('mount -o ro,noload "$ROOT" "$G"')
    normal_mount = installer.find('mkdir -p "$G" && mount "$ROOT" "$G"')
    swap_enable = installer.find('  swapon "$SWAP"')
    first_guard = installer.find(resume_gate, readonly_mount)
    second_guard = installer.find(resume_gate, normal_mount)
    marker_create = installer.find(
        'install -m 600 /dev/null "$progress_dir/initial-install-in-progress"')
    marker_write = installer.find(
        'printf \'initial-install-v1\\n\' > "$progress_dir/initial-install-in-progress"')
    completion_guard = installer.find(resume_gate, swap_enable)
    completion_marker_removal = installer.find(
        'rm -- "$G/var/lib/gentooshit-install/initial-install-in-progress"')
    if not (0 <= readonly_mount < normal_mount < swap_enable and
            readonly_mount < first_guard < normal_mount and
            normal_mount < second_guard < swap_enable and
            'progress_dir="$G/var/lib/gentooshit-install"' in installer and
            swap_enable < marker_create < marker_write < completion_guard and
            swap_enable < completion_guard < completion_marker_removal):
        problems.append("initial-install resume guards or completion marker order changed")
    tmpfiles_home = (ROOT / "config/tmpfiles-home.conf").read_text()
    if not re.search(r"^Q /home 0711 root root -$", tmpfiles_home, re.MULTILINE):
        problems.append("config/tmpfiles-home.conf: missing private /home override")
    runtime_template = (ROOT / "config/tmpfiles-user-runtime.conf.in").read_text()
    for rule in ("d /run/user 0755 root root -",
                 "z /run/user 0755 root root -",
                 "d /run/user/@DESKTOP_UID@ 0700 desktop desktop -",
                 "z /run/user/@DESKTOP_UID@ 0700 desktop desktop -"):
        if rule not in runtime_template.splitlines():
            problems.append(f"config/tmpfiles-user-runtime.conf.in: missing {rule}")
    for name in ("stage-strict.sh", "setup-enforcing.sh"):
        source = (ROOT / "config/selinux" / name).read_text()
        for required in ('! -L "$runtime_conf"', '-O "$runtime_conf"',
                         "grep -Fxq 'z /run/user 0755 root root -'",
                         "grep -Fxq \"z /run/user/$desktop_uid 0700 desktop desktop -\""):
            if required not in source:
                problems.append(f"config/selinux/{name}: runtime tmpfiles preflight is missing {required}")
    desktop_policy = (ROOT / "config/selinux/desktop_runtime.te").read_text()
    for rule in ("type_transition pipewire_t user_runtime_t:sock_file pipewire_runtime_t;",
                 'type_transition pipewire_t user_runtime_t:dir pipewire_runtime_t "pulse";',
                 "type gentooshit_wireplumber_conf_t;",
                 "typeattribute gentooshit_wireplumber_conf_t configfile;",
                 "allow wireplumber_t gentooshit_wireplumber_conf_t:file { getattr open read map };",
                 "allow systemd_tmpfiles_t user_runtime_t:dir { create getattr setattr };"):
        if rule not in desktop_policy:
            problems.append(f"config/selinux/desktop_runtime.te: missing {rule}")
    if "allow wireplumber_t etc_t:file map;" in desktop_policy:
        problems.append("config/selinux/desktop_runtime.te: broad etc_t mmap grant returned")
    portage_policy = (ROOT / "config/selinux/portage_sandbox.te").read_text()
    for rule in ("allow portage_t proc_t:filesystem mount;",
                 "allow portage_t proc_t:dir mounton;",
                 "allow portage_t node_t:udp_socket node_bind;",
                 "allow portage_t node_t:tcp_socket node_bind;"):
        if rule not in portage_policy:
            problems.append(f"config/selinux/portage_sandbox.te: missing {rule}")
    media_names: set[str] = set()
    for number, line in enumerate((ROOT / "config/inputs.sha256").read_text().splitlines(), start=1):
        match = re.fullmatch(r"([0-9a-f]{64})  ([^/]+)", line)
        if not match:
            problems.append(f"config/inputs.sha256:{number}: malformed checksum entry")
        elif match.group(2) in media_names:
            problems.append(f"config/inputs.sha256:{number}: duplicate filename")
        else:
            media_names.add(match.group(2))
    for file in sorted((base / "package.use").glob("*")):
        for number, line in enumerate(file.read_text().splitlines(), start=1):
            active = line.split("#", 1)[0].split()
            if len(active) < 2:
                continue
            bad = FORBIDDEN_BASE_USE.intersection(active[1:])
            if bad:
                problems.append(
                    f"{file.relative_to(ROOT)}:{number}: base enables {', '.join(sorted(bad))}"
                )

    candidates = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT, capture_output=True, check=True,
    ).stdout.split(b"\0")
    for raw_name in candidates:
        if not raw_name:
            continue
        name = raw_name.decode("utf-8", "surrogateescape")
        if name.startswith("qemu-run/"):
            problems.append(f"{name}: private VM runtime must not be staged")
            continue
        file = ROOT / name
        # Git records a symlink's path, not the bytes at its destination. Do
        # not follow a repository link into the host while scanning contents.
        if not file.is_symlink() and file.is_file() and contains_private_key(file):
            problems.append(f"{name}: private key material must not be committed")

    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    print(f"OK: {len(SHELL_FILES)} shell scripts, "
          f"{len(PYTHON_FILES) + len(PYTHON_MODULES)} Python files, "
          f"{len(pages)} pages, base USE flags")
    return 0


if __name__ == "__main__":
    sys.exit(main())
