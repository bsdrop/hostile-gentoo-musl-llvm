"""A bootstrap hooks may differ from reviewed B hooks only in slot binding."""

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1] / "scripts/physical-verity"


class PhysicalServiceAHookTests(unittest.TestCase):
    def test_a_hooks_match_b_except_slot_and_header(self):
        pairs = (
            ("prepare-resolver-service.sh", "prepare-resolver-service-a.sh",
             b"# Physical service trial: bind one labeled DNS file before SELinux policy load.",
             b"# Physical A bootstrap: bind one labeled DNS file before SELinux policy load."),
            ("mount-state-service.sh", "mount-state-service-a.sh",
             b"# Physical service trial. Called after strict SELinux policy loading.",
             b"# Physical A bootstrap. Called after strict SELinux policy loading."),
        )
        for b_name, a_name, b_header, a_header in pairs:
            with self.subTest(hook=a_name):
                b = (ROOT / b_name).read_bytes()
                a = (ROOT / a_name).read_bytes()
                self.assertEqual(b.count(b_header), 1)
                self.assertEqual(b.count(b"slot=B && ${fields[6]} == subvolume=@physical-service-B"), 1)
                expected = b.replace(b_header, a_header).replace(
                    b"slot=B && ${fields[6]} == subvolume=@physical-service-B",
                    b"slot=A && ${fields[6]} == subvolume=@physical-service-A")
                self.assertEqual(a, expected)


if __name__ == "__main__":
    unittest.main()
