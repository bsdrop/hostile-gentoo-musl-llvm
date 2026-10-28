"""Fixed force-off B host profile must reject unreviewed audit inputs."""

import importlib.util
import errno
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/audit-physical-forceoff-b-host-presign.py"
SPEC = importlib.util.spec_from_file_location("forceoff_b_presign", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class ForceoffHostPresignTests(unittest.TestCase):
    def test_io_error_names_the_unreadable_audit_file(self):
        with patch.object(MODULE.HOST, "sha256",
                          side_effect=OSError(errno.EIO, "Input/output error")):
            with self.assertRaisesRegex(MODULE.ForceoffAuditError,
                                        "new hash tree is unreadable"):
                MODULE.require_digest(Path("new.hash"), "0" * 64,
                                      "new hash tree")

    def test_manifest_requires_independent_exact_pin(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest"
            path.write_bytes(b"format=physical-file-v1\n")
            path.chmod(0o600)
            with self.assertRaisesRegex(MODULE.ForceoffAuditError, "independent pin"):
                MODULE.validate_manifest(path, "0" * 64)

    def test_archive_rejects_path_escape_before_metadata_comparison(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "modules.tar"
            with tarfile.open(path, "w:") as archive:
                for number in range(47):
                    name = "../escape" if number == 0 else f"{MODULE.MODULE_ROOT}/dir{number}"
                    member = tarfile.TarInfo(name)
                    member.type = tarfile.DIRTYPE
                    member.mode = 0o755
                    archive.addfile(member)
            with self.assertRaisesRegex(MODULE.ForceoffAuditError, "unsafe path"):
                MODULE.checked_members(path)

    def test_changed_release_markers_are_exact(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            old, new = work / "old", work / "new"
            for root in (old, new):
                (root / "etc").mkdir(parents=True)
                (root / "usr/lib").mkdir(parents=True)
                (root / "etc/fstab").write_text("reviewed mount\n")
            source = (b'GENTOOSHIT_VERIFIED_RELEASE="B-trial-20261027"\n'
                      b'GENTOOSHIT_PHYSICAL_SERVICE_TRIAL="B-20261027"\n')
            (old / "usr/lib/os-release").write_bytes(source)
            (new / "usr/lib/os-release").write_bytes(
                source.replace(b"20261027", b"20261028"))
            member = tarfile.TarInfo(str(MODULE.MODULE_ROOT))
            member.type = tarfile.DIRTYPE
            with patch.object(MODULE, "checked_members", return_value=[member]), \
                    patch.object(MODULE.BASE, "compare_output") as output, \
                    patch.object(MODULE, "compare_metadata", return_value=7), \
                    patch.object(MODULE, "compare_modules"):
                self.assertEqual(MODULE.compare_views(old, new, work / "unused.tar"), 7)
                self.assertEqual(output.call_count, 2)
            with (new / "usr/lib/os-release").open("ab") as stream:
                stream.write(b"unreviewed=1\n")
            with self.assertRaisesRegex(MODULE.ForceoffAuditError, "release markers differ"):
                MODULE.compare_views(old, new, work / "unused.tar")


if __name__ == "__main__":
    unittest.main()
