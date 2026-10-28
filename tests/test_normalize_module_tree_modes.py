"""Public-module mode repair must refuse private or unexpected tree entries."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/normalize-module-tree-modes.py"
RELEASE = "7.3.0-gentoo-u20261028PAMD4HVZC-strict"
METADATA = ("modules.alias", "modules.builtin", "modules.builtin.modinfo",
            "modules.dep", "modules.dep.bin", "modules.order")


class InstalledPublicModesTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.tree = self.root / "lib/modules" / RELEASE
        self.module = self.tree / "kernel/drivers/known.ko"
        self.module.parent.mkdir(parents=True)
        self.module.write_bytes(b"signed module fixture")
        for name in METADATA:
            (self.tree / name).write_bytes(b"public index fixture")
        self.allow = self.root / "modules.paths"
        self.allow.write_text("drivers/known.ko\n")
        for path in (self.root / "lib", self.root / "lib/modules", self.tree,
                     self.tree / "kernel", self.module.parent):
            path.chmod(0o700)
        for path in (self.module, *(self.tree / name for name in METADATA)):
            path.chmod(0o600)

    def gate(self, *extra):
        return subprocess.run(
            [sys.executable, str(SCRIPT), RELEASE, "--root", str(self.root),
             "--allowlist", str(self.allow), *extra],
            capture_output=True, text=True, check=False)

    def test_private_umask_install_is_normalized_after_exact_inventory(self):
        self.assertEqual(self.gate().returncode, 1)
        self.assertIn("not mode 0755", self.gate().stderr)
        applied = self.gate("--apply")
        self.assertEqual(applied.returncode, 0, applied.stderr)
        self.assertEqual(self.gate().returncode, 0)
        self.assertEqual(self.tree.stat().st_mode & 0o777, 0o755)
        self.assertEqual(self.module.stat().st_mode & 0o777, 0o644)

    def test_unreviewed_private_file_blocks_all_mode_changes(self):
        private = self.tree / "signing_key.pem"
        private.write_bytes(b"private fixture")
        private.chmod(0o600)
        rejected = self.gate("--apply")
        self.assertEqual(rejected.returncode, 1)
        self.assertIn("unreviewed module-tree file", rejected.stderr)
        self.assertEqual(private.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.module.stat().st_mode & 0o777, 0o600)

    def test_unreviewed_symlink_and_missing_module_fail_closed(self):
        linked = self.module.parent / "escape.ko"
        linked.symlink_to("known.ko")
        self.assertIn("unreviewed module-tree symlink", self.gate("--apply").stderr)
        linked.unlink()
        self.allow.write_text("drivers/known.ko\ndrivers/missing.ko\n")
        result = self.gate("--apply")
        self.assertEqual(result.returncode, 1)
        self.assertIn("module inventory differs", result.stderr)
        self.assertEqual(self.module.stat().st_mode & 0o777, 0o600)

    def test_misnamed_private_certificate_is_never_chmodded(self):
        certificate = self.tree / "gentooshit-build.x509"
        certificate.write_bytes(b"possible private material")
        certificate.chmod(0o600)
        result = self.gate("--apply")
        self.assertEqual(result.returncode, 1)
        self.assertIn("public module certificate mode differs", result.stderr)
        self.assertEqual(certificate.stat().st_mode & 0o777, 0o600)

    def test_gentoo_usrmerge_relative_lib_link_resolves_inside_root(self):
        (self.root / "usr").mkdir()
        (self.root / "lib").rename(self.root / "usr/lib")
        (self.root / "lib").symlink_to("usr/lib")
        result = self.gate("--apply")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.gate().returncode, 0)
        self.assertEqual(self.module.stat().st_mode & 0o777, 0o644)

    def test_absolute_lib_link_cannot_redirect_out_of_offline_root(self):
        (self.root / "usr").mkdir()
        (self.root / "lib").rename(self.root / "usr/lib")
        (self.root / "lib").symlink_to("/usr/lib")
        result = self.gate("--apply")
        self.assertEqual(result.returncode, 1)
        self.assertIn("unsafe module-tree lib symlink", result.stderr)
        self.assertEqual((self.root / "usr/lib/modules" / RELEASE /
                          "kernel/drivers/known.ko").stat().st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main()
