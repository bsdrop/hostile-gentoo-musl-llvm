"""Stopped-source label audit rejects stale installed paths without following links."""

import errno
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/audit-source-selinux-labels.py"
SPEC = importlib.util.spec_from_file_location("source_label_audit", SCRIPT)
assert SPEC and SPEC.loader
AUDIT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(AUDIT)


class SourceLabelAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "source"
        self.root.mkdir()
        for name in ("etc", "usr", "opt"):
            (self.root / name).mkdir()
        (self.root / "etc" / "config").write_text("data")

    def xattr(self, bad=(), unlabeled=()):
        bad = set(bad)
        unlabeled = set(unlabeled)

        def read(path, name, *, follow_symlinks):
            self.assertEqual(name, "security.selinux")
            self.assertFalse(follow_symlinks)
            if Path(path) in unlabeled:
                raise OSError(errno.ENODATA, "no label")
            kind = "portage_tmp_t" if Path(path) in bad else "etc_t"
            return f"system_u:object_r:{kind}:s0".encode()

        return mock.patch.object(AUDIT.os, "getxattr", side_effect=read)

    def test_rejects_stale_installed_file(self):
        bad = self.root / "etc" / "config"
        with self.xattr(bad=(bad,)):
            with self.assertRaisesRegex(AUDIT.LabelAuditError, "1 installed paths retain"):
                AUDIT.audit(self.root)

    def test_clean_tree_does_not_follow_symlink(self):
        outside = Path(self.temp.name) / "outside"
        outside.mkdir()
        (outside / "stale").write_text("not part of source")
        (self.root / "usr" / "outside").symlink_to(outside, target_is_directory=True)
        with self.xattr(bad=(outside / "stale",)):
            report = AUDIT.audit(self.root)
        self.assertEqual(report["portage_tmp_entries"], 0)
        self.assertEqual(report["checked_entries"], 5)

    def test_missing_label_on_installed_root_fails_closed(self):
        with self.xattr(unlabeled=(self.root / "etc",)):
            with self.assertRaisesRegex(AUDIT.LabelAuditError, "unlabeled"):
                AUDIT.audit(self.root)

    def test_missing_label_on_installed_file_fails_closed(self):
        with self.xattr(unlabeled=(self.root / "etc" / "config",)):
            with self.assertRaisesRegex(AUDIT.LabelAuditError, '1 installed paths lack.*"etc/config"'):
                AUDIT.audit(self.root)

    def test_reports_both_error_types_with_bounded_examples(self):
        bad = []
        for number in range(20):
            path = self.root / "etc" / f"stale-{number:02d}"
            path.write_text("data")
            bad.append(path)
        missing = self.root / "etc" / "config"
        with self.xattr(bad=bad, unlabeled=(missing,)):
            with self.assertRaises(AUDIT.LabelAuditError) as caught:
                AUDIT.audit(self.root)
        message = str(caught.exception)
        self.assertIn("20 installed paths retain portage_tmp_t", message)
        self.assertIn("1 installed paths lack security.selinux", message)
        stale_examples = json.loads(message.split("first paths: ", 1)[1].split("; ", 1)[0])
        self.assertEqual(len(stale_examples), 8)
        self.assertIn('"etc/config"', message)

    def test_directory_depth_limit_fails_closed(self):
        nested = self.root / "etc"
        for _ in range(5):
            nested /= "deeper"
            nested.mkdir()
        with self.xattr(), mock.patch.object(AUDIT, "MAX_DEPTH", 4):
            with self.assertRaisesRegex(AUDIT.LabelAuditError, "directory depth"):
                AUDIT.audit(self.root)

    def test_linked_installed_root_fails_closed(self):
        (self.root / "opt").rmdir()
        (self.root / "opt").symlink_to(self.root / "usr", target_is_directory=True)
        with self.xattr():
            with self.assertRaisesRegex(AUDIT.LabelAuditError, "linked"):
                AUDIT.audit(self.root)


if __name__ == "__main__":
    unittest.main()
