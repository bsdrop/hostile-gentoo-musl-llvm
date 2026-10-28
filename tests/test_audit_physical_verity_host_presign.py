"""The host pre-sign gate must reject self-pinned or incomplete inputs early."""

import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/audit-physical-verity-host-presign.py"
SPEC = importlib.util.spec_from_file_location("physical_host_presign", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class PhysicalHostPresignTests(unittest.TestCase):
    def test_rehashed_candidate_manifest_is_not_an_independent_pin(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "candidate.manifest"
            path.write_bytes(b"format=physical-file-v1\n")
            path.chmod(0o600)
            with self.assertRaisesRegex(MODULE.PresignError, "independent pin"):
                MODULE.validate_manifest(path, "0" * 64)

    def test_unreviewed_dependency_cannot_execute_before_hash_check(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            marker = root / "executed"
            (root / "audit-physical-verity-service.py").write_text(
                f"from pathlib import Path\nPath({str(marker)!r}).write_text('bad')\n")
            with patch.object(MODULE, "HERE", root):
                with self.assertRaisesRegex(MODULE.PresignError, "before import"):
                    MODULE.load("untrusted", "audit-physical-verity-service.py")
            self.assertFalse(marker.exists())

    def test_missing_member_is_rejected_even_on_readonly_btrfs(self):
        with tempfile.TemporaryDirectory() as directory:
            bundle = Path(directory) / "bundle"
            bundle.mkdir(mode=0o700)
            def tool_output(argv, **kwargs):
                if argv[0] == "findmnt":
                    return '{"filesystems":[{"fstype":"btrfs","source":"/dev/mapper/test"}]}'
                if argv[0] == "lsblk":
                    return "crypt\n"
                return "ro=true\n"
            with patch.object(MODULE.HOST, "require_success", side_effect=tool_output):
                with self.assertRaisesRegex(MODULE.PresignError, "missing or unexpected"):
                    MODULE.sealed_bundle(bundle)

    def test_long_fuse_comparison_keeps_exact_output_and_error_gate(self):
        argv = ["diff", "-qr", "old", "new"]
        with patch.object(MODULE.HOST, "run", return_value=subprocess.CompletedProcess(
                argv, 1, "one expected line\n", "")) as runner:
            MODULE.compare_output(argv, {"one expected line"}, 1)
            self.assertEqual(runner.call_args.kwargs["timeout"], 7200)
        with patch.object(MODULE.HOST, "run", return_value=subprocess.CompletedProcess(
                argv, 1, "one expected line\nunreviewed line\n", "")):
            with self.assertRaisesRegex(MODULE.PresignError, "result differs"):
                MODULE.compare_output(argv, {"one expected line"}, 1)


if __name__ == "__main__":
    unittest.main()
