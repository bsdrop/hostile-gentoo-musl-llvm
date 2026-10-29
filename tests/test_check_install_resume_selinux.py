"""The initial installer must not resume over a transitioned SELinux root."""

import subprocess
import tempfile
import unittest
from pathlib import Path


GATE = Path(__file__).resolve().parent.parent / "scripts/check-install-resume-selinux.sh"


class InstallResumeSelinuxTests(unittest.TestCase):
    def check_state(self, content: str | None, *, marker: bool = True,
                    marker_mode: int = 0o600,
                    marker_text: str = "initial-install-v1\n") -> subprocess.CompletedProcess[str]:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "etc").mkdir()
            progress = root / "var/lib/gentooshit-install"
            progress.mkdir(parents=True)
            progress.chmod(0o700)
            if marker:
                receipt = progress / "initial-install-in-progress"
                receipt.write_text(marker_text)
                receipt.chmod(marker_mode)
            config = root / "etc/selinux/config"
            if content is not None:
                config.parent.mkdir(parents=True)
                config.write_text(content)
            result = subprocess.run(
                ["bash", str(GATE), "--root", str(root)], capture_output=True,
                text=True, timeout=5,
            )
            if content is not None:
                self.assertEqual(config.read_text(), content)
            return result

    def test_incomplete_initial_install_states_can_resume(self):
        for content in (None, "SELINUX=disabled\nSELINUXTYPE=targeted\n",
                        "# first boot pending\nSELINUX=permissive\nSELINUXTYPE=targeted\n",
                        "SELINUX=permissive\n"):
            with self.subTest(content=content):
                result = self.check_state(content)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_transitioned_or_ambiguous_states_are_rejected(self):
        for content in ("SELINUX=permissive\nSELINUXTYPE=strict\n",
                        "SELINUX=enforcing\nSELINUXTYPE=targeted\n",
                        "SELINUX=enforcing\nSELINUXTYPE=strict\n",
                        "SELINUX=permissive\nSELINUXTYPE=mls\n",
                        "SELINUX=permissive\nSELINUX=enforcing\n",
                        "SELINUX=unset\nSELINUXTYPE=targeted\n",
                        "SELINUXTYPE=\n"):
            with self.subTest(content=content):
                result = self.check_state(content)
                self.assertNotEqual(result.returncode, 0)

    def test_completed_initial_install_without_marker_cannot_resume(self):
        result = self.check_state("SELINUX=permissive\nSELINUXTYPE=targeted\n",
                                  marker=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("initial-install-in-progress marker", result.stderr)

    def test_writable_marker_cannot_authorize_resume(self):
        result = self.check_state("SELINUX=permissive\nSELINUXTYPE=targeted\n",
                                  marker_mode=0o666)
        self.assertNotEqual(result.returncode, 0)

    def test_wrong_marker_cannot_authorize_resume(self):
        result = self.check_state("SELINUX=permissive\nSELINUXTYPE=targeted\n",
                                  marker_text="initial-install-v2\n")
        self.assertNotEqual(result.returncode, 0)

    def test_linked_config_or_parent_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "etc/selinux").mkdir(parents=True)
            (root / "real-config").write_text("SELINUX=permissive\n")
            (root / "etc/selinux/config").symlink_to(root / "real-config")
            result = subprocess.run(["bash", str(GATE), "--root", str(root)],
                                    capture_output=True, text=True, timeout=5)
            self.assertNotEqual(result.returncode, 0)
            (root / "etc/selinux/config").unlink()
            (root / "etc/selinux").rmdir()
            (root / "etc/selinux").symlink_to(root)
            result = subprocess.run(["bash", str(GATE), "--root", str(root)],
                                    capture_output=True, text=True, timeout=5)
            self.assertNotEqual(result.returncode, 0)

    def test_non_install_root_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(["bash", str(GATE), "--root", directory],
                                    capture_output=True, text=True, timeout=5)
            self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
