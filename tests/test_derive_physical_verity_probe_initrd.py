"""The physical probe derivation copies only selected tools and hooks."""

import importlib.util
import stat
import sys
import unittest
from pathlib import Path

from tests.test_verify_physical_initrd import entry


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "derive_physical_probe", ROOT / "scripts/derive-physical-verity-initrd.py")
MODULE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)


def archive(*members: bytes) -> bytes:
    return b"".join(members) + entry("TRAILER!!!", b"") + b"\0" * 32


class PhysicalProbeDerivationTests(unittest.TestCase):
    def test_selected_tools_only_and_matching_shared_libraries(self):
        library = entry("usr/lib/libsample.so.1", b"same", stat.S_IFREG | 0o755)
        loader = entry("lib64/ld-linux-x86-64.so.2", b"loader", stat.S_IFREG | 0o755)
        base = archive(entry("init", b"base"), library, loader)
        tools = archive(library, loader,
                        *(entry(name, name.encode()) for name in MODULE.TOOLS),
                        entry("var/lib/dracut/hooks/pre-mount/99-mount-virtfs.sh", b"VM-only"))
        result, report = MODULE.derive(base, tools, b"signed manifest\n")
        members = MODULE.parse_newc(result)
        self.assertEqual(report["added_members"], 9)
        self.assertEqual(report["profile"], "pre-pivot-probe")
        self.assertIn("usr/bin/open-physical-verity-root.sh", members)
        self.assertIn("usr/bin/veritysetup", members)
        self.assertNotIn("var/lib/dracut/hooks/pre-mount/99-mount-virtfs.sh", members)
        self.assertEqual(result[members["init"].offset:members["init"].offset + 4], b"base")
        different = tools.replace(b"same", b"evil", 1)
        with self.assertRaisesRegex(MODULE.DeriveError, "different shared library"):
            MODULE.derive(base, different, b"signed manifest\n")
        with self.assertRaisesRegex(MODULE.DeriveError, "different shared library"):
            MODULE.derive(base, tools.replace(b"loader", b"broken", 1),
                          b"signed manifest\n")
        service, service_report = MODULE.derive(base, tools, b"signed manifest\n", True)
        self.assertEqual(service_report["profile"], "service-trial")
        self.assertIn("usr/bin/mount-physical-verity-state-service.sh",
                      MODULE.parse_newc(service))
        a_bootstrap, a_report = MODULE.derive(base, tools, b"A manifest\n",
                                                service_a_bootstrap=True)
        self.assertEqual(a_report["profile"], "service-a-bootstrap")
        a_members = MODULE.parse_newc(a_bootstrap)
        hook = a_members["usr/bin/mount-physical-verity-state-service.sh"]
        self.assertEqual(a_bootstrap[hook.offset:hook.offset + hook.size],
                         MODULE.SERVICE_A_ADDED[
                             "usr/bin/mount-physical-verity-state-service.sh"].read_bytes())
        with self.assertRaisesRegex(MODULE.DeriveError, "exclusive"):
            MODULE.derive(base, tools, b"manifest\n", True, True)


if __name__ == "__main__":
    unittest.main()
