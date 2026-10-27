# Host approval gate for verified-root VM initrds

The full-root and service-boot VM trials had verified kernel configuration,
command lines and signed UKIs, but the host signer did not automatically
inspect the initrd's embedded manifest and Dracut hooks. This follow-up
adds a fail-closed [initrd gate](../scripts/verify-verified-root-initrd.py)
to [signing](../scripts/build-exported-uki.sh) and the
[independent postcopy verifier](../scripts/verify-signed-uki.py).

The [approval record](../config/verified-root/approved-initrds.json) pins
the entire compressed archive and the hashes and modes of boot-critical
members. The gate bounds zstd memory and expanded size, parses one newc
archive, rejects duplicate and unsafe member names, and requires root-owned
regular files for selected scripts and manifests. It compares the embedded
manifest to the repository and the signed LUKS/Btrfs UUIDs. For the service
profile it also compares every custom boot script with the current source.
The approval does not grant a physical signing profile.

| Approved VM profile | Initrd SHA-256 | Parsed members | Result |
| --- | --- | ---: | --- |
| `full-v1` | `9647723562773faf22a51d3979c62f9dbd43c662f67effdd5576b15ec7ef84d6` | 1,002 | approved root hash `ca1787d13f20f8ec2d77ed34322c51b0b24ee720954cd40fc8adde5bfb833309` |
| `service-v1` | `b6b42100200abddebb2a2deae1e1de8848ba165b16c817f703e3ec2954ffef98` | 1,005 | approved root hash `0008a8098c16a499d47bb977e15288bcf553405b41138ef267b8da22a233de64` |

Using the new `--verified-root-service-trial` flag, the signer accepted the
already booted service-v1 export and produced a fresh own-db-signed smoke UKI
with SHA-256 `d30d755c8a6b9f7baf7135ad49dfda4ccf47e4d9936aec8df38505c23a042bbe`.
The independent verifier accepted that UKI with its certificate, kernel,
initrd, command line and storage identities pinned. The original signed
full-v1 and service-v1 UKIs also passed postcopy verification under their
respective new profile flags.

The previously signed **no-hook** negative export had initrd SHA-256
`ffaee8e47a3314669403c523b2b3f31d9657e9f875701b02c4e47b7d46162584`.
The signer rejected it before signing, reporting that it differed from the
approved complete archive; the requested output file did not exist. Giving
the full-v1 export the service-v1 flag was likewise rejected before signing.
Unit tests additionally reject missing or changed manifest data, unsafe
ownership or mode, duplicate and traversal paths, appended archives, and a
one-byte change against an independently supplied complete-archive pin.

The archive pins cover exact experimental bytes. Future Dracut rebuilds,
root-hash changes, or policy updates require reviewing the new contents and
recording a new pin. This is an explicit review point; it does not implement
the production A/B verified-root update, rollback or hardware path.
