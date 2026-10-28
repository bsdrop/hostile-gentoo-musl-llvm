"""Physical UKI signing must use reviewed hardware and a separate db identity."""

import hashlib
import os
import ssl
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/build-exported-uki.sh"
MODULES = ROOT / "config/hardware/physical-amd-r8169-modules.allow"
HOST_CONFIG = ROOT / "artifacts/kernel-configs/physical-amd-pamd4-hostonly.config"
GUEST_CONFIG = ROOT / "artifacts/kernel-configs/physical-amd-pamd4.config"
LUKS_UUID = "506514ef-8692-449b-9ee6-6d6114f2160e"
ROOT_UUID = "7562d444-b585-4afb-9228-09dfa5e1965f"


class PhysicalUkiBuilderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.base = Path(cls.temp.name)
        cls.state = cls.base / "state"
        cls.key_dir = cls.state / "physical-signer"
        cls.key_dir.mkdir(parents=True, mode=0o700)
        subprocess.run(("openssl", "req", "-x509", "-newkey", "ec",
                        "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
                        "-keyout", str(cls.key_dir / "db.key"),
                        "-out", str(cls.key_dir / "db.crt"), "-days", "1",
                        "-subj", "/CN=synthetic-physical-db"), check=True,
                       capture_output=True)
        cls.pin = hashlib.sha256(ssl.PEM_cert_to_DER_cert(
            (cls.key_dir / "db.crt").read_text())).hexdigest()
        cls.copied_vm = cls.state / "copied-vm-key"
        cls.copied_vm.mkdir(mode=0o700)
        subprocess.run(("openssl", "req", "-x509", "-newkey", "ec",
                        "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
                        "-keyout", str(cls.copied_vm / "db.key"),
                        "-out", str(cls.copied_vm / "db.crt"), "-days", "1",
                        "-subj", "/CN=Hostile Gentoo VM image signing 2026"),
                       check=True, capture_output=True)
        cls.vm_pin = hashlib.sha256(ssl.PEM_cert_to_DER_cert(
            (cls.copied_vm / "db.crt").read_text())).hexdigest()

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        self.work = tempfile.TemporaryDirectory(dir=self.base)
        self.directory = Path(self.work.name)
        self.export = self.directory / "export"
        self.export.mkdir(mode=0o700)
        self.output = self.directory / "physical.efi"
        cmdline = (ROOT / "config/secure-boot.cmdline.template").read_text()
        cmdline = cmdline.replace("__LUKS_UUID__", LUKS_UUID).replace(
            "__ROOT_UUID__", ROOT_UUID)
        contents = {"kernel": b"synthetic kernel\n", "initramfs.img": b"synthetic initrd\n",
                    "boot.cmdline": cmdline.encode(), "os-release": b"ID=synthetic\n",
                    "uname": b"7.3.0-synthetic-strict\n"}
        for name, content in contents.items():
            path = self.export / name
            path.write_bytes(content)
            path.chmod(0o600)
        self.use_config(HOST_CONFIG)

    def tearDown(self):
        self.work.cleanup()

    def use_config(self, config):
        destination = self.export / "kernel.config"
        source = Path(config).read_text()
        self.assertIn("CONFIG_MODULE_FORCE_UNLOAD=y", source)
        destination.write_text(source.replace(
            "CONFIG_MODULE_FORCE_UNLOAD=y",
            "# CONFIG_MODULE_FORCE_UNLOAD is not set"))
        destination.chmod(0o600)
        with (self.export / "SHA256SUMS").open("w") as manifest:
            for name in ("kernel", "kernel.config", "initramfs.img",
                         "boot.cmdline", "os-release", "uname"):
                digest = hashlib.sha256((self.export / name).read_bytes()).hexdigest()
                manifest.write(f"{digest}  {name}\n")
        (self.export / "SHA256SUMS").chmod(0o600)

    def run_builder(self, *, key_dir=None, pin=None, kernel_pin="auto",
                    initrd_pin="auto", luks_uuid=LUKS_UUID, root_uuid=ROOT_UUID,
                    extra=()):
        env = os.environ.copy()
        env["XDG_STATE_HOME"] = str(self.state)
        env["GENTOO_KEY_DIR"] = str(key_dir or self.key_dir)
        if initrd_pin == "auto":
            initrd_pin = hashlib.sha256((self.export / "initramfs.img").read_bytes()).hexdigest()
        if kernel_pin == "auto":
            kernel_pin = hashlib.sha256((self.export / "kernel").read_bytes()).hexdigest()
        command = ("bash", str(SCRIPT), "--export-dir", str(self.export),
                   "--output", str(self.output), "--physical-profile",
                   "--storage", "nvme", "--input", "usb", "--gpu", "amd",
                   "--network-driver", "CONFIG_R8169",
                   "--only-net-vendor", "CONFIG_NET_VENDOR_REALTEK",
                   "--module-allowlist", str(MODULES),
                   "--host-kvm", "amd", "--require-nft-nat",
                   "--db-cert-der-sha256", pin or self.pin,
                   *(("--luks-uuid", luks_uuid) if luks_uuid else ()),
                   *(("--root-uuid", root_uuid) if root_uuid else ()),
                   *(("--kernel-sha256", kernel_pin) if kernel_pin else ()),
                   *(("--initrd-sha256", initrd_pin) if initrd_pin else ()), *extra)
        return subprocess.run(command, env=env, capture_output=True, text=True)

    def test_physical_config_reaches_binary_binding_gate(self):
        result = self.run_builder()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Physical kernel candidate config passed", result.stdout)
        self.assertIn("bzImage verification failed", result.stderr)
        self.assertFalse(self.output.exists())

    def test_vm_drivers_are_rejected_before_signing(self):
        self.use_config(GUEST_CONFIG)
        result = self.run_builder()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("CONFIG_VIRTIO", result.stdout)
        self.assertFalse(self.output.exists())

    def test_watchdog_profile_rejects_unsigned_legacy_kernel_before_signing(self):
        result = self.run_builder(extra=("--watchdog-driver", "amd-sp5100"))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("CONFIG_WATCHDOG_CORE: watchdog profile needs built-in y",
                      result.stdout)
        self.assertIn("CONFIG_SP5100_TCO: watchdog profile needs built-in y",
                      result.stdout)
        self.assertNotIn("bzImage verification failed", result.stderr)
        self.assertFalse(self.output.exists())

    def test_watchdog_b_trial_requires_fixed_release_pins_before_signing(self):
        profile = ("--physical-watchdog-b-trial", "--verity-manifest", "/missing",
                   "--verity-manifest-sha256", "0" * 64, "--verity-slot", "B",
                   "--verity-image-uuid", "dab50f26-7014-4a96-8ae2-310b0552af8e",
                   "--watchdog-driver", "qemu-i6300esb")
        result = self.run_builder(extra=profile)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("reviewed QEMU driver, manifest, kernel and service initrd pins",
                      result.stderr)
        self.assertFalse(self.output.exists())
        result = self.run_builder(extra=("--physical-forceoff-b-trial", *profile))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("profiles are exclusive", result.stderr)
        self.assertFalse(self.output.exists())

    def test_vm_key_dir_and_wrong_db_pin_are_rejected(self):
        vm_dir = self.state / "gentooshit-secureboot"
        vm_dir.mkdir(mode=0o700)
        result = self.run_builder(key_dir=vm_dir)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("VM test identity", result.stderr)
        result = self.run_builder(key_dir=self.copied_vm, pin=self.vm_pin)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("copied VM test certificate", result.stderr)
        result = self.run_builder(pin="0" * 64)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("independent DER SHA-256 pin", result.stderr)
        self.assertFalse(self.output.exists())

    def test_missing_or_malformed_independent_initrd_pin_is_rejected(self):
        for pin in (None, "0" * 63, "A" * 64):
            with self.subTest(pin=pin):
                result = self.run_builder(initrd_pin=pin)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("kernel and initrd SHA-256 pins", result.stderr)
                self.assertFalse(self.output.exists())

    def test_missing_or_wrong_independent_kernel_pin_is_rejected(self):
        for pin in (None, "0" * 64, "A" * 64):
            with self.subTest(pin=pin):
                result = self.run_builder(kernel_pin=pin)
                self.assertNotEqual(result.returncode, 0)
                if pin == "0" * 64:
                    self.assertIn("Physical kernel differs", result.stderr)
                else:
                    self.assertIn("kernel and initrd SHA-256 pins",
                                  result.stderr)
                self.assertFalse(self.output.exists())

    def test_physical_signing_requires_independent_storage_identities(self):
        cases = ((None, ROOT_UUID), (LUKS_UUID, None),
                 ("A" + LUKS_UUID[1:], ROOT_UUID),
                 (ROOT_UUID, ROOT_UUID),
                 ("00000000-0000-0000-0000-000000000000", ROOT_UUID))
        for luks_uuid, root_uuid in cases:
            with self.subTest(luks_uuid=luks_uuid, root_uuid=root_uuid):
                result = self.run_builder(luks_uuid=luks_uuid, root_uuid=root_uuid)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("independent LUKS/root UUIDs", result.stderr)
                self.assertFalse(self.output.exists())

    def test_different_storage_identities_fail_before_kernel_binding(self):
        other = "44e1c7df-4f1b-43ca-b385-8d42f3c76e00"
        for identities in ({"root_uuid": other}, {"luks_uuid": other}):
            with self.subTest(identities=identities):
                result = self.run_builder(**identities)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("different LUKS or root UUIDs", result.stderr)
                self.assertNotIn("bzImage verification failed", result.stderr)
                self.assertFalse(self.output.exists())

    def test_rehashed_export_cannot_redirect_the_signed_root(self):
        cmdline = self.export / "boot.cmdline"
        changed = cmdline.read_text().replace(
            ROOT_UUID, "44e1c7df-4f1b-43ca-b385-8d42f3c76e00")
        cmdline.write_text(changed)
        cmdline.chmod(0o600)
        self.use_config(HOST_CONFIG)
        result = self.run_builder()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("different LUKS or root UUIDs", result.stderr)
        self.assertFalse(self.output.exists())

    def test_physical_profile_refuses_rescue_shell(self):
        result = self.run_builder(extra=("--rescue-pre-mount",))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("rescue mode is separate", result.stderr)
        self.assertFalse(self.output.exists())

    def test_physical_profile_refuses_verified_root_trial(self):
        for flag in ("--verified-root-trial", "--verified-root-service-trial",
                     "--verified-root-service-v2-trial"):
            with self.subTest(flag=flag):
                result = self.run_builder(extra=("--root-fs", "btrfs", "--root-subvol",
                                                 "@restored", flag))
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("verified-root trial is VM-only", result.stderr)
                self.assertFalse(self.output.exists())

    def test_physical_service_signing_requires_full_host_audit_inputs(self):
        profile = ("--physical-verity-service-trial", "--verity-manifest", "/missing",
                   "--verity-manifest-sha256", "a" * 64, "--verity-slot", "B",
                   "--verity-image-uuid", "497928fe-b2c8-4dbf-92de-a698ecdc6e66")
        complete = ("--physical-audit-bundle", "/missing/bundle",
                    "--audit-fuse2fs", "/missing/fuse2fs",
                    "--audit-fsverity", "/missing/fsverity",
                    "--audit-fsverity-library", "/missing/libfsverity.so")
        for count in range(0, len(complete), 2):
            with self.subTest(count=count):
                result = self.run_builder(extra=(*profile, *complete[:count]))
                self.assertEqual(result.returncode, 2)
                self.assertIn("Physical service signing requires the complete sealed host root audit",
                              result.stderr)
                self.assertFalse(self.output.exists())

    def test_physical_service_a_cannot_borrow_b_signing_profile(self):
        result = self.run_builder(extra=(
            "--physical-verity-service-trial", "--verity-manifest", "/missing",
            "--verity-manifest-sha256", "a" * 64, "--verity-slot", "A",
            "--verity-image-uuid", "497928fe-b2c8-4dbf-92de-a698ecdc6e66",
            "--physical-audit-bundle", "/missing/bundle",
            "--audit-fuse2fs", "/missing/fuse2fs",
            "--audit-fsverity", "/missing/fsverity",
            "--audit-fsverity-library", "/missing/libfsverity.so"))
        self.assertEqual(result.returncode, 2)
        self.assertIn("fixed to the reviewed B slot", result.stderr)
        self.assertFalse(self.output.exists())

    def test_forceoff_b_requires_its_manifest_and_complete_host_audit(self):
        profile = ("--physical-forceoff-b-trial", "--verity-manifest", "/missing",
                   "--verity-manifest-sha256",
                   "586b20801493c61818184c535f21f03184feed33751051e0b0060d76d12ce240",
                   "--verity-slot", "B", "--verity-image-uuid",
                   "dab50f26-7014-4a96-8ae2-310b0552af8e")
        old = list(profile)
        old[4] = "d4073344b6484f97e96b9c14cf2d88d03e42aa986d0f8eeba7fa8e0489af7df3"
        result = self.run_builder(extra=old)
        self.assertEqual(result.returncode, 2)
        self.assertIn("independently reviewed new manifest", result.stderr)
        self.assertFalse(self.output.exists())
        result = self.run_builder(extra=profile)
        self.assertEqual(result.returncode, 2)
        self.assertIn("complete sealed host root audit", result.stderr)
        self.assertFalse(self.output.exists())

    def test_a_bootstrap_requires_own_manifest_and_sealed_a_audit(self):
        profile = ("--physical-verity-service-a-bootstrap", "--verity-manifest", "/missing",
                   "--verity-manifest-sha256",
                   "ba5145e7b5d3a23897a998aabdae3fd21ac6969dac6a3715029bcb9e010912b3",
                   "--verity-slot", "A", "--verity-image-uuid",
                   "dab50f26-7014-4a96-8ae2-310b0552af8e")
        result = self.run_builder(extra=profile)
        self.assertEqual(result.returncode, 2)
        self.assertIn("sealed identical-content host audit", result.stderr)
        self.assertFalse(self.output.exists())
        result = self.run_builder(extra=(*profile, "--physical-audit-bundle", "/missing/b"))
        self.assertEqual(result.returncode, 2)
        self.assertIn("sealed identical-content host audit", result.stderr)
        self.assertFalse(self.output.exists())
        changed = list(profile)
        changed[4] = "0" * 64
        result = self.run_builder(extra=changed)
        self.assertEqual(result.returncode, 2)
        self.assertIn("independently reviewed A manifest", result.stderr)
        self.assertFalse(self.output.exists())

    def test_forceoff_a_bootstrap_requires_new_manifest_and_a_audit(self):
        profile = ("--physical-forceoff-a-bootstrap", "--verity-manifest", "/missing",
                   "--verity-manifest-sha256",
                   "8bebe206b93fa50d011fb718daf29afc887dcf580fd31463aa8850b866941d28",
                   "--verity-slot", "A", "--verity-image-uuid",
                   "dab50f26-7014-4a96-8ae2-310b0552af8e")
        result = self.run_builder(extra=profile)
        self.assertEqual(result.returncode, 2)
        self.assertIn("sealed identical-content host audit", result.stderr)
        self.assertFalse(self.output.exists())
        old = list(profile)
        old[4] = "ba5145e7b5d3a23897a998aabdae3fd21ac6969dac6a3715029bcb9e010912b3"
        result = self.run_builder(extra=old)
        self.assertEqual(result.returncode, 2)
        self.assertIn("independently reviewed A manifest", result.stderr)
        self.assertFalse(self.output.exists())

    def test_physical_audit_inputs_are_rejected_without_service_profile(self):
        result = self.run_builder(extra=("--physical-audit-bundle", "/missing/bundle"))
        self.assertEqual(result.returncode, 2)
        self.assertIn("only to a reviewed VM or physical service trial", result.stderr)
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
