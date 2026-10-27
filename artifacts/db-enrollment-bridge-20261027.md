# Link the signed UKI certificate to the enrolled db digest · 2026-10-27

The physical Secure Boot variable gate identifies the enrolled `db`
certificate by the SHA-256 of its DER encoding. The postcopy signed UKI and
release-pair gates previously pinned the PEM file bytes only. Those are
different digests for the same certificate. The UKI gate now requires its
certificate input to contain exactly one PEM X.509 certificate, reports the
DER digest and, when `--cert-der-sha256` is supplied, rejects a different
independently reviewed DER pin. The release-pair gate forwards its
`--db-cert-der-sha256` pin to the UKI gate and reports the resulting digest.

The preserved own-key PAMD5B Btrfs VM UKI was checked with its original six
reviewed export inputs. The signed UKI SHA-256 was
`f6a7a709753e0b904920b04864b5eb4d7cb01aed5b65ab60eeff99e13f335646`;
the public db PEM file SHA-256 was
`41ebc2a6b853f447ed53db2e8e47187ba6d013524443a92ca0812f306fe1b24e`.
OpenSSL's X.509 DER conversion gave SHA-256
`34c2ece77113299ee7559664b2c46f30caaa333c75f091c6b6ec6183c95917b5`.
With that DER pin, `verify-signed-uki.py` passed the PE signature, payload,
command-line and embedded kernel checks and reported both certificate
digests. Replacing only the DER pin with 64 zeroes returned
`db certificate DER differs from the enrolled db pin`.

Host tests accepted one generated X.509 certificate, rejected a second PEM
certificate or trailing text, and confirmed that the release-pair CLI passes
the DER pin to the UKI verifier. The first host invocation lacked
`sbverify`; rerunning with the repository's extracted `sbsigntools 0.9.5`
tool environment passed. No VM, ESP, NVRAM, encrypted disk or private key
was changed.

For a physical candidate, the **same independent DER digest** must be
supplied to the physical UKI builder, the active-firmware PK/KEK/db gate,
the postcopy UKI gate and the release-pair gate. A matching digest only
links their public certificate identity; the firmware gate still needs to
run on the actual target, and the root and ESP checks remain separate boot
phases. Neither phase makes the candidate root immutable across the handoff.
