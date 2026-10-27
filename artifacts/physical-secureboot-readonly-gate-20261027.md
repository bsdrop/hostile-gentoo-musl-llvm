# Physical Secure Boot variable gate · 2026-10-27

## Scope

Added `scripts/verify-physical-secureboot.py` as a read-only efivarfs check for a later
physical own-key enrollment. It takes independently reviewed DER SHA-256 pins and public
PK, KEK and db certificates. It checks `SecureBoot=1`, `SetupMode=0`, `AuditMode=0` when
present, the permitted UEFI variable attributes, and exactly one X.509 signature containing
the expected DER certificate in each of PK, KEK and db. It reads the variables twice to
detect changes during the check. It does not write firmware variables or inspect private keys.

## Evidence

- A synthetic efivarfs fixture passed with three distinct temporary X.509 certificates.
- The fixture rejected a second X.509 entry, a second X.509 list, an added SHA-256 allowlist,
  a substituted certificate, an incorrect independent digest, disabled Secure Boot,
  Setup/Audit modes, invalid authenticated-variable attributes and missing/truncated db.
- A later read-only format trial exported the actual PK, KEK and db bytes from the preserved
  `OVMF_VARS.preboot-20261026.fd` through `virt-fw-vars --output-json`, then wrote those
  bytes and their returned attributes into temporary efivarfs-shaped files. The verifier
  accepted the original entries and rejected the preserved `vars-extra-db-hash.fd` variant
  with `db: expected exactly one X.509 signature list`. `SecureBoot=1`, `SetupMode=0` and
  `AuditMode=0` were **synthesized** for that format trial: OVMF's preboot file stores
  `SecureBootEnable` and generates the standard runtime variables during boot. This is
  evidence for parsing real OVMF key records, not for live firmware enforcement.
- On the present host, the tool returned exit code 1 with
  `FAIL: SecureBoot: unexpected attributes or value; expected 1`. This host's
  `SecureBoot` value is `0` and `SetupMode` is `1`; PK, KEK and db are absent. This is an
  expected negative result, **not** a physical Gentoo own-key boot.
- `taskset -c 4,5 nice -n 10 python3 -m unittest discover -s tests -v` passed
  85 tests, including the synthetic firmware-variable cases.

The check cannot establish that firmware actually enforced the boot decision or that
the running OS has not spoofed efivarfs. A physical acceptance run still needs real
enrollment, reboot, signed UKI execution, LUKS unlock, and recovery evidence. `dbx`
contains revocations, so it is deliberately outside the exact allowlist comparison.

The parser follows the [UEFI signature-list layout and X.509 type](https://uefi.org/specs/UEFI/2.10/32_Secure_Boot_and_Driver_Signing.html),
the [UEFI Secure Boot variable definitions](https://uefi.org/specs/UEFI/2.10/03_Boot_Manager.html),
the [GetVariable attribute rules](https://uefi.org/specs/UEFI/2.10/08_Services_Runtime_Services.html),
and the [Linux efivarfs attribute prefix](https://docs.kernel.org/filesystems/efivarfs.html).
