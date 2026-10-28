"""Malformed efibootmgr headers must fail before any A/B state mutation."""

import re
import shlex
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCES = [ROOT / "scripts/uki-abctl.sh", ROOT / "scripts/publish-uki-slot.sh"]
FUNCTIONS = [re.search(r"^boot_headers\(\) \{\n.*?^\}", path.read_text(),
                       re.MULTILINE | re.DOTALL) for path in SOURCES]
STATE = "BootCurrent: 0004\nBootOrder: 0004,0005,0000\n"


class BootHeaderTests(unittest.TestCase):
    def check(self, state: str) -> list[subprocess.CompletedProcess[str]]:
        results = []
        for function in FUNCTIONS:
            self.assertIsNotNone(function)
            command = ("set -euo pipefail\n" + function.group() + "\n"
                       f"boot_headers {shlex.quote(state)}\n"
                       "printf '%s|%s|%s' \"$current\" \"$order\" \"$next\"\n")
            results.append(subprocess.run(["bash", "-c", command], capture_output=True,
                                          text=True, check=False))
        return results

    def test_both_mutators_use_same_header_parser(self):
        self.assertTrue(all(function is not None for function in FUNCTIONS))
        self.assertEqual(FUNCTIONS[0].group(), FUNCTIONS[1].group())

    def test_exact_headers_and_one_pending_bootnext_are_parsed(self):
        for result in self.check(STATE):
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "0004|0004,0005,0000|")
        for result in self.check(STATE + "BootNext: 0005\n"):
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "0004|0004,0005,0000|0005")

    def test_missing_duplicate_or_malformed_headers_are_rejected(self):
        malformed = (
            STATE.replace("BootCurrent: 0004\n", ""),
            STATE + "BootCurrent: INVALID\n",
            STATE + "BootOrder: 0004,0005\n",
            STATE.replace("BootOrder: 0004,0005,0000", "BootOrder: 0004,,0005"),
            STATE.replace("BootOrder: 0004,0005,0000", "BootOrder: 0004,0005,"),
            STATE + "BootNext: INVALID\n",
            STATE + "BootNext: 0005\nBootNext: 0006\n",
            STATE + "BootNext:0005\n",
        )
        for state in malformed:
            with self.subTest(state=state):
                for result in self.check(state):
                    self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
