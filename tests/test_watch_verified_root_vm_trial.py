"""A VM watchdog may reset only after its verified B trial times out."""

import contextlib
import importlib.util
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SPEC = importlib.util.spec_from_file_location(
    "watch_verified_root_vm_trial",
    Path(__file__).resolve().parents[1] / "scripts/watch-verified-root-vm-trial.py")
WATCH = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(WATCH)


def state(*, next_boot: str = "", boot: str = "0008", root: str = WATCH.A_HASH):
    return {"BOOT": boot, "ORDER": "0008,0009", "NEXT": next_boot,
            "ROOT": root, "VERITY": "verified", "SELINUX": "Enforcing",
            "SecureBoot": "1", "SetupMode": "0"}


class FakeQMP:
    instances = []

    def __init__(self, *_args):
        self.resets = 0
        self.closed = False
        self.instances.append(self)

    def reset_once(self):
        self.resets += 1

    def close(self):
        self.closed = True


class WatchTests(unittest.TestCase):
    def test_probe_parser_rejects_duplicate_and_malformed_state(self):
        encoded = "\n".join(f"{key}={value}" for key, value in state().items()) + "\n"
        self.assertTrue(WATCH.valid_state(WATCH.parse_state(encoded),
                                          "0008", WATCH.A_HASH, "0008"))
        for output in (encoded + "BOOT=0009\n",
                       encoded.replace("BOOT=0008", "BOOT=bad"),
                       encoded.replace("SELINUX=Enforcing\n", "")):
            with self.subTest(output=output), self.assertRaises(WATCH.TrialError):
                WATCH.parse_state(output)

    def run_main(self, first, second=None):
        FakeQMP.instances.clear()
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            runtime = base / "runtime"
            runtime.mkdir()
            disk, esp = base / "disk.raw", base / "esp.raw"
            disk.write_bytes(b"d")
            esp.write_bytes(b"e")
            argv = ["watch", "--runtime", str(runtime), "--qemu-pid", "1234",
                    "--disk", str(disk), "--esp", str(esp), "--ssh-port", "2249",
                    "--ssh-key", str(base / "ssh-key"),
                    "--luks-key-file", str(base / "luks-key")]
            output = io.StringIO()
            waits = [first] if second is None else [first, second]
            with patch.object(WATCH.sys, "argv", argv), \
                    patch.object(WATCH, "private_path"), \
                    patch.object(WATCH, "QMP", FakeQMP), \
                    patch.object(WATCH, "probe", side_effect=[state(), state(next_boot="0009")]), \
                    patch.object(WATCH, "guest_command", return_value=""), \
                    patch.object(WATCH, "unlock") as unlock, \
                    patch.object(WATCH, "wait_boot", side_effect=waits), \
                    contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
                status = WATCH.main()
            return status, output.getvalue(), FakeQMP.instances[0], unlock.call_count

    def test_healthy_b_never_resets(self):
        status, output, qmp, unlocks = self.run_main("trial")
        self.assertEqual(status, 0)
        self.assertIn('"qmp_resets": 0', output)
        self.assertEqual((qmp.resets, unlocks, qmp.closed), (0, 1, True))

    def test_stalled_b_resets_exactly_once_and_requires_a(self):
        status, output, qmp, unlocks = self.run_main(None, "fallback")
        self.assertEqual(status, 0)
        self.assertIn('"result": "automatic-fallback"', output)
        self.assertEqual((qmp.resets, unlocks, qmp.closed), (1, 2, True))
        status, _, qmp, _ = self.run_main(None, "trial")
        self.assertEqual(status, 1)
        self.assertEqual(qmp.resets, 1)


if __name__ == "__main__":
    unittest.main()
