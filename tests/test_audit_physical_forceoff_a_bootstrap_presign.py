"""The A signer must authenticate an independently pinned, unchanged B image."""

import argparse
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/audit-physical-forceoff-a-bootstrap-presign.py"
SPEC = importlib.util.spec_from_file_location("physical_a_presign", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class PhysicalABootstrapPresignTests(unittest.TestCase):
    def test_rehashed_manifest_is_not_independent_review(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "manifest"
            path.write_bytes(b"format=physical-file-v1\n")
            path.chmod(0o600)
            with self.assertRaisesRegex(MODULE.BootstrapError, "independent pin"):
                MODULE.validate_manifest(path, "0" * 64)

    def test_unreviewed_source_auditor_cannot_execute_before_hash_check(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            marker = root / "executed"
            (root / "audit-physical-forceoff-b-host-presign.py").write_text(
                f"from pathlib import Path\nPath({str(marker)!r}).write_text('bad')\n")
            with patch.object(MODULE, "HERE", root):
                with self.assertRaisesRegex(MODULE.BootstrapError, "before import"):
                    MODULE.reviewed_source_auditor()
            self.assertFalse(marker.exists())

    def test_ro_bundle_requires_exact_two_private_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            bundle = Path(temporary) / "bundle"
            bundle.mkdir(mode=0o700)
            def tool_output(argv, **kwargs):
                if argv[0] == "findmnt":
                    return '{"filesystems":[{"fstype":"btrfs","source":"/dev/mapper/test"}]}'
                if argv[0] == "lsblk":
                    return "crypt\n"
                return "ro=true\n"
            with patch.object(MODULE.HOST, "require_success", side_effect=tool_output):
                with self.assertRaisesRegex(MODULE.BootstrapError, "exactly the image and tree"):
                    MODULE.sealed_bundle(bundle)

    def test_changed_image_fails_before_veritysetup(self):
        with patch.object(MODULE.HOST, "sha256", side_effect=[MODULE.TREE_SHA256,
                                                                "0" * 64]), \
                patch.object(MODULE.HOST, "require_success") as command:
            with self.assertRaisesRegex(MODULE.BootstrapError, "root image differs"):
                MODULE.complete_pass(Path("root.ext4"), Path("root.hash"))
            command.assert_not_called()

    def test_full_gate_requires_two_complete_passes_and_stable_tree(self):
        args = argparse.Namespace(manifest=Path("manifest"),
                                  manifest_sha256=MODULE.A_MANIFEST_SHA256,
                                  fsverity=Path("fsverity"),
                                  fsverity_library=Path("libfsverity.so.0"),
                                  bundle=Path("/tmp/bundle"))
        with patch.object(MODULE, "validate_manifest"), \
                patch.object(MODULE, "tool_env", return_value={}), \
                patch.object(MODULE.Path, "resolve", return_value=args.bundle), \
                patch.object(MODULE, "sealed_bundle", return_value=(Path("data"), Path("tree"))), \
                patch.object(MODULE.HOST, "measure_file", side_effect=[
                    MODULE.TREE_FSVERITY_MEASUREMENT, "two"]), \
                patch.object(MODULE, "complete_pass") as full:
            with self.assertRaisesRegex(MODULE.BootstrapError, "measurement changed"):
                MODULE.audit(args)
            self.assertEqual(full.call_count, 2)

    def test_fixed_fsverity_measurement_fails_before_data_passes(self):
        args = argparse.Namespace(manifest=Path("manifest"),
                                  manifest_sha256=MODULE.A_MANIFEST_SHA256,
                                  fsverity=Path("fsverity"),
                                  fsverity_library=Path("libfsverity.so.0"),
                                  bundle=Path("/tmp/bundle"))
        with patch.object(MODULE, "validate_manifest"), \
                patch.object(MODULE, "tool_env", return_value={}), \
                patch.object(MODULE.Path, "resolve", return_value=args.bundle), \
                patch.object(MODULE, "sealed_bundle", return_value=(Path("data"), Path("tree"))), \
                patch.object(MODULE.HOST, "measure_file", return_value="wrong"), \
                patch.object(MODULE, "complete_pass") as full:
            with self.assertRaisesRegex(MODULE.BootstrapError, "differs from reviewed B"):
                MODULE.audit(args)
            full.assert_not_called()


if __name__ == "__main__":
    unittest.main()
