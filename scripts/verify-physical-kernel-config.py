#!/usr/bin/env python3
"""Reject an incomplete physical-host UKI/LUKS kernel candidate.

This checks a resolved .config, not fragment intentions or hardware support.
The caller must supply the boot disk, unlock keyboard, GPU, and NIC selections
from an independent device inventory.
"""

import argparse
import re
from pathlib import Path


ASSIGNMENT = re.compile(r"^(CONFIG_[A-Z0-9_]+)=(.*)$")
DISABLED = re.compile(r"^# (CONFIG_[A-Z0-9_]+) is not set$")
SYMBOL = re.compile(r"^CONFIG_[A-Z0-9_]+$")

COMMON = {
    "CONFIG_EFI": "y",
    "CONFIG_EFI_STUB": "y",
    "CONFIG_IKCONFIG": "y",
    "CONFIG_IKCONFIG_PROC": "y",
    "CONFIG_BLK_DEV_INITRD": "y",
    "CONFIG_FW_LOADER": "y",
    "CONFIG_EXTRA_FIRMWARE": '""',
    "CONFIG_FW_LOADER_USER_HELPER": "n",
    "CONFIG_BLK_DEV_DM": "y",
    "CONFIG_DM_CRYPT": "y",
    "CONFIG_CRYPTO_AES": "y",
    "CONFIG_CRYPTO_SHA256": "y",
    "CONFIG_CRYPTO_XTS": "y",
    "CONFIG_SECURITY_SELINUX": "y",
    "CONFIG_SECURITY_LANDLOCK": "y",
    "CONFIG_SECURITY_YAMA": "y",
    "CONFIG_LSM": '"landlock,lockdown,yama,selinux"',
    "CONFIG_DEFAULT_SECURITY_SELINUX": "y",
    "CONFIG_SECURITY_LOCKDOWN_LSM": "y",
    "CONFIG_IOMMU_DEFAULT_DMA_STRICT": "y",
    "CONFIG_CFI": "y",
    "CONFIG_LTO_CLANG_THIN": "y",
    "CONFIG_NF_TABLES": "y",
    "CONFIG_NF_TABLES_INET": "y",
    "CONFIG_NFT_CT": "y",
    "CONFIG_CMDLINE": '""',
    "CONFIG_HIBERNATION": "n",
    "CONFIG_SECURITY_SELINUX_BOOTPARAM": "n",
    "CONFIG_SECURITY_SELINUX_DEVELOP": "n",
    "CONFIG_KEXEC": "n",
    "CONFIG_BPF_SYSCALL": "n",
    "CONFIG_BPF_JIT": "n",
    "CONFIG_USERFAULTFD": "n",
    "CONFIG_KEXEC_FILE": "n",
    "CONFIG_KPROBES": "n",
    "CONFIG_FTRACE": "n",
    "CONFIG_DEBUG_FS": "n",
    "CONFIG_KALLSYMS_ALL": "n",
    "CONFIG_USB_MON": "n",
    "CONFIG_DEBUG_DEVRES": "n",
    "CONFIG_DEBUG_MISC": "n",
    "CONFIG_DEBUG_STACK_USAGE": "n",
}
STORAGE = {
    "nvme": {"CONFIG_BLK_DEV_NVME": "y", "CONFIG_NVME_CORE": "y"},
    "ahci": {
        "CONFIG_ATA": "y",
        "CONFIG_SATA_AHCI": "y",
        "CONFIG_SCSI": "y",
        "CONFIG_BLK_DEV_SD": "y",
    },
}
ROOT_FS = {
    "ext4": {"CONFIG_EXT4_FS": "y"},
    "btrfs": {
        "CONFIG_BTRFS_FS": "y",
        "CONFIG_BTRFS_FS_POSIX_ACL": "y",
        "CONFIG_BTRFS_FS_RUN_SANITY_TESTS": "n",
        "CONFIG_BTRFS_DEBUG": "n",
        "CONFIG_BTRFS_ASSERT": "n",
        "CONFIG_BTRFS_EXPERIMENTAL": "n",
    },
}
VERIFIED_ROOT = {
    "CONFIG_DM_BUFIO": "y",
    "CONFIG_DM_VERITY": "y",
    "CONFIG_EXT4_FS": "y",
    "CONFIG_DM_VERITY_VERIFY_ROOTHASH_SIG": "n",
    "CONFIG_DM_VERITY_FEC": "n",
}
INPUT = {
    "usb": {
        "CONFIG_USB": "y",
        "CONFIG_USB_XHCI_HCD": "y",
        "CONFIG_USB_XHCI_PCI": "y",
        "CONFIG_HID": "y",
        "CONFIG_HID_GENERIC": "y",
        "CONFIG_USB_HID": "y",
    },
    "atkbd": {"CONFIG_KEYBOARD_ATKBD": "y", "CONFIG_SERIO_I8042": "y"},
}
GPU = {
    "amd": "CONFIG_DRM_AMDGPU",
    "intel-i915": "CONFIG_DRM_I915",
    "intel-xe": "CONFIG_DRM_XE",
    "nouveau": "CONFIG_DRM_NOUVEAU",
}
WATCHDOG_DRIVERS = {
    "amd-sp5100": "CONFIG_SP5100_TCO",
    "intel-itco": "CONFIG_ITCO_WDT",
    "qemu-i6300esb": "CONFIG_I6300ESB_WDT",
}


def read_config(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for number, line in enumerate(path.read_text().splitlines(), 1):
        match = ASSIGNMENT.fullmatch(line) or DISABLED.fullmatch(line)
        if not match:
            continue
        symbol = match[1]
        if symbol in values:
            raise ValueError(f"{path}:{number}: duplicate {symbol}")
        values[symbol] = match[2] if line.startswith("CONFIG_") else "n"
    return values


def read_allowlist(path: Path) -> set[str]:
    symbols: set[str] = set()
    for number, line in enumerate(path.read_text().splitlines(), 1):
        value = line.split("#", 1)[0].strip()
        if not value:
            continue
        if not SYMBOL.fullmatch(value) or value in symbols:
            raise ValueError(f"{path}:{number}: malformed or duplicate module symbol")
        symbols.add(value)
    return symbols


def verified_root_problems(values: dict[str, str], backing: str) -> list[str]:
    """Require the signed-UKI dm-verity path before permitting a physical candidate."""
    if backing not in ("files", "partitions"):
        raise ValueError(f"unknown verified-root backing: {backing}")
    required = dict(VERIFIED_ROOT)
    if backing == "files":
        required["CONFIG_BLK_DEV_LOOP"] = "y"
        # The reviewed file-backed layout finds its data and hash-tree files
        # inside a LUKS/Btrfs store before mounting the verified ext4 image.
        required.update(ROOT_FS["btrfs"])
    problems = []
    for symbol, expected in required.items():
        actual = values.get(symbol, "n" if expected == "n" else "absent")
        if actual != expected:
            problems.append(f"{symbol}: verified root needs {expected}, found {actual}")
    return problems


def watchdog_problems(values: dict[str, str], profile: str) -> list[str]:
    """Check a selected watchdog path; boot-time arming still needs a live test."""
    if profile not in WATCHDOG_DRIVERS:
        raise ValueError(f"unknown watchdog profile: {profile}")
    selected = WATCHDOG_DRIVERS[profile]
    problems = []
    for symbol in ("CONFIG_WATCHDOG", "CONFIG_WATCHDOG_CORE",
                   "CONFIG_WATCHDOG_NOWAYOUT", selected):
        if values.get(symbol) != "y":
            problems.append(f"{symbol}: watchdog profile needs built-in y, "
                            f"found {values.get(symbol, 'absent')}")
    for symbol in sorted(set(WATCHDOG_DRIVERS.values()) - {selected}):
        if values.get(symbol, "n") != "n":
            problems.append(f"{symbol}: unselected watchdog driver is enabled")
    if values.get("CONFIG_SOFT_WATCHDOG", "n") != "n":
        problems.append("CONFIG_SOFT_WATCHDOG: software-only watchdog is enabled")
    timeout = values.get("CONFIG_PANIC_TIMEOUT", "")
    if not re.fullmatch(r"[1-9][0-9]{0,2}", timeout) or int(timeout) > 300:
        problems.append("CONFIG_PANIC_TIMEOUT: watchdog profile needs 1..300 seconds")
    return problems


def check_config(values: dict[str, str], storage: str, inputs: list[str],
                 gpus: list[str], network: list[str],
                 module_allowlist: set[str] | None = None,
                 nft_nat: bool = False, physical_only: bool = False,
                 host_kvm: str | None = None,
                 net_vendors: set[str] | None = None,
                 disabled: set[str] | None = None,
                 root_fs: str = "ext4",
                 firmware_zstd_only: bool = False,
                 verified_root_backing: str | None = None,
                 watchdog_driver: str | None = None) -> list[str]:
    problems: list[str] = []

    def require(symbol: str, expected: str) -> None:
        actual = values.get(symbol, "absent")
        if actual != expected:
            problems.append(f"{symbol}: expected {expected}, found {actual}")

    for symbol, expected in COMMON.items():
        require(symbol, expected)
    for symbol, expected in ROOT_FS[root_fs].items():
        require(symbol, expected)
    if verified_root_backing is not None:
        if root_fs != "ext4":
            problems.append("verified-root image profile requires --root-fs ext4")
        problems.extend(verified_root_problems(values, verified_root_backing))
    if watchdog_driver is not None:
        problems.extend(watchdog_problems(values, watchdog_driver))
    if firmware_zstd_only:
        require("CONFIG_FW_LOADER_COMPRESS", "y")
        require("CONFIG_FW_LOADER_COMPRESS_ZSTD", "y")
        for symbol in ("CONFIG_FW_LOADER_COMPRESS_XZ", "CONFIG_FW_LOADER_PAGED_BUF"):
            if values.get(symbol, "n") != "n":
                problems.append(f"{symbol}: expected disabled in zstd-only profile")
    # These symbols disappear entirely when their parent Kconfig switch is
    # disabled; either an explicit n or absence means no compiled path.
    for symbol in ("CONFIG_KEXEC_CORE", "CONFIG_CRASH_DUMP"):
        if values.get(symbol, "n") != "n":
            problems.append(f"{symbol}: expected disabled, found {values[symbol]}")
    for symbol, expected in STORAGE[storage].items():
        require(symbol, expected)
    for kind in inputs:
        for symbol, expected in INPUT[kind].items():
            require(symbol, expected)
    if nft_nat:
        for symbol in ("CONFIG_NF_NAT", "CONFIG_NF_NAT_MASQUERADE",
                       "CONFIG_NFT_NAT", "CONFIG_NFT_MASQ"):
            require(symbol, "y")
    if physical_only:
        for symbol in ("CONFIG_VIRTIO", "CONFIG_VIRTIO_PCI", "CONFIG_VIRTIO_BLK",
                       "CONFIG_VIRTIO_NET", "CONFIG_VIRTIO_INPUT",
                       "CONFIG_DRM_VIRTIO_GPU",
                       "CONFIG_HW_RANDOM_VIRTIO", "CONFIG_KVM_GUEST",
                       "CONFIG_HYPERVISOR_GUEST"):
            if values.get(symbol, "n") != "n":
                problems.append(f"{symbol}: guest-only feature remained enabled")
    if host_kvm:
        for symbol in ("CONFIG_KVM", "CONFIG_TUN", "CONFIG_BRIDGE",
                       "CONFIG_VHOST_NET", "CONFIG_NF_TABLES_BRIDGE",
                       "CONFIG_NFT_BRIDGE_META", "CONFIG_NF_CONNTRACK_BRIDGE"):
            require(symbol, "y")
        selected_kvm = "CONFIG_KVM_AMD" if host_kvm == "amd" else "CONFIG_KVM_INTEL"
        other_kvm = "CONFIG_KVM_INTEL" if host_kvm == "amd" else "CONFIG_KVM_AMD"
        require(selected_kvm, "y")
        if values.get(other_kvm, "n") != "n":
            problems.append(f"{other_kvm}: unselected KVM vendor is enabled")

    if "headless" in gpus:
        if len(gpus) != 1:
            problems.append("headless cannot be combined with a GPU profile")
        require("CONFIG_SERIAL_8250_CONSOLE", "y")
    else:
        for symbol in ("CONFIG_DRM", "CONFIG_DRM_SIMPLEDRM",
                       "CONFIG_VT_CONSOLE", "CONFIG_FRAMEBUFFER_CONSOLE"):
            require(symbol, "y")
        for gpu in gpus:
            if gpu in GPU:
                require(GPU[gpu], "m")
        if "nvidia-proprietary" in gpus:
            require("CONFIG_DRM_NOUVEAU", "n")
            require("CONFIG_MODULES", "y")
            require("CONFIG_MODVERSIONS", "y")
            trusted = values.get("CONFIG_SYSTEM_TRUSTED_KEYS", "")
            if trusted != '"certs/gentooshit_external_modules.pem"':
                problems.append("NVIDIA requires the reviewed external-module public certificate")
    selected_gpu = {GPU[gpu] for gpu in gpus if gpu in GPU}
    for symbol in sorted(set(GPU.values()) - selected_gpu):
        if values.get(symbol, "n") != "n":
            problems.append(f"{symbol}: unselected GPU backend is enabled")

    modules = values.get("CONFIG_MODULES", "absent")
    if modules == "y":
        # Forced insertion bypasses version/signature checks; forced removal
        # can tear down a module while references are still live. Ordinary
        # signed-module loading and unloading remain available.
        require("CONFIG_MODULE_FORCE_LOAD", "n")
        require("CONFIG_MODULE_FORCE_UNLOAD", "n")
        require("CONFIG_MODULE_UNLOAD", "y")
        for symbol in ("CONFIG_MODULE_SIG", "CONFIG_MODULE_SIG_ALL",
                       "CONFIG_MODULE_SIG_FORCE", "CONFIG_MODULE_SIG_SHA256"):
            require(symbol, "y")
        if "nvidia-proprietary" not in gpus:
            require("CONFIG_SYSTEM_TRUSTED_KEYS", '""')
        if module_allowlist is None:
            problems.append("module-capable profile needs an explicit --module-allowlist")
        else:
            actual_modules = {symbol for symbol, value in values.items() if value == "m"}
            for symbol in sorted(actual_modules - module_allowlist):
                problems.append(f"{symbol}: unreviewed loadable module")
            for symbol in sorted(module_allowlist - actual_modules):
                problems.append(f"{symbol}: allowlisted module did not resolve to m")
    elif modules == "n":
        if any(gpu != "headless" for gpu in gpus):
            problems.append("selected GPU profiles require signed modules")
        require("CONFIG_SYSTEM_TRUSTED_KEYS", '""')
    else:
        problems.append(f"CONFIG_MODULES has invalid value {modules}")

    for symbol in network:
        if not SYMBOL.fullmatch(symbol):
            problems.append(f"malformed network driver symbol: {symbol}")
        elif values.get(symbol) not in ("y", "m"):
            problems.append(f"{symbol}: selected network driver is not built")
        elif modules == "n" and values[symbol] != "y":
            problems.append(f"{symbol}: module-free kernel needs a built-in network driver")
    if net_vendors is not None:
        enabled_vendors = {symbol for symbol, value in values.items()
                           if symbol.startswith("CONFIG_NET_VENDOR_") and value in ("y", "m")}
        for symbol in sorted(enabled_vendors - net_vendors):
            problems.append(f"{symbol}: unreviewed network vendor enabled")
        for symbol in sorted(net_vendors - enabled_vendors):
            problems.append(f"{symbol}: required network vendor disabled")
    if disabled is not None:
        for symbol in sorted(disabled):
            if values.get(symbol, "n") != "n":
                problems.append(f"{symbol}: expected disabled, found {values[symbol]}")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True, help="resolved kernel .config")
    parser.add_argument("--storage", choices=STORAGE, required=True,
                        help="controller of the encrypted root disk")
    parser.add_argument("--root-fs", choices=ROOT_FS, default="ext4",
                        help="filesystem inside LUKS (default: ext4 VM fixture)")
    parser.add_argument("--input", choices=INPUT, action="append", required=True,
                        help="keyboard path available at the LUKS prompt; repeat for fallback")
    parser.add_argument("--gpu", choices=[*GPU, "nvidia-proprietary", "headless"],
                        action="append", required=True, help="repeat for a hybrid GPU")
    parser.add_argument("--network-driver", action="append", required=True,
                        help="CONFIG_ symbol for each inventoried NIC driver")
    parser.add_argument("--only-net-vendor", action="append",
                        help="require exactly these CONFIG_NET_VENDOR_* menus enabled; repeat for multiple vendors")
    parser.add_argument("--require-disabled", action="append",
                        help="reject an inventoried-host-unused CONFIG_ symbol if enabled; repeat as needed")
    parser.add_argument("--module-allowlist", type=Path,
                        help="reviewed exact CONFIG_ list for module-capable kernels")
    parser.add_argument("--require-nft-nat", action="store_true",
                        help="require nftables NAT and masquerade for host VM networking")
    parser.add_argument("--physical-only", action="store_true",
                        help="reject virtio guest drivers and hypervisor guest support")
    parser.add_argument("--host-kvm", choices=("amd", "intel"),
                        help="require KVM host, TAP/bridge and vhost-net")
    parser.add_argument("--firmware-zstd-only", action="store_true",
                        help="require zstd firmware decoding without the optional XZ loader")
    parser.add_argument("--verified-root-backing", choices=("files", "partitions"),
                        help="require built-in dm-verity and reviewed ext4 image support; "
                             "file-backed images also need built-in loop and Btrfs store support")
    parser.add_argument("--watchdog-driver", choices=WATCHDOG_DRIVERS,
                        help="require one built-in watchdog driver, nowayout and bounded panic reboot; "
                             "hardware identity, arming and timeout still need a live test")
    args = parser.parse_args()
    if args.verified_root_backing and not args.physical_only:
        parser.error("--verified-root-backing requires --physical-only")
    if len(args.input) != len(set(args.input)) or len(args.gpu) != len(set(args.gpu)):
        parser.error("duplicate input or GPU profile")
    if args.only_net_vendor is not None:
        if (len(args.only_net_vendor) != len(set(args.only_net_vendor)) or
                any(not re.fullmatch(r"CONFIG_NET_VENDOR_[A-Z0-9_]+", symbol)
                    for symbol in args.only_net_vendor)):
            parser.error("duplicate or malformed --only-net-vendor symbol")
    if args.require_disabled is not None:
        if (len(args.require_disabled) != len(set(args.require_disabled)) or
                any(not SYMBOL.fullmatch(symbol) for symbol in args.require_disabled)):
            parser.error("duplicate or malformed --require-disabled symbol")
    try:
        values = read_config(args.config)
        allowlist = read_allowlist(args.module_allowlist) if args.module_allowlist else None
    except (OSError, UnicodeError, ValueError) as error:
        parser.error(str(error))
    problems = check_config(values, args.storage, args.input, args.gpu,
                            args.network_driver, allowlist, args.require_nft_nat,
                            args.physical_only, args.host_kvm,
                            set(args.only_net_vendor) if args.only_net_vendor is not None else None,
                            set(args.require_disabled) if args.require_disabled is not None else None,
                            args.root_fs, args.firmware_zstd_only,
                            args.verified_root_backing, args.watchdog_driver)
    if problems:
        for problem in problems:
            print(f"FAIL {problem}")
        return 1
    print("Physical kernel candidate config passed static boot/security checks; "
          "device IDs, firmware, signed modules and real boot remain unverified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
