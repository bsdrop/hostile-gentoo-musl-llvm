"""Keep the A-to-B CPIO transformation narrow and preserve unselected entries."""

import importlib.util
import stat
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "derive_verified_root_b_initrd", ROOT / "scripts/derive-verified-root-b-initrd.py")
MODULE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)


def entry(name: str, data: bytes, mode: int = stat.S_IFREG | 0o600) -> bytes:
    encoded = name.encode() + b"\0"
    fields = (1, mode, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(encoded), 0)
    header = b"070701" + b"".join(f"{field:08X}".encode() for field in fields)
    prefix = header + encoded
    prefix += b"\0" * (-len(prefix) % 4)
    payload = prefix + data
    return payload + b"\0" * (-len(payload) % 4)


def fixture() -> bytes:
    selected = [entry(path, b"x" * len(source.read_bytes()))
                for path, source in MODULE.PATCHES.items()]
    return (entry("etc/untouched", b"keep-me\0") + b"".join(selected) +
            entry("TRAILER!!!", b"") + b"\0" * 32)


class DerivedInitrdTests(unittest.TestCase):
    def test_versioned_hooks_only_change_the_signed_slot_selector(self):
        for old_path, source in MODULE.PATCHES.items():
            if old_path == MODULE.V1_MANIFEST:
                continue
            original = ROOT / MODULE.VERIFIER.SERVICE_REPO_FILES[old_path]
            with self.subTest(path=old_path):
                expected = (original.read_bytes().replace(b"service-v1", b"service-v2")
                            .replace(b"@verity-service-v1", b"@verity-service-v2"))
                self.assertEqual(source.read_bytes(), expected)

    def test_only_selected_member_data_and_manifest_name_change(self):
        original = fixture()
        result = MODULE.derive(original)
        self.assertEqual(len(result), len(original))
        before = MODULE.VERIFIER.parse_newc(original)
        after = MODULE.VERIFIER.parse_newc(result)
        self.assertEqual(len(before), len(after))
        self.assertNotIn(MODULE.V1_MANIFEST, after)
        self.assertIn(MODULE.V2_MANIFEST, after)
        self.assertEqual(original[before["etc/untouched"].offset:
                                  before["etc/untouched"].offset + 8],
                         result[after["etc/untouched"].offset:
                                after["etc/untouched"].offset + 8])
        for old_path, source in MODULE.PATCHES.items():
            with self.subTest(path=old_path):
                new_path = MODULE.V2_MANIFEST if old_path == MODULE.V1_MANIFEST else old_path
                member = after[new_path]
                self.assertEqual(result[member.offset:member.offset + member.size],
                                 source.read_bytes())
                self.assertEqual(member, before[old_path])

    def test_changed_member_size_is_rejected(self):
        original = fixture()
        with tempfile.TemporaryDirectory() as temporary:
            changed = Path(temporary) / "short"
            changed.write_bytes(b"short")
            path = MODULE.V1_MANIFEST
            old = MODULE.PATCHES[path]
            MODULE.PATCHES[path] = changed
            try:
                with self.assertRaisesRegex(MODULE.DeriveError, "changes CPIO member size"):
                    MODULE.derive(original)
            finally:
                MODULE.PATCHES[path] = old


if __name__ == "__main__":
    unittest.main()
