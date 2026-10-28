"""Installed module verification must see modules outside kernel/."""

import importlib.util
import hashlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/verify-module-signatures.py"
SPEC = importlib.util.spec_from_file_location("verify_module_signatures", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
RELEASE = "7.3.0-gentoo-strict"


class InstalledModuleInventoryTests(unittest.TestCase):
    def test_enforcing_selinux_relabels_private_snapshot_only_after_modinfo_denial(self):
        denied = subprocess.CompletedProcess([], 1, "", "Permission denied")
        relabeled = subprocess.CompletedProcess([], 0, "", "")
        accepted = subprocess.CompletedProcess([], 0, RELEASE + " SMP\n", "")
        with patch.object(MODULE, "selinux_enforcing", return_value=True), \
                patch.object(MODULE.subprocess, "run",
                             side_effect=[denied, relabeled, accepted]) as runner:
            result = MODULE.module_vermagic(Path("/tmp/private/module.ko"),
                                            Path("/tmp/private"))
        self.assertEqual(result.stdout, accepted.stdout)
        self.assertEqual([call.args[0][0] for call in runner.call_args_list],
                         ["modinfo", "chcon", "modinfo"])
        with patch.object(MODULE, "selinux_enforcing", return_value=False), \
                patch.object(MODULE.subprocess, "run", return_value=denied) as runner:
            self.assertEqual(MODULE.module_vermagic(Path("/tmp/private/module.ko"),
                                                    Path("/tmp/private")).returncode, 1)
        runner.assert_called_once()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.tree = self.root / "lib/modules" / RELEASE
        (self.tree / "kernel/drivers").mkdir(parents=True)
        (self.tree / "updates").mkdir()
        (self.tree / "kernel/drivers/known.ko").write_bytes(b"in-tree fixture")
        (self.tree / "updates/external.ko").write_bytes(b"out-of-tree fixture")
        self.cert = self.root / "build.x509"
        self.cert.write_bytes(b"certificate fixture")

    def test_entire_release_tree_is_inventoried(self):
        internal, external = MODULE.installed_modules(self.root, RELEASE)
        self.assertEqual([path.name for path in internal], ["known.ko"])
        self.assertEqual([path.name for path in external], ["external.ko"])

    def test_usrmerge_lib_link_must_stay_inside_the_reviewed_root(self):
        (self.root / "usr").mkdir()
        (self.root / "lib").rename(self.root / "usr/lib")
        (self.root / "lib").symlink_to("usr/lib")
        internal, external = MODULE.installed_modules(self.root, RELEASE)
        self.assertEqual([path.name for path in internal + external],
                         ["known.ko", "external.ko"])
        (self.root / "lib").unlink()
        (self.root / "lib").symlink_to("/usr/lib")
        with self.assertRaisesRegex(ValueError, "unsafe /lib symlink"):
            MODULE.installed_modules(self.root, RELEASE)

    def test_unreviewed_external_module_fails_before_signature_checks(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), RELEASE, str(self.cert),
             "--root", str(self.root)], capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 1)
        self.assertIn("unreviewed external modules outside kernel/", result.stderr)

    def test_external_module_needs_both_lists_and_pinned_certificate(self):
        internal = self.root / "internal.paths"
        external = self.root / "external.paths"
        internal.write_text("drivers/known.ko\n")
        external.write_text("updates/external.ko\n")
        command = [sys.executable, str(SCRIPT), RELEASE, str(self.cert),
                   "--root", str(self.root), "--allowlist", str(internal),
                   "--build-cert-sha256", hashlib.sha256(self.cert.read_bytes()).hexdigest(),
                   "--external-allowlist", str(external),
                   "--external-certificate", str(self.cert)]
        missing_pin = subprocess.run(command, capture_output=True, text=True, check=False)
        self.assertEqual(missing_pin.returncode, 2)
        self.assertIn("external modules need both exact allowlists", missing_pin.stderr)
        wrong_pin = subprocess.run(
            [*command, "--external-cert-sha256", "0" * 64],
            capture_output=True, text=True, check=False)
        self.assertEqual(wrong_pin.returncode, 1)
        self.assertIn("external certificate differs", wrong_pin.stderr)
        same_signer = subprocess.run(
            [*command, "--external-cert-sha256",
             hashlib.sha256(self.cert.read_bytes()).hexdigest()],
            capture_output=True, text=True, check=False)
        self.assertEqual(same_signer.returncode, 1)
        self.assertIn("signer must differ", same_signer.stderr)

    def test_linked_or_compressed_external_module_is_rejected(self):
        linked = self.tree / "updates/linked.ko"
        linked.symlink_to("external.ko")
        with self.assertRaisesRegex(ValueError, "unreviewed symlink"):
            MODULE.installed_modules(self.root, RELEASE)
        linked.unlink()
        (self.tree / "updates/compressed.ko.zst").write_bytes(b"fixture")
        with self.assertRaisesRegex(ValueError, "compressed or unexpected"):
            MODULE.installed_modules(self.root, RELEASE)

    def test_depmod_text_index_must_match_exact_installed_set(self):
        paths = {"kernel/drivers/known.ko", "updates/external.ko"}
        records = MODULE.parse_dep_index(
            b"kernel/drivers/known.ko:\n"
            b"updates/external.ko: kernel/drivers/known.ko\n", paths)
        self.assertEqual(MODULE.dependency_closure(records, "updates/external.ko"), paths)
        with self.assertRaisesRegex(ValueError, "inventory mismatch"):
            MODULE.parse_dep_index(b"kernel/drivers/known.ko:\n", paths)
        with self.assertRaisesRegex(ValueError, "absent dependency"):
            MODULE.parse_dep_index(
                b"kernel/drivers/known.ko:\n"
                b"updates/external.ko: updates/missing.ko\n", paths)
        with self.assertRaisesRegex(ValueError, "dependency cycle"):
            MODULE.dependency_closure({"a.ko": ["b.ko"], "b.ko": ["a.ko"]}, "a.ko")

    def test_private_loader_view_replays_only_reviewed_modules(self):
        (self.tree / "modules.dep").write_text(
            "kernel/drivers/known.ko:\n"
            "updates/external.ko: kernel/drivers/known.ko\n")
        (self.tree / "modules.dep.bin").write_bytes(b"reviewed binary index")
        known = self.tree / "kernel/drivers/known.ko"
        external = self.tree / "updates/external.ko"
        files = [(known, "build"), (external, "external")]
        views = []

        def run(command, **_):
            if command[0] == "chcon":
                return subprocess.CompletedProcess(command, 0, "", "")
            self.assertEqual(command[0], "modprobe")
            root = Path(command[command.index("--dirname") + 1])
            if root == self.root:
                return subprocess.CompletedProcess(command, 1, "", "module not found")
            views.append(root)
            release = root / "lib/modules" / RELEASE
            name = command[-1]
            paths = [release / "kernel/drivers/known.ko"]
            if name == "external":
                paths.append(release / "updates/external.ko")
            return subprocess.CompletedProcess(
                command, 0, "".join(f"insmod {path}\n" for path in paths), "")

        with patch.object(MODULE, "selinux_enforcing", return_value=True), \
                patch.object(MODULE.subprocess, "run", side_effect=run):
            snapshots = MODULE.verify_loader_index(self.root, RELEASE, files)
        self.assertEqual(snapshots[known], hashlib.sha256(known.read_bytes()).hexdigest())
        self.assertEqual(snapshots[external], hashlib.sha256(external.read_bytes()).hexdigest())
        self.assertEqual(len(views), 2)
        self.assertFalse(views[0].exists())

    def test_private_loader_view_rejects_unreviewed_resolution(self):
        (self.tree / "modules.dep").write_text(
            "kernel/drivers/known.ko:\nupdates/external.ko:\n")
        (self.tree / "modules.dep.bin").write_bytes(b"reviewed binary index")
        files = [(self.tree / "kernel/drivers/known.ko", "build"),
                 (self.tree / "updates/external.ko", "external")]

        def run(command, **_):
            if command[0] == "chcon":
                return subprocess.CompletedProcess(command, 0, "", "")
            root = Path(command[command.index("--dirname") + 1])
            if root == self.root:
                return subprocess.CompletedProcess(command, 1, "", "module not found")
            return subprocess.CompletedProcess(command, 0, "insmod /etc/passwd\n", "")

        with patch.object(MODULE, "selinux_enforcing", return_value=True), \
                patch.object(MODULE.subprocess, "run", side_effect=run), \
                self.assertRaisesRegex(ValueError, "outside its reviewed tree"):
            MODULE.verify_loader_index(self.root, RELEASE, files)


if __name__ == "__main__":
    unittest.main()
