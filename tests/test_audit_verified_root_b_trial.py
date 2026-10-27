"""The VM content audit must fail closed on mount and comparison drift."""

import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SPEC = importlib.util.spec_from_file_location(
    "audit_verified_root_b_trial",
    Path(__file__).resolve().parents[1] / "scripts/audit-verified-root-b-trial.py")
AUDIT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(AUDIT)


def result(stdout: str, code: int = 0) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], code, stdout, "")


class RootAuditTests(unittest.TestCase):
    def test_mount_rejects_submount_and_wrong_verity_hash(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            record = {"target": str(root), "source": "/dev/mapper/a",
                      "fstype": "ext4", "options": "ro,nosuid,nodev,noexec,norecovery"}
            status = ("type: VERITY\nstatus: verified\nmode: readonly\n"
                      "hash name: sha256\nroot hash: " + AUDIT.A_HASH + "\n")
            with patch.object(AUDIT, "run", side_effect=[
                    result(json.dumps({"filesystems": [{**record, "children": [record]}]}))]):
                with self.assertRaisesRegex(AUDIT.AuditError, "submounts"):
                    AUDIT.checked_mount(root, AUDIT.A_HASH, neutral=False)
            with patch.object(AUDIT, "run", side_effect=[
                    result(json.dumps({"filesystems": [record]})), result(status)]):
                with self.assertRaisesRegex(AUDIT.AuditError, "differs from pinned"):
                    AUDIT.checked_mount(root, AUDIT.B_HASH, neutral=False)

    def test_exact_change_and_extra_metadata_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            roots = [base / name for name in ("a", "b", "a-content", "b-content")]
            for root in roots:
                (root / "usr/lib").mkdir(parents=True)
            old = b"ID=gentoo\n"
            for root in (roots[0], roots[2]):
                (root / AUDIT.CHANGED).write_bytes(old)
            for root in (roots[1], roots[3]):
                (root / AUDIT.CHANGED).write_bytes(old + AUDIT.APPEND)
            difference = (f"Files {roots[2] / AUDIT.CHANGED} and "
                          f"{roots[3] / AUDIT.CHANGED} differ\n")
            mounts = [{"mapper": str(index), "root_hash": "pin"}
                      for index in range(4)]
            with patch.object(AUDIT, "checked_mount", side_effect=mounts), \
                    patch.object(AUDIT, "run", side_effect=[
                        result("Enforcing\n"), result(difference, 1),
                        result(AUDIT.EXPECTED_METADATA)]):
                self.assertEqual(AUDIT.audit(*roots)["result"], "verified-one-file-change")
            with patch.object(AUDIT, "checked_mount", side_effect=mounts), \
                    patch.object(AUDIT, "run", side_effect=[
                        result("Enforcing\n"), result(difference + "Only in B: evil\n", 1)]):
                with self.assertRaisesRegex(AUDIT.AuditError, "byte/tree"):
                    AUDIT.audit(*roots)
            with patch.object(AUDIT, "checked_mount", side_effect=mounts), \
                    patch.object(AUDIT, "run", side_effect=[
                        result("Enforcing\n"), result(difference, 1),
                        result(AUDIT.EXPECTED_METADATA + ".f........x etc/shadow\n")]):
                with self.assertRaisesRegex(AUDIT.AuditError, "metadata"):
                    AUDIT.audit(*roots)
            (roots[3] / AUDIT.CHANGED).write_bytes(old + AUDIT.APPEND + b"x")
            with patch.object(AUDIT, "checked_mount", side_effect=mounts), \
                    patch.object(AUDIT, "run", return_value=result("Enforcing\n")):
                with self.assertRaisesRegex(AUDIT.AuditError, "precisely"):
                    AUDIT.audit(*roots)


if __name__ == "__main__":
    unittest.main()
