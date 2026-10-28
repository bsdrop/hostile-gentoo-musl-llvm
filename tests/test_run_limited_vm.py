"""A loaded shared host must not admit another oversized VM."""

import importlib.util
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "run_limited_vm", ROOT / "scripts/run-limited-vm.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class VmAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.memory = {"MemTotal": 65536, "MemAvailable": 12288}
        self.cpus = set(range(12))

    def test_rejects_default_16g_guest_on_loaded_host(self):
        with self.assertRaisesRegex(MODULE.ResourceError, "only 12288 MiB"):
            MODULE.admission(16384, 2, self.memory, self.cpus, None, None, None)

    def test_small_guest_uses_two_preferred_host_cores_and_reserve(self):
        report = MODULE.admission(4096, 1, self.memory, self.cpus, None, None, None)
        self.assertEqual(report["host_cpus"], [10, 11])
        self.assertGreaterEqual(report["reserve_mib"], 4096)
        self.assertGreaterEqual(report["available_mib"] - report["guest_memory_mib"],
                                report["reserve_mib"])

    def test_falls_back_to_available_cpus_and_respects_explicit_mask(self):
        self.assertEqual(MODULE.select_cpus({0, 2, 4, 5}, None), (0, 2))
        self.assertEqual(MODULE.select_cpus(self.cpus, "4,5"), (4, 5))

    def test_cgroup_limit_and_oversized_cpuset_are_rejected(self):
        with self.assertRaises(MODULE.ResourceError):
            MODULE.admission(4096, 1, self.memory, self.cpus, 8192, None, None)
        with self.assertRaisesRegex(MODULE.ResourceError, "one or two CPU IDs"):
            MODULE.admission(4096, 1, self.memory, self.cpus, None, "4,5,6", None)


if __name__ == "__main__":
    unittest.main()
