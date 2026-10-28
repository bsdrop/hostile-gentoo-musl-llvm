"""Selection checks against real resolved Gentoo AMD kernel configs."""

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/verify-physical-kernel-config.py"
BASE = ROOT / "artifacts/kernel-configs/physical-amd-pamd5b-btrfs.config"
HOST_ONLY = ROOT / "artifacts/kernel-configs/physical-amd-pamd4-hostonly.config"
HOST_VERITY = ROOT / "artifacts/kernel-configs/physical-amd-pamd4-hostonly-verity.config"
HOST_VERITY_ZSTD = ROOT / "artifacts/kernel-configs/physical-amd-pamd4-hostonly-verity-zstd.config"
ALLOW = ROOT / "config/hardware/physical-amd-r8169-modules.allow"
VERITY = ROOT / "artifacts/kernel-configs/verity-v1.config"
SPEC = importlib.util.spec_from_file_location("physical_kernel_config", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class PhysicalKernelSelectionTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = Path(self.temp.name) / "resolved.config"
        self.allow = Path(self.temp.name) / "modules.allow"
        self.write_next_candidate(BASE)
        self.allow.write_bytes(ALLOW.read_bytes())

    def write_next_candidate(self, snapshot: Path):
        # Archived resolved configs predate the new force-unload policy. This
        # edit is a test fixture, not evidence of a rebuilt kernel.
        content = snapshot.read_text()
        self.assertEqual(content.count("CONFIG_MODULE_FORCE_UNLOAD=y"), 1)
        self.config.write_text(content.replace(
            "CONFIG_MODULE_FORCE_UNLOAD=y",
            "# CONFIG_MODULE_FORCE_UNLOAD is not set", 1))

    def replace_config(self, old: str, new: str):
        content = self.config.read_text()
        self.assertEqual(content.count(old), 1)
        self.config.write_text(content.replace(old, new, 1))

    def gate(self, *gpus: str, physical_only: bool = False,
             host_kvm: str = "amd", verified_root_backing: str | None = None,
             root_fs: str | None = None, firmware_zstd_only: bool = False,
             watchdog_driver: str | None = None):
        command = [sys.executable, str(SCRIPT), "--config", str(self.config),
                   "--storage", "nvme", "--root-fs",
                   root_fs or ("ext4" if physical_only else "btrfs"),
                   "--input", "usb", "--network-driver", "CONFIG_R8169",
                   "--module-allowlist", str(self.allow), "--host-kvm", host_kvm,
                   "--require-nft-nat"]
        for gpu in gpus:
            command.extend(("--gpu", gpu))
        if physical_only:
            command.append("--physical-only")
        if verified_root_backing:
            command.extend(("--verified-root-backing", verified_root_backing))
        if firmware_zstd_only:
            command.append("--firmware-zstd-only")
        if watchdog_driver:
            command.extend(("--watchdog-driver", watchdog_driver))
        return subprocess.run(command, capture_output=True, text=True, check=False)

    def test_watchdog_profile_rejects_current_build_and_wrong_driver(self):
        self.write_next_candidate(HOST_VERITY)
        current = self.gate("amd", physical_only=True,
                            verified_root_backing="files",
                            watchdog_driver="amd-sp5100")
        self.assertEqual(current.returncode, 1)
        self.assertIn("CONFIG_WATCHDOG_CORE: watchdog profile needs built-in y",
                      current.stdout)
        self.assertIn("CONFIG_SP5100_TCO: watchdog profile needs built-in y",
                      current.stdout)
        self.assertIn("CONFIG_PANIC_TIMEOUT: watchdog profile needs 1..300 seconds",
                      current.stdout)

        for old, new in (
            ("# CONFIG_WATCHDOG_CORE is not set", "CONFIG_WATCHDOG_CORE=y"),
            ("# CONFIG_WATCHDOG_NOWAYOUT is not set", "CONFIG_WATCHDOG_NOWAYOUT=y"),
            ("# CONFIG_SP5100_TCO is not set", "CONFIG_SP5100_TCO=y"),
            ("CONFIG_PANIC_TIMEOUT=0", "CONFIG_PANIC_TIMEOUT=30"),
        ):
            self.replace_config(old, new)
        prepared = self.gate("amd", physical_only=True,
                             verified_root_backing="files",
                             watchdog_driver="amd-sp5100")
        self.assertEqual(prepared.returncode, 0, prepared.stdout + prepared.stderr)

        self.replace_config("# CONFIG_I6300ESB_WDT is not set",
                            "CONFIG_I6300ESB_WDT=y")
        wrong = self.gate("amd", physical_only=True,
                          verified_root_backing="files",
                          watchdog_driver="amd-sp5100")
        self.assertEqual(wrong.returncode, 1)
        self.assertIn("CONFIG_I6300ESB_WDT: unselected watchdog driver",
                      wrong.stdout)

    def test_verified_root_backing_checks_real_resolved_configs(self):
        verified = MODULE.read_config(VERITY)
        self.assertEqual(MODULE.verified_root_problems(verified, "files"), [])
        self.assertEqual(MODULE.verified_root_problems(verified, "partitions"), [])
        current_physical = MODULE.read_config(BASE)
        missing = MODULE.verified_root_problems(current_physical, "files")
        self.assertTrue(any("CONFIG_DM_VERITY" in item for item in missing))
        self.assertTrue(any("CONFIG_DM_BUFIO" in item for item in missing))
        cli = self.gate("amd", physical_only=True, verified_root_backing="files")
        self.assertEqual(cli.returncode, 1)
        self.assertIn("CONFIG_DM_VERITY: verified root needs y", cli.stdout)
        missing_physical = self.gate("amd", verified_root_backing="files")
        self.assertEqual(missing_physical.returncode, 2)
        self.assertIn("requires --physical-only", missing_physical.stderr)

        no_loop = {**verified, "CONFIG_BLK_DEV_LOOP": "m"}
        self.assertTrue(any("CONFIG_BLK_DEV_LOOP" in item for item in
                            MODULE.verified_root_problems(no_loop, "files")))
        self.assertEqual(MODULE.verified_root_problems(no_loop, "partitions"), [])
        no_store = {**verified, "CONFIG_BTRFS_FS": "n"}
        self.assertTrue(any("CONFIG_BTRFS_FS" in item for item in
                            MODULE.verified_root_problems(no_store, "files")))
        self.assertEqual(MODULE.verified_root_problems(no_store, "partitions"), [])
        unexpected_fec = {**verified, "CONFIG_DM_VERITY_FEC": "y"}
        self.assertTrue(any("CONFIG_DM_VERITY_FEC" in item for item in
                            MODULE.verified_root_problems(unexpected_fec, "files")))

    def test_resolved_physical_host_verity_config_passes_full_static_gate(self):
        original = MODULE.read_config(HOST_ONLY)
        candidate = MODULE.read_config(HOST_VERITY)
        self.assertNotEqual(candidate["CONFIG_LOCALVERSION"],
                            original["CONFIG_LOCALVERSION"])
        self.write_next_candidate(HOST_VERITY)
        result = self.gate("amd", physical_only=True, verified_root_backing="files")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        wrong_root = self.gate("amd", physical_only=True,
                               verified_root_backing="files", root_fs="btrfs")
        self.assertEqual(wrong_root.returncode, 1)
        self.assertIn("verified-root image profile requires --root-fs ext4",
                      wrong_root.stdout)

    def test_zstd_firmware_profile_resolves_without_other_drivers(self):
        self.write_next_candidate(HOST_VERITY)
        old = self.gate("amd", physical_only=True,
                        verified_root_backing="files", firmware_zstd_only=True)
        self.assertEqual(old.returncode, 1)
        self.assertIn("CONFIG_FW_LOADER_COMPRESS: expected y", old.stdout)

        self.write_next_candidate(HOST_VERITY_ZSTD)
        new = self.gate("amd", physical_only=True,
                        verified_root_backing="files", firmware_zstd_only=True)
        self.assertEqual(new.returncode, 0, new.stdout + new.stderr)
        original = MODULE.read_config(HOST_VERITY)
        candidate = MODULE.read_config(HOST_VERITY_ZSTD)
        self.assertNotEqual(original["CONFIG_LOCALVERSION"], candidate["CONFIG_LOCALVERSION"])

    def test_unselected_gpu_requires_explicit_hybrid_selection(self):
        self.assertEqual(self.gate("amd").returncode, 0)
        self.replace_config("# CONFIG_DRM_I915 is not set", "CONFIG_DRM_I915=m")
        with self.allow.open("a") as stream:
            stream.write("CONFIG_DRM_I915\n")
        result = self.gate("amd")
        self.assertEqual(result.returncode, 1)
        self.assertIn("CONFIG_DRM_I915: unselected GPU backend", result.stdout)
        self.assertEqual(self.gate("amd", "intel-i915").returncode, 0)

    def test_unselected_kvm_vendor_is_rejected(self):
        self.replace_config("# CONFIG_KVM_INTEL is not set", "CONFIG_KVM_INTEL=y")
        result = self.gate("amd")
        self.assertEqual(result.returncode, 1)
        self.assertIn("CONFIG_KVM_INTEL: unselected KVM vendor", result.stdout)
        self.replace_config("CONFIG_KVM_AMD=y", "# CONFIG_KVM_AMD is not set")
        self.assertEqual(self.gate("amd", host_kvm="intel").returncode, 0)

    def test_physical_only_rejects_virtio_display(self):
        self.write_next_candidate(HOST_ONLY)
        self.assertEqual(self.gate("amd", physical_only=True).returncode, 0)
        self.replace_config("# CONFIG_DRM_VIRTIO_GPU is not set", "CONFIG_DRM_VIRTIO_GPU=y")
        result = self.gate("amd", physical_only=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("CONFIG_DRM_VIRTIO_GPU: guest-only feature", result.stdout)

    def test_forced_module_operations_rejected_in_archived_build(self):
        self.config.write_bytes(HOST_VERITY_ZSTD.read_bytes())
        old = self.gate("amd", physical_only=True,
                        verified_root_backing="files", firmware_zstd_only=True)
        self.assertEqual(old.returncode, 1)
        self.assertIn("CONFIG_MODULE_FORCE_UNLOAD: expected n, found y", old.stdout)
        self.write_next_candidate(HOST_VERITY_ZSTD)
        self.replace_config("# CONFIG_MODULE_FORCE_LOAD is not set",
                            "CONFIG_MODULE_FORCE_LOAD=y")
        forced_load = self.gate("amd", physical_only=True,
                                verified_root_backing="files", firmware_zstd_only=True)
        self.assertEqual(forced_load.returncode, 1)
        self.assertIn("CONFIG_MODULE_FORCE_LOAD: expected n, found y", forced_load.stdout)


if __name__ == "__main__":
    unittest.main()
