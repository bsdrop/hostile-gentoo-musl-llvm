"""The fixed physical service audit must reject extra root changes and unsafe views."""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/audit-physical-verity-service.py"
SPEC = importlib.util.spec_from_file_location("physical_service_audit", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class PhysicalServiceAuditTests(unittest.TestCase):
    def test_only_exact_fstab_selector_and_release_append_are_allowed(self):
        with tempfile.TemporaryDirectory() as directory:
            old, new = Path(directory) / "old", Path(directory) / "new"
            for root in (old, new):
                (root / "etc").mkdir(parents=True)
                (root / "usr/lib").mkdir(parents=True)
            old_fstab = b"/dev/mapper/gentooshit-verified-root / ext4 ro,noload 0 0\n"
            old_release = b"NAME=Gentoo\n"
            (old / "etc/fstab").write_bytes(old_fstab)
            (new / "etc/fstab").write_bytes(old_fstab.replace(
                b"gentooshit-verified-root", b"gentooshit-physical-verified-root"))
            (old / "usr/lib/os-release").write_bytes(old_release)
            (new / "usr/lib/os-release").write_bytes(
                old_release + b'GENTOOSHIT_PHYSICAL_SERVICE_TRIAL="B-20261027"\n')
            MODULE.exact_changed_files(old, new)
            (new / "etc/fstab").write_bytes((new / "etc/fstab").read_bytes() + b"rw\n")
            with self.assertRaisesRegex(MODULE.AuditError, "fstab differs"):
                MODULE.exact_changed_files(old, new)
            (new / "etc/fstab").write_bytes(old_fstab.replace(
                b"gentooshit-verified-root", b"gentooshit-physical-verified-root"))
            (new / "usr/lib/os-release").write_bytes(old_release + b"UNREVIEWED=1\n")
            with self.assertRaisesRegex(MODULE.AuditError, "os-release differs"):
                MODULE.exact_changed_files(old, new)

    def test_audit_mount_rejects_writable_or_unconfined_views(self):
        with tempfile.TemporaryDirectory() as directory:
            mount = Path(directory) / "view"
            mount.mkdir()
            source = "/dev/mapper/physical-audit-old-neutral"
            record = {"target": str(mount), "source": source, "fstype": "ext4",
                      "options": "ro,nosuid,nodev,noexec,context=system_u:object_r:mnt_t,norecovery"}
            with patch.object(MODULE, "run", return_value=json.dumps({"filesystems": [record]})):
                MODULE.one_mount(mount, source, True)
            for option in ("rw,nosuid,nodev,noexec,context=system_u:object_r:mnt_t,norecovery",
                           "ro,nosuid,nodev,noexec,seclabel,norecovery",
                           "ro,nosuid,nodev,noexec,context=system_u:object_r:mnt_t"):
                with self.subTest(option=option), patch.object(
                        MODULE, "run", return_value=json.dumps(
                            {"filesystems": [{**record, "options": option}]})):
                    with self.assertRaisesRegex(MODULE.AuditError, "not the reviewed"):
                        MODULE.one_mount(mount, source, True)


if __name__ == "__main__":
    unittest.main()
