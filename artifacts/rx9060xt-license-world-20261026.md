# RX 9060 XT firmware license and world-plan follow-up · 2026-10-26 UTC

The encrypted Btrfs VM already had `sys-kernel/linux-firmware-20261019`
installed in both roots: 14 plain AMDGPU files in A (`@`, PAMD5B) and the
same 14 payloads as zstd files in B (`@trial`, PAMD5D). The earlier merges
used command-scoped `ACCEPT_LICENSE="@FREE linux-fw-redistributable"` and
deliberately left no persistent license setting. A later
`FEATURES=-test emerge -pvuDN @world` calculated **zero** pending packages,
but warned that the installed firmware was masked by its license. A normal
`FEATURES=test` world preview still reached the separately documented X11
test-dependency and `lvm2[test]` conflicts; this follow-up did not change
that global test policy.

The cached Gentoo firmware distfile retained its previously verified
SHA-256, `a10d1ab5baf2c74ba92e8c7cf313e691696c26bddfa6df00db795e48d70cd4ca`.
The firmware distfile's `WHENCE` SHA-256 was
`0dd59e46f1e5d33d112236b17cb6de9d8f46fbf8fd09685cb474eb70a55f4da1`.
All 14 paths in the [RX 9060 XT manifest](../config/hardware/rx9060xt-amdgpu-firmware.paths)
occurred exactly once in its `Driver: amdgpu` block. That block points to
`LicenseRef-LICENSE.amdgpu`; the referenced `LICENSES/LICENSE.amdgpu` text
had SHA-256
`572872598565dc3513470de971a32bf9db301f47afeef3636345eadae33b2eee`.
The text permits binary redistribution under conditions and bars reverse
engineering. The firmware remains opaque; this check establishes only the
package's declared license mapping. The new
[`verify-firmware-license.py`](../scripts/verify-firmware-license.py) gate
passed on the extracted distfile inputs and rejects missing or duplicate
paths, a different driver or license marker, and changed license bytes.
It can be rerun on the two files extracted from that pinned distfile with:

```sh
python3 scripts/verify-firmware-license.py \
  --whence WHENCE \
  --manifest config/hardware/rx9060xt-amdgpu-firmware.paths \
  --license-file LICENSE.amdgpu \
  --driver amdgpu --license-name LICENSE.amdgpu \
  --license-sha256 572872598565dc3513470de971a32bf9db301f47afeef3636345eadae33b2eee
```

The [hardware-specific package.license profile](../config/hardware/rx9060xt-linux-firmware.package.license)
accepts `linux-fw-redistributable` for **only** `sys-kernel/linux-firmware`.
Its final SHA-256 was
`743ba7547276973d5986cd1bda39829d59403a6825f3c759f987caa12782e747`.
Because these two VM roots had already installed the package using that
exact command-scoped license allowance, the profile was placed in both
`/etc/portage/package.license/99-rx9060xt` files. Both were root-owned,
mode 0644, labeled `portage_conf_t`, and matched the repository bytes. A
physical install still needs its own license and firmware review; this
profile is optional and is not copied by the generic installer.

After the change, each running root independently returned `Total: 0
packages` with no license-mask warning from
`FEATURES=-test emerge -pvuDN @world`. B was one-shot booted from its
unchanged signed UKI; its full secure guest verifier reported zero failures,
with no AVCs and audit lost/backlog zero. An ordinary reboot returned to A.
BootOrder remained A-first, all three QEMUs remained running with two vCPUs
and host affinity CPUs 4–5, and no firmware package was rebuilt or fetched.

The result makes the already installed firmware visible to future world
dependency calculations. It does **not** prove that a future firmware
revision is compatible with either signed kernel, that a world upgrade will
build, or that the physical GPU works. Each firmware update still requires
reviewing WHENCE/license changes, selected-file hashes and A/B kernel format
compatibility before promotion.
