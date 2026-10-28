"""A QMP reset counts only when preceded by one watchdog expiry."""

import importlib.util
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/observe-watchdog-reset-vm.py"
SPEC = importlib.util.spec_from_file_location("observe_watchdog_reset_vm", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class FakeQMP:
    def __init__(self, *messages):
        self.messages = iter(messages)

    def receive(self, _deadline):
        try:
            return next(self.messages)
        except StopIteration:
            raise TimeoutError("synthetic deadline") from None


class WatchdogEventTest(unittest.TestCase):
    def test_one_watchdog_reset_with_benign_events(self):
        events = MODULE.observe(FakeQMP(
            {"event": "RTC_CHANGE"},
            {"event": "WATCHDOG", "data": {"action": "reset"}},
            {"event": "RESET", "data": {"guest": False}},
            {"event": "RESUME"},
        ), 20, 5)
        self.assertEqual(events, [{"event": "WATCHDOG", "action": "reset"},
                                  {"event": "RESET"}])

    def test_qmp_reset_without_watchdog_is_rejected(self):
        with self.assertRaisesRegex(MODULE.TrialError, "lacks one preceding"):
            MODULE.observe(FakeQMP({"event": "RESET"}), 20, 5)

    def test_wrong_watchdog_action_or_second_reset_is_rejected(self):
        with self.assertRaisesRegex(MODULE.TrialError, "unexpected watchdog action"):
            MODULE.observe(FakeQMP(
                {"event": "WATCHDOG", "data": {"action": "pause"}}), 20, 5)
        with self.assertRaisesRegex(MODULE.TrialError, "lacks one preceding"):
            MODULE.observe(FakeQMP(
                {"event": "WATCHDOG", "data": {"action": "reset"}},
                {"event": "RESET"}, {"event": "RESET"}), 20, 5)

    def test_guest_shutdown_and_missing_expiry_are_rejected(self):
        with self.assertRaisesRegex(MODULE.TrialError, "SHUTDOWN"):
            MODULE.observe(FakeQMP({"event": "SHUTDOWN"}), 20, 5)
        with self.assertRaises(TimeoutError):
            MODULE.observe(FakeQMP(), 20, 5)

    def test_block_selection_is_explicit_and_absolute(self):
        name, image_format, path = MODULE.parse_block("rootdisk=raw:/tmp/root.raw")
        self.assertEqual((name, image_format, path),
                         ("rootdisk", "raw", Path("/tmp/root.raw")))
        for bad in ("rootdisk=raw:relative.raw", "rootdisk=/tmp/root.raw",
                    "rootdisk=qcow2:", "bad/name=raw:/tmp/root.raw"):
            with self.subTest(bad=bad), self.assertRaises(MODULE.TrialError):
                MODULE.parse_block(bad)


if __name__ == "__main__":
    unittest.main()
