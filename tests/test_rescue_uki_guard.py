"""Keep the normal UKI signer closed to recovery-shell command lines."""

import subprocess
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parent.parent / "scripts/build-uki.sh"


class RescueUkiGuardTests(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.root = Path(self.work.name)
        for name in ("kernel", "initrd", "os-release"):
            (self.root / name).write_bytes(b"nonempty\n")

    def sign_attempt(self, command_line, *extra):
        (self.root / "cmdline").write_text(command_line + "\n")
        result = subprocess.run(
            [str(SCRIPT), "--kernel", str(self.root / "kernel"),
             "--initrd", str(self.root / "initrd"),
             "--cmdline", str(self.root / "cmdline"),
             "--os-release", str(self.root / "os-release"),
             "--uname", "7.3.0-gentoo-strict",
             "--output", str(self.root / "signed.efi"), *extra],
            capture_output=True, text=True,
        )
        self.assertFalse((self.root / "signed.efi").exists())
        self.assertNotEqual(result.returncode, 0)
        return result.stderr

    def test_normal_signer_rejects_recovery_break(self):
        error = self.sign_attempt("root=UUID=example rd.break=pre-mount")
        self.assertIn("Normal UKIs must not contain rd.break", error)

    def test_recovery_signer_rejects_other_break_stage(self):
        error = self.sign_attempt("root=UUID=example rd.break=pre-trigger",
                                  "--rescue-pre-mount")
        self.assertIn("requires exactly one trailing rd.break=pre-mount", error)

    def test_recovery_signer_rejects_selinux_bypass(self):
        error = self.sign_attempt("selinux=0 rd.break=pre-mount", "--rescue-pre-mount")
        self.assertIn("Refusing a UKI with an obvious SELinux/init bypass", error)


if __name__ == "__main__":
    unittest.main()
