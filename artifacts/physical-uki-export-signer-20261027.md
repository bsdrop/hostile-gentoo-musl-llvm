# Physical UKI export signer gate · 2026-10-27

`build-exported-uki.sh --physical-profile` now checks the resolved kernel config with
`verify-physical-kernel-config.py --physical-only` before asking the trusted host to
sign. The caller must identify storage, unlock input, GPU, NIC, network vendor menus,
exact modular Kconfig symbols and an independently reviewed SHA-256 of the physical
db certificate's DER encoding. The separate `GENTOO_KEY_DIR` must be explicit and
cannot resolve to the VM's default test key directory. A relocated certificate with
the generated VM test subject is also refused. The existing VM profile
retains its Virtio block and RNG requirements.

## Checks

- A synthetic export using the host-only PAMD4 ext4 config passed the physical
  config gate and then stopped at the deliberate fake bzImage. No UKI was emitted.
- The same export using the PAMD4 VM config failed before signing because Virtio
  guest drivers remained built in.
- The default VM key directory, a copied VM test certificate and an incorrect db DER pin
  failed before signing.
- The existing PAMD5B Btrfs VM export was signed into a temporary UKI using the
  VM test identity. `verify-signed-uki.py` then passed the PE signature,
  independent UKI and PEM certificate pins, five payload sections, bzImage
  embedded config/release and Btrfs/LUKS command line. The temporary image was
  removed. The signing and verification ran with host CPUs 4–5 and `nice -n 10`.

These checks establish a callable physical-profile signing gate and preserve
the tested VM workflow. There is still no real physical-only kernel export,
signed physical UKI, physical firmware enrollment or physical boot result.
