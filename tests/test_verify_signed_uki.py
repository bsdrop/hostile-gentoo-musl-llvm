"""The postcopy UKI gate must reject boot-policy bypasses and split identities."""

import importlib.util
import hashlib
import ssl
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "verify_signed_uki", ROOT / "scripts/verify-signed-uki.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
LUKS = "506514ef-8692-449b-9ee6-6d6114f2160e"
ROOT_UUID = "7562d444-b585-4afb-9228-09dfa5e1965f"


class SignedUkiPolicyTests(unittest.TestCase):
    def setUp(self):
        template = (ROOT / "config/secure-boot.cmdline.template").read_text()
        self.cmdline = template.replace("__LUKS_UUID__", LUKS).replace(
            "__ROOT_UUID__", ROOT_UUID)

    def test_malformed_independent_initrd_pin_fails_before_external_tools(self):
        args = SimpleNamespace(cert_sha256="1" * 64, uki_sha256="2" * 64,
                               cert_der_sha256=None, initrd_sha256="A" * 64)
        with self.assertRaisesRegex(MODULE.UkiError, "independent initrd pin"):
            MODULE.verify(args)

    def test_malformed_independent_kernel_pin_fails_before_external_tools(self):
        args = SimpleNamespace(cert_sha256="1" * 64, uki_sha256="2" * 64,
                               cert_der_sha256=None, kernel_sha256="A" * 64,
                               initrd_sha256=None)
        with self.assertRaisesRegex(MODULE.UkiError, "independent kernel pin"):
            MODULE.verify(args)

    def test_reviewed_ext4_and_btrfs_templates_pass(self):
        MODULE.check_cmdline(self.cmdline.encode(), LUKS, ROOT_UUID, "ext4", None)
        btrfs = (ROOT / "config/secure-boot-btrfs.cmdline.template").read_text()
        btrfs = btrfs.replace("__LUKS_UUID__", LUKS).replace(
            "__ROOT_UUID__", ROOT_UUID)
        MODULE.check_cmdline(btrfs.encode(), LUKS, ROOT_UUID, "btrfs", "@")
        MODULE.check_cmdline(btrfs.replace("subvol=@", "subvol=@B").encode(),
                             LUKS, ROOT_UUID, "btrfs", "@B")

    def test_verified_root_trial_cannot_fall_back_to_writable_btrfs(self):
        trial = (ROOT / "config/verified-root/full-v1.cmdline.template").read_text()
        trial = trial.replace("__LUKS_UUID__", LUKS).replace("__ROOT_UUID__", ROOT_UUID)
        MODULE.check_cmdline(trial.encode(), LUKS, ROOT_UUID, "btrfs", "@restored", True)
        for unsafe in (trial.replace("rootfstype=ext4", "rootfstype=btrfs"),
                       trial.replace("rootflags=noload", "rootflags=subvol=@restored")):
            with self.subTest(unsafe=unsafe[-110:]), self.assertRaises(MODULE.UkiError):
                MODULE.check_cmdline(unsafe.encode(), LUKS, ROOT_UUID,
                                     "btrfs", "@restored", True)

    def test_physical_verity_probe_uses_exact_fail_closed_template(self):
        trial = (ROOT / "config/verified-root/full-v1.cmdline.template").read_text()
        trial = trial.replace("__LUKS_UUID__", LUKS).replace("__ROOT_UUID__", ROOT_UUID)
        MODULE.check_cmdline(trial.encode(), LUKS, ROOT_UUID, "ext4", None,
                             physical_verity_probe=True)
        MODULE.check_cmdline(trial.encode(), LUKS, ROOT_UUID, "ext4", None,
                             physical_verity_service_trial=True)
        MODULE.check_cmdline(trial.encode(), LUKS, ROOT_UUID, "ext4", None,
                             physical_verity_a_bootstrap=True)
        for changed in (trial.replace("rootflags=noload", "rootflags=ro"),
                        trial.replace("debugfs=off", "debugfs=on")):
            with self.subTest(changed=changed[-70:]), self.assertRaises(MODULE.UkiError):
                MODULE.check_cmdline(changed.encode(), LUKS, ROOT_UUID, "ext4", None,
                                     physical_verity_probe=True)

    def test_a_postcopy_profile_requires_fixed_manifest_before_external_tools(self):
        args = SimpleNamespace(cert_sha256="1" * 64, uki_sha256="2" * 64,
                               cert_der_sha256="3" * 64, kernel_sha256="4" * 64,
                               initrd_sha256="5" * 64,
                               physical_verity_service_a_bootstrap=True,
                               verity_manifest=Path("/missing"),
                               verity_manifest_sha256="0" * 64,
                               verity_slot="A", verity_image_uuid=ROOT_UUID)
        with self.assertRaisesRegex(MODULE.UkiError, "independent A slot and manifest pin"):
            MODULE.verify(args)

    def test_forceoff_postcopy_profiles_bind_distinct_manifest_pins(self):
        cases = (
            ("physical_forceoff_a_bootstrap", "A", MODULE.FORCEOFF_A_MANIFEST_SHA256,
             MODULE.ORIGINAL_A_MANIFEST_SHA256, "independent A slot and manifest pin"),
            ("physical_forceoff_b_trial", "B", MODULE.FORCEOFF_B_MANIFEST_SHA256,
             MODULE.FORCEOFF_A_MANIFEST_SHA256, "independent B slot and manifest pin"),
            ("physical_watchdog_b_trial", "B", MODULE.WATCHDOG_B_MANIFEST_SHA256,
             MODULE.FORCEOFF_B_MANIFEST_SHA256, "independent B slot, manifest, kernel and initrd pins"),
        )
        with tempfile.TemporaryDirectory() as temporary:
            missing = Path(temporary) / "unsigned.efi"
            for flag, slot, good_pin, wrong_pin, error in cases:
                args = SimpleNamespace(
                    cert_sha256="1" * 64, uki_sha256="2" * 64,
                    cert_der_sha256="3" * 64, kernel_sha256="4" * 64,
                    initrd_sha256="5" * 64,
                    verity_manifest=Path(temporary) / "missing.manifest",
                    verity_manifest_sha256=wrong_pin, verity_slot=slot,
                    verity_image_uuid=ROOT_UUID,
                    uki=missing, cert=missing, kernel=missing, config=missing,
                    initrd=missing, cmdline=missing, os_release=missing,
                    uname_file=missing, **{flag: True})
                if flag == "physical_watchdog_b_trial":
                    args.kernel_sha256 = "84f6087f33bf11513c36f4a4bc4606f51dceee168d181b91c3f9f69239c24487"
                    args.initrd_sha256 = "3ee101dc46787d45e297414fd2eb30bb6b5866d08f211aa49ed0bcc0050286f9"
                with self.subTest(flag=flag, case="wrong pin"), self.assertRaisesRegex(
                        MODULE.UkiError, error):
                    MODULE.verify(args)
                args.verity_manifest_sha256 = good_pin
                if flag == "physical_watchdog_b_trial":
                    args.kernel_sha256 = "4" * 64
                    with self.subTest(flag=flag, case="wrong kernel"), self.assertRaisesRegex(
                            MODULE.UkiError, error):
                        MODULE.verify(args)
                    args.kernel_sha256 = "84f6087f33bf11513c36f4a4bc4606f51dceee168d181b91c3f9f69239c24487"
                with self.subTest(flag=flag, case="correct pin"), mock.patch.object(
                        MODULE.shutil, "which", return_value="/mock/sbverify"), self.assertRaises(
                        FileNotFoundError):
                    MODULE.verify(args)

    def test_recovery_or_selinux_bypass_is_rejected(self):
        for suffix in (" rw", " rd.break=pre-mount", " enforcing=00",
                       " selinux=0", " init=/bin/sh"):
            with self.subTest(suffix=suffix), self.assertRaisesRegex(
                    MODULE.UkiError, "recovery, write or SELinux bypass"):
                MODULE.check_cmdline((self.cmdline.rstrip("\n") + suffix + "\n").encode(),
                                     LUKS, ROOT_UUID, "ext4", None)

    def test_duplicate_or_split_boot_identity_is_rejected(self):
        cases = (
            (self.cmdline.rstrip("\n") + f" root=UUID={ROOT_UUID}\n", "root count"),
            (self.cmdline.replace(f"rd.luks.name={LUKS}=cryptroot",
                                  f"rd.luks.name={ROOT_UUID}=cryptroot"), "LUKS identity"),
            (self.cmdline.replace("lockdown=confidentiality", "lockdown=none"),
             "lockdown=confidentiality"),
        )
        for changed, error in cases:
            with self.subTest(error=error), self.assertRaisesRegex(MODULE.UkiError, error):
                MODULE.check_cmdline(changed.encode(), LUKS, ROOT_UUID, "ext4", None)

    def test_hidden_nul_or_extra_line_is_rejected(self):
        for data in (self.cmdline.encode() + b"rw\n",
                     self.cmdline.encode().replace(b" ro\n", b" ro\0\n")):
            with self.subTest(data=data[-12:]), self.assertRaisesRegex(
                    MODULE.UkiError, "one LF-terminated line"):
                MODULE.check_cmdline(data, LUKS, ROOT_UUID, "ext4", None)

    def test_target_uuid_and_subvolume_must_match(self):
        with self.assertRaisesRegex(MODULE.UkiError, "root UUID differs"):
            MODULE.check_cmdline(self.cmdline.encode(), LUKS, LUKS, "ext4", None)
        btrfs = (ROOT / "config/secure-boot-btrfs.cmdline.template").read_text()
        btrfs = btrfs.replace("__LUKS_UUID__", LUKS).replace(
            "__ROOT_UUID__", ROOT_UUID)
        with self.assertRaisesRegex(MODULE.UkiError, "root subvolume differs"):
            MODULE.check_cmdline(btrfs.encode(), LUKS, ROOT_UUID, "btrfs", "@B")

    def test_one_db_certificate_binds_pem_and_der_identities(self):
        with tempfile.TemporaryDirectory() as temporary:
            key = Path(temporary) / "db.key"
            cert = Path(temporary) / "db.crt"
            subprocess.run(("openssl", "req", "-x509", "-newkey", "ec",
                            "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
                            "-keyout", str(key), "-out", str(cert), "-days", "1",
                            "-subj", "/CN=reviewed-db"), check=True, capture_output=True)
            pem = cert.read_bytes()
            expected = hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem.decode())).hexdigest()
            self.assertEqual(MODULE.cert_der_sha256(pem), expected)
            for changed in (pem + pem, pem + b"unreviewed trailer\n", b"not a PEM cert\n"):
                with self.subTest(changed=changed[-30:]), self.assertRaisesRegex(
                        MODULE.UkiError, "one PEM X.509 certificate"):
                    MODULE.cert_der_sha256(changed)


if __name__ == "__main__":
    unittest.main()
