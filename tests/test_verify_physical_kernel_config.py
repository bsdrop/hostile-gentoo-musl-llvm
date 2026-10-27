"""Selection checks against real resolved Gentoo AMD kernel configs."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/verify-physical-kernel-config.py"
BASE = ROOT / "artifacts/kernel-configs/physical-amd-pamd5b-btrfs.config"
HOST_ONLY = ROOT / "artifacts/kernel-configs/physical-amd-pamd4-hostonly.config"
ALLOW = ROOT / "config/hardware/physical-amd-r8169-modules.allow"


class PhysicalKernelSelectionTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = Path(self.temp.name) / "resolved.config"
        self.allow = Path(self.temp.name) / "modules.allow"
        self.config.write_bytes(BASE.read_bytes())
        self.allow.write_bytes(ALLOW.read_bytes())

    def replace_config(self, old: str, new: str):
        content = self.config.read_text()
        self.assertEqual(content.count(old), 1)
        self.config.write_text(content.replace(old, new, 1))

    def gate(self, *gpus: str, physical_only: bool = False,
             host_kvm: str = "amd"):
        command = [sys.executable, str(SCRIPT), "--config", str(self.config),
                   "--storage", "nvme", "--root-fs", "ext4" if physical_only else "btrfs",
                   "--input", "usb", "--network-driver", "CONFIG_R8169",
                   "--module-allowlist", str(self.allow), "--host-kvm", host_kvm,
                   "--require-nft-nat"]
        for gpu in gpus:
            command.extend(("--gpu", gpu))
        if physical_only:
            command.append("--physical-only")
        return subprocess.run(command, capture_output=True, text=True, check=False)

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
        self.config.write_bytes(HOST_ONLY.read_bytes())
        self.assertEqual(self.gate("amd", physical_only=True).returncode, 0)
        self.replace_config("# CONFIG_DRM_VIRTIO_GPU is not set", "CONFIG_DRM_VIRTIO_GPU=y")
        result = self.gate("amd", physical_only=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("CONFIG_DRM_VIRTIO_GPU: guest-only feature", result.stdout)


if __name__ == "__main__":
    unittest.main()
