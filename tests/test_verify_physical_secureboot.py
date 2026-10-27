"""Exercise the physical efivarfs gate with synthetic, public-only variables."""

import hashlib
import importlib.util
import struct
import subprocess
import tempfile
import unittest
import uuid
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "verify_physical_secureboot", ROOT / "scripts/verify-physical-secureboot.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class PhysicalSecureBootTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.TemporaryDirectory()
        cls.directory = Path(cls.work.name)
        cls.references = {}
        for name in ("PK", "KEK", "db"):
            key = cls.directory / f"{name}.key"
            cert = cls.directory / f"{name}.crt"
            subprocess.run(("openssl", "req", "-x509", "-newkey", "ec",
                            "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
                            "-keyout", str(key), "-out", str(cert), "-days", "1",
                            "-subj", f"/CN=synthetic-{name}"), check=True,
                           capture_output=True)
            der = MODULE.ssl.PEM_cert_to_DER_cert(cert.read_text())
            cls.references[name] = (cert, hashlib.sha256(der).hexdigest(), der)

    @classmethod
    def tearDownClass(cls):
        cls.work.cleanup()

    def setUp(self):
        self.root = tempfile.TemporaryDirectory()
        self.efivars = Path(self.root.name)
        self.write("SecureBoot", 0x06, b"\x01")
        self.write("SetupMode", 0x06, b"\x00")
        self.write("AuditMode", 0x06, b"\x00")
        for name in ("PK", "KEK", "db"):
            self.write(name, 0x27, self.siglist(self.references[name][2]))

    def tearDown(self):
        self.root.cleanup()

    def write(self, name, attributes, data):
        MODULE.variable_path(self.efivars, name).write_bytes(
            struct.pack("<I", attributes) + data)

    @staticmethod
    def siglist(der):
        owner = uuid.UUID("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee").bytes_le
        size = 16 + len(der)
        return (MODULE.X509.bytes_le + struct.pack("<III", 28 + size, 0, size)
                + owner + der)

    def verify(self, references=None):
        refs = references or {name: (cert, digest)
                              for name, (cert, digest, _) in self.references.items()}
        return MODULE.verify(self.efivars, refs)

    def test_exact_three_anchors_and_active_mode_pass(self):
        self.assertEqual(self.verify()["db"], self.references["db"][1])
        self.write("db", 0x37, self.siglist(self.references["db"][2]))
        self.assertEqual(self.verify()["db"], self.references["db"][1])

    def test_extra_trust_entry_and_second_list_fail(self):
        der = self.references["db"][2]
        sha256_list = (uuid.UUID("c1c41626-504c-4092-aca9-41f936934328").bytes_le
                       + struct.pack("<III", 28 + 48, 0, 48)
                       + uuid.UUID(int=0).bytes_le + hashlib.sha256(der).digest())
        for value in (self.siglist(der) + self.siglist(der),
                      self.siglist(der) + sha256_list,
                      MODULE.X509.bytes_le + struct.pack("<III", 28 + 2 * (16 + len(der)),
                                                         0, 16 + len(der))
                      + (uuid.UUID(int=0).bytes_le + der) * 2):
            with self.subTest(length=len(value)):
                self.write("db", 0x27, value)
                with self.assertRaisesRegex(MODULE.VerificationError, "exactly one"):
                    self.verify()

    def test_wrong_pin_or_substituted_certificate_fails(self):
        refs = {name: (cert, digest) for name, (cert, digest, _) in self.references.items()}
        refs["PK"] = (refs["PK"][0], "0" * 64)
        with self.assertRaisesRegex(MODULE.VerificationError, "reviewed DER"):
            self.verify(refs)
        self.write("PK", 0x27, self.siglist(self.references["KEK"][2]))
        with self.assertRaisesRegex(MODULE.VerificationError, "enrolled certificate differs"):
            self.verify()

    def test_secure_boot_setup_audit_and_attributes_fail_closed(self):
        cases = (("SecureBoot", 0x06, b"\x00"),
                 ("SecureBoot", 0x07, b"\x01"),
                 ("SetupMode", 0x06, b"\x01"),
                 ("AuditMode", 0x06, b"\x01"),
                 ("KEK", 0x07, self.siglist(self.references["KEK"][2])),
                 ("KEK", 0x67, self.siglist(self.references["KEK"][2])),
                 ("KEK", 0xa7, self.siglist(self.references["KEK"][2])))
        for name, attrs, value in cases:
            with self.subTest(name=name):
                original = MODULE.variable_path(self.efivars, name).read_bytes()
                self.write(name, attrs, value)
                with self.assertRaises(MODULE.VerificationError):
                    self.verify()
                MODULE.variable_path(self.efivars, name).write_bytes(original)

    def test_missing_or_truncated_variable_fails(self):
        MODULE.variable_path(self.efivars, "db").unlink()
        with self.assertRaisesRegex(MODULE.VerificationError, "db: UEFI variable is missing"):
            self.verify()
        self.write("db", 0x27, b"\x00")
        with self.assertRaisesRegex(MODULE.VerificationError, "truncated"):
            self.verify()


if __name__ == "__main__":
    unittest.main()
